"""FastAPI service for treasury-liquidity-engine.

Exposes catalog metadata, cash flow ingestion, liquidity forecasting,
Monte Carlo breach probability, sweep vs credit-line cost comparison,
stress testing, run management, and CSV/PDF report generation. All
monetary values use integer cents (Decimal-backed) end-to-end.
"""

from __future__ import annotations

import io
import json
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from treasury_liquidity_engine.eda import run_eda, summary_dict
from treasury_liquidity_engine.engine import (
    ModelArtifact,
    breach_probability,
    load_artifact,
    monte_carlo_cash_paths,
    project_cash_cents,
    save_artifact,
    stress_test,
    sweep_vs_credit_line_cost,
)
from treasury_liquidity_engine.ingestion import ingest
from treasury_liquidity_engine.service.engine import cents_to_dollars, to_cents

app = FastAPI(title="Corporate Treasury & Cash-Flow Liquidity Forecaster", version="0.1.0")

ARTIFACTS_DIR = Path("artifacts")
CACHE_DIR = Path("data/cache")
RUNS_DIR = Path("data/runs")
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
RUNS_DIR.mkdir(parents=True, exist_ok=True)

_MODEL: ModelArtifact | None = None
_MODEL_PATH = ARTIFACTS_DIR / "treasury_model.joblib"


class CatalogResponse(BaseModel):
    name: str
    version: str
    monetary_unit: str
    financial_math: str
    endpoints: list[str]


class IngestRequest(BaseModel):
    source: str = Field(..., description="Path to raw CSV/Parquet source")
    transform_version: str = "v1"


class IngestResponse(BaseModel):
    raw_rows: int
    cached_rows: int
    raw_digest: str
    cache_path: str


class ForecastRequest(BaseModel):
    opening_cents: int
    inflows_cents: list[int]
    outflows_cents: list[int]
    min_buffer_cents: int
    n_simulations: int = 1000


class ForecastResponse(BaseModel):
    min_balance_cents: int
    breach_probability: float
    breach_count: int
    total_simulations: int


class StressRequest(BaseModel):
    opening_cents: int
    inflows_cents: list[int]
    outflows_cents: list[int]
    min_buffer_cents: int
    inflow_shock_pct: str
    n_simulations: int = 1000


class StressResponse(BaseModel):
    baseline_min_cents: int
    shocked_min_cents: int
    breach_probability_baseline: float
    breach_probability_shocked: float
    additional_draw_cents: int


class SweepRequest(BaseModel):
    shortfall_cents: int
    sweep_rate_bps: int
    credit_line_rate_bps: int
    days_outstanding: int


class SweepResponse(BaseModel):
    shortfall_cents: int
    sweep_cost_cents: int
    sweep_cost_dollars: str
    credit_line_cost_cents: int
    credit_line_cost_dollars: str
    cheaper: str
    savings_cents: int


class RunRecord(BaseModel):
    run_id: str
    created_at_utc: str
    source: str
    total_documents: int
    net_flow_cents: int
    metrics: dict[str, Any]


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/catalog", response_model=CatalogResponse)
def catalog() -> CatalogResponse:
    return CatalogResponse(
        name="treasury-liquidity-engine",
        version="0.1.0",
        monetary_unit="integer cents",
        financial_math="Decimal / integer minor units only; Monte Carlo in integer cents",
        endpoints=[
            "GET /healthz",
            "GET /v1/catalog",
            "POST /v1/ingest",
            "POST /v1/forecast",
            "POST /v1/stress",
            "POST /v1/sweep-vs-credit-line",
            "GET /v1/runs/{run_id}",
            "GET /v1/report.csv",
            "GET /v1/report.pdf",
        ],
    )


@app.post("/v1/ingest", response_model=IngestResponse)
def ingest_data(req: IngestRequest) -> IngestResponse:
    source = Path(req.source)
    if not source.exists():
        raise HTTPException(status_code=404, detail=f"Source not found: {source}")
    result = ingest(source, cache_dir=CACHE_DIR, transform_version=req.transform_version)
    return IngestResponse(
        raw_rows=result.raw_rows,
        cached_rows=result.cached_rows,
        raw_digest=result.raw_digest,
        cache_path=str(result.cache_path),
    )


@app.post("/v1/forecast", response_model=ForecastResponse)
def forecast(req: ForecastRequest) -> ForecastResponse:
    path = project_cash_cents(req.opening_cents, req.inflows_cents, req.outflows_cents)
    paths = monte_carlo_cash_paths(
        req.opening_cents,
        req.inflows_cents,
        req.outflows_cents,
        n_simulations=req.n_simulations,
    )
    breach = breach_probability(paths, req.min_buffer_cents)
    return ForecastResponse(
        min_balance_cents=breach["min_balance_cents"],
        breach_probability=breach["breach_probability"],
        breach_count=breach["breach_count"],
        total_simulations=req.n_simulations,
    )


@app.post("/v1/stress", response_model=StressResponse)
def stress(req: StressRequest) -> StressResponse:
    try:
        shock_pct = Decimal(req.inflow_shock_pct)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Invalid decimal input: {exc}")
    base_paths = monte_carlo_cash_paths(
        req.opening_cents,
        req.inflows_cents,
        req.outflows_cents,
        n_simulations=req.n_simulations,
    )
    result = stress_test(base_paths, req.min_buffer_cents, shock_pct)
    return StressResponse(
        baseline_min_cents=result.baseline_min_cents,
        shocked_min_cents=result.shocked_min_cents,
        breach_probability_baseline=result.breach_probability_baseline,
        breach_probability_shocked=result.breach_probability_shocked,
        additional_draw_cents=result.additional_draw_cents,
    )


@app.post("/v1/sweep-vs-credit-line", response_model=SweepResponse)
def sweep_vs_cl(req: SweepRequest) -> SweepResponse:
    result = sweep_vs_credit_line_cost(
        req.shortfall_cents,
        req.sweep_rate_bps,
        req.credit_line_rate_bps,
        req.days_outstanding,
    )
    return SweepResponse(
        shortfall_cents=result["shortfall_cents"],
        sweep_cost_cents=result["sweep_cost_cents"],
        sweep_cost_dollars=result["sweep_cost_dollars"],
        credit_line_cost_cents=result["credit_line_cost_cents"],
        credit_line_cost_dollars=result["credit_line_cost_dollars"],
        cheaper=result["cheaper"],
        savings_cents=result["savings_cents"],
    )


@app.get("/v1/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    run_path = RUNS_DIR / f"{run_id}.json"
    if not run_path.exists():
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    return json.loads(run_path.read_text())


@app.get("/v1/report.csv")
def report_csv(run_id: str | None = Query(default=None)) -> StreamingResponse:
    run_path = RUNS_DIR / f"{run_id}.json" if run_id else None
    if run_id and not run_path.exists():
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    rows = []
    if run_id:
        record = json.loads(run_path.read_text())
        rows.append(
            {
                "run_id": record["run_id"],
                "created_at_utc": record["created_at_utc"],
                "source": record["source"],
                "total_documents": record["total_documents"],
                "net_flow_cents": record["net_flow_cents"],
                **record["metrics"],
            }
        )
    else:
        for p in sorted(RUNS_DIR.glob("*.json")):
            record = json.loads(p.read_text())
            rows.append(
                {
                    "run_id": record["run_id"],
                    "created_at_utc": record["created_at_utc"],
                    "source": record["source"],
                    "total_documents": record["total_documents"],
                    "net_flow_cents": record["net_flow_cents"],
                    **record["metrics"],
                }
            )
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="treasury_report.csv"'},
    )


@app.get("/v1/report.pdf")
def report_pdf(run_id: str | None = Query(default=None)) -> StreamingResponse:
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=501, detail=f"PDF generation unavailable: {exc}")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Corporate Treasury & Cash-Flow Liquidity Report")
    c.drawString(72, 750, "Corporate Treasury & Cash-Flow Liquidity Forecaster")
    c.drawString(72, 735, f"Generated: {datetime.now(timezone.utc).isoformat()}")
    c.drawString(72, 720, "Monetary unit: integer cents (Decimal-backed exact math)")
    y = 700
    if run_id:
        run_path = RUNS_DIR / f"{run_id}.json"
        if not run_path.exists():
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        record = json.loads(run_path.read_text())
        c.drawString(72, y, f"Run ID: {record['run_id']}")
        y -= 18
        c.drawString(72, y, f"Source: {record['source']}")
        y -= 18
        c.drawString(72, y, f"Total documents: {record['total_documents']}")
        y -= 18
        c.drawString(72, y, f"Net flow (cents): {record['net_flow_cents']}")
        y -= 18
        for key, val in record["metrics"].items():
            c.drawString(72, y, f"{key}: {val}")
            y -= 18
    else:
        c.drawString(72, y, "No run specified. Add ?run_id=<id> for a scoped report.")
    c.showPage()
    c.save()
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="treasury_report.pdf"'},
    )
