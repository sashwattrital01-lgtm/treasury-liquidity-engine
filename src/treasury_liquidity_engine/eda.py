"""Exploratory data analysis for treasury-liquidity-engine.

Computes cash flow statistics, payment lag distributions, seasonality,
inflow/outflow seasonality, and missingness reports.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass
class EDAReport:
    total_documents: int
    invoices: int
    payments: int
    total_inflow_cents: int
    total_outflow_cents: int
    net_flow_cents: int
    avg_payment_lag_days: float
    inflow_by_month: list[dict[str, Any]]
    outflow_by_month: list[dict[str, Any]]
    missing_amount_pct: float
    missing_due_date_pct: float
    unique_counterparties: int


def load_cache(cache_path: Path | str) -> pd.DataFrame:
    return pd.read_parquet(cache_path)


def compute_payment_lag(df: pd.DataFrame) -> pd.Series:
    paid = df[df["paid_date_utc"].notna()].copy()
    if len(paid) == 0:
        return pd.Series(dtype=float)
    lag = (paid["paid_date_utc"] - paid["document_ts_utc"]).dt.total_seconds() / 86400
    return lag


def run_eda(df: pd.DataFrame) -> EDAReport:
    total = len(df)
    invoices = int((df["document_type"] == "invoice").sum()) if "document_type" in df.columns else 0
    payments = int((df["document_type"] == "payment").sum()) if "document_type" in df.columns else 0

    inflows = df[df["document_type"] == "invoice"] if "document_type" in df.columns else df
    outflows = df[df["document_type"] == "payment"] if "document_type" in df.columns else df.iloc[0:0]

    total_inflow = int(inflows["amount_cents"].sum()) if len(inflows) else 0
    total_outflow = int(outflows["amount_cents"].sum()) if len(outflows) else 0
    net_flow = total_inflow - total_outflow

    lag = compute_payment_lag(df)
    avg_lag = float(lag.mean()) if len(lag) else 0.0

    missing_amount_pct = float(df["amount_cents"].isna().mean() * 100) if total else 0.0
    missing_due_date_pct = float(df["due_date_utc"].isna().mean() * 100) if total else 0.0

    df = df.copy()
    df["month"] = df["document_ts_utc"].dt.strftime("%Y-%m")
    inflow_monthly = inflows.groupby(inflows["document_ts_utc"].dt.strftime("%Y-%m"))["amount_cents"].sum() if len(inflows) else pd.Series(dtype=int)
    outflow_monthly = outflows.groupby(outflows["document_ts_utc"].dt.strftime("%Y-%m"))["amount_cents"].sum() if len(outflows) else pd.Series(dtype=int)

    inflow_list = [{"month": str(k), "amount_cents": int(v)} for k, v in inflow_monthly.items()]
    outflow_list = [{"month": str(k), "amount_cents": int(v)} for k, v in outflow_monthly.items()]

    return EDAReport(
        total_documents=total,
        invoices=invoices,
        payments=payments,
        total_inflow_cents=total_inflow,
        total_outflow_cents=total_outflow,
        net_flow_cents=net_flow,
        avg_payment_lag_days=round(avg_lag, 2),
        inflow_by_month=inflow_list,
        outflow_by_month=outflow_list,
        missing_amount_pct=round(missing_amount_pct, 4),
        missing_due_date_pct=round(missing_due_date_pct, 4),
        unique_counterparties=int(df["counterparty_id"].nunique()),
    )


def summary_dict(report: EDAReport) -> dict[str, Any]:
    return {
        "total_documents": report.total_documents,
        "invoices": report.invoices,
        "payments": report.payments,
        "total_inflow_cents": report.total_inflow_cents,
        "total_outflow_cents": report.total_outflow_cents,
        "net_flow_cents": report.net_flow_cents,
        "avg_payment_lag_days": report.avg_payment_lag_days,
        "inflow_by_month": report.inflow_by_month,
        "outflow_by_month": report.outflow_by_month,
        "missing_amount_pct": report.missing_amount_pct,
        "missing_due_date_pct": report.missing_due_date_pct,
        "unique_counterparties": report.unique_counterparties,
    }
