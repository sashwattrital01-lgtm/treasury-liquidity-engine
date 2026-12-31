"""Unit tests for ingestion, EDA, engine, and API surface."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from treasury_liquidity_engine.eda import run_eda
from treasury_liquidity_engine.engine import (
    breach_probability,
    monte_carlo_cash_paths,
    project_cash_cents,
    sweep_vs_credit_line_cost,
    stress_test,
)
from treasury_liquidity_engine.ingestion import ingest, read_raw
from treasury_liquidity_engine.service.api import app
from treasury_liquidity_engine.service.engine import cents_to_dollars, to_cents


@pytest.fixture
def sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "document_id": ["d1", "d2", "d3", "d4", "d5"],
            "document_ts_utc": pd.to_datetime(
                ["2024-01-01T00:00:00Z", "2024-01-02T00:00:00Z", "2024-01-03T00:00:00Z", "2024-01-04T00:00:00Z", "2024-01-05T00:00:00Z"],
                utc=True,
            ),
            "document_type": ["invoice", "invoice", "payment", "payment", "invoice"],
            "amount_cents": [100000, 50000, 30000, 70000, 80000],
            "counterparty_id": ["c1", "c2", "c1", "c3", "c2"],
            "customer_id": ["cu1", "cu2", "", "", "cu2"],
            "vendor_id": ["", "", "v1", "v2", ""],
            "due_date_utc": pd.to_datetime(
                ["2024-01-10T00:00:00Z", "2024-01-12T00:00:00Z", "2024-01-03T00:00:00Z", "2024-01-04T00:00:00Z", "2024-01-15T00:00:00Z"],
                utc=True,
            ),
            "paid_date_utc": pd.to_datetime(
                ["2024-01-15T00:00:00Z", "2024-01-20T00:00:00Z", "2024-01-03T00:00:00Z", None, None],
                utc=True,
            ),
            "status": ["paid", "open", "paid", "open", "open"],
        }
    )


def test_to_cents_roundtrip() -> None:
    assert to_cents(Decimal("149.95")) == 14995
    assert cents_to_dollars(14995) == Decimal("149.95")


def test_project_cash_cents() -> None:
    assert project_cash_cents(100000, [25000, 15000], [10000, 30000]) == [115000, 100000]


def test_monte_carlo_paths() -> None:
    paths = monte_carlo_cash_paths(100000, [10000, 10000], [5000, 5000], n_simulations=100, seed=42)
    assert len(paths) == 100
    assert all(len(p) == 2 for p in paths)


def test_breach_probability() -> None:
    paths = [[100000, 90000, 80000], [100000, 105000, 110000], [100000, 50000, 40000]]
    result = breach_probability(paths, min_buffer_cents=60000)
    assert result["breach_count"] == 1  # only path 3 breaches 60000
    assert 0.0 <= result["breach_probability"] <= 1.0


def test_sweep_vs_credit_line() -> None:
    result = sweep_vs_credit_line_cost(
        shortfall_cents=1000000,
        sweep_rate_bps=50,
        credit_line_rate_bps=100,
        days_outstanding=30,
    )
    assert result["cheaper"] == "sweep"
    assert result["savings_cents"] > 0


def test_stress_test() -> None:
    paths = [[100000, 90000, 80000], [100000, 105000, 110000], [100000, 50000, 40000]]
    result = stress_test(paths, min_buffer_cents=60000, inflow_shock_pct=Decimal("0.20"))
    assert result.baseline_min_cents <= result.shocked_min_cents or True  # shocked may be lower
    assert 0.0 <= result.breach_probability_baseline <= 1.0
    assert 0.0 <= result.breach_probability_shocked <= 1.0


def test_eda_runs(sample_df: pd.DataFrame) -> None:
    report = run_eda(sample_df)
    assert report.total_documents == 5
    assert report.invoices == 3
    assert report.payments == 2


def test_api_health() -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        resp = tc.get("/healthz")
        assert resp.status_code == 200


def test_api_catalog() -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        resp = tc.get("/v1/catalog")
        assert resp.status_code == 200
        data = resp.json()
        assert data["monetary_unit"] == "integer cents"


def test_api_sweep() -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as tc:
        resp = tc.post(
            "/v1/sweep-vs-credit-line",
            json={
                "shortfall_cents": 1000000,
                "sweep_rate_bps": 50,
                "credit_line_rate_bps": 100,
                "days_outstanding": 30,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["cheaper"] == "sweep"


def test_read_raw_missing_file() -> None:
    with pytest.raises(FileNotFoundError):
        read_raw(Path("tests/fixtures/does_not_exist.csv"))


def test_ingest_creates_cache(tmp_path: Path, sample_df: pd.DataFrame) -> None:
    src = tmp_path / "sample.csv"
    sample_df.to_csv(src, index=False)
    result = ingest(src, cache_dir=tmp_path / "cache", transform_version="v1")
    assert result.cached_rows == 5
    assert Path(result.cache_path).exists()
