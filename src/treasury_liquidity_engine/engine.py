"""ML / quantitative engine for treasury-liquidity-engine.

Projects daily cash positions from AR/AP flows, runs Monte Carlo liquidity
paths, computes minimum cash buffer breach probability, and models sweep vs
revolving credit-line draw costs. All monetary math uses exact Decimal /
integer cents.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


@dataclass
class ModelArtifact:
    mean_daily_inflow_cents: int
    mean_daily_outflow_cents: int
    inflow_vol_cents: int
    outflow_vol_cents: int
    min_buffer_cents: int
    metrics: dict[str, float]


@dataclass
class ForecastResult:
    path_cents: list[int]
    dates: list[str]
    min_balance_cents: int
    breach_probability: float
    breach_count: int


@dataclass
class StressResult:
    baseline_min_cents: int
    shocked_min_cents: int
    breach_probability_baseline: float
    breach_probability_shocked: float
    additional_draw_cents: int


def project_cash_cents(
    opening_cents: int,
    inflows_cents: list[int],
    outflows_cents: list[int],
) -> list[int]:
    if len(inflows_cents) != len(outflows_cents):
        raise ValueError("inflows_cents and outflows_cents must have equal length")
    balance = Decimal(opening_cents)
    path: list[int] = []
    for inflow, outflow in zip(inflows_cents, outflows_cents):
        balance = balance + Decimal(inflow) - Decimal(outflow)
        path.append(int(balance.quantize(Decimal("1"))))
    return path


def monte_carlo_cash_paths(
    opening_cents: int,
    daily_inflows: list[int],
    daily_outflows: list[int],
    n_simulations: int = 1000,
    seed: int = 42,
) -> list[list[int]]:
    rng = np.random.default_rng(seed)
    n_days = len(daily_inflows)
    inflow_arr = np.array(daily_inflows, dtype=float)
    outflow_arr = np.array(daily_outflows, dtype=float)
    inflow_mean = inflow_arr.mean() if n_days else 0.0
    outflow_mean = outflow_arr.mean() if n_days else 0.0
    inflow_std = inflow_arr.std() if n_days else 0.0
    outflow_std = outflow_arr.std() if n_days else 0.0

    paths: list[list[int]] = []
    for _ in range(n_simulations):
        balance = Decimal(opening_cents)
        path: list[int] = []
        for day in range(n_days):
            inflow_sim = max(0, int(rng.normal(inflow_mean, inflow_std)))
            outflow_sim = max(0, int(rng.normal(outflow_mean, outflow_std)))
            balance = balance + Decimal(inflow_sim) - Decimal(outflow_sim)
            path.append(int(balance.quantize(Decimal("1"))))
        paths.append(path)
    return paths


def breach_probability(
    paths: list[list[int]],
    min_buffer_cents: int,
) -> dict[str, Any]:
    total = len(paths)
    breach_count = 0
    min_balances = []
    for path in paths:
        min_bal = min(path) if path else 0
        min_balances.append(min_bal)
        if min_bal < min_buffer_cents:
            breach_count += 1
    return {
        "breach_count": breach_count,
        "breach_probability": round(breach_count / total, 6) if total else 0.0,
        "min_balance_cents": min(min_balances) if min_balances else 0,
        "avg_min_balance_cents": round(float(np.mean(min_balances)), 2) if min_balances else 0.0,
    }


def sweep_vs_credit_line_cost(
    shortfall_cents: int,
    sweep_rate_bps: int,
    credit_line_rate_bps: int,
    days_outstanding: int,
) -> dict[str, Any]:
    """Compare cost of sweeping from investments vs drawing on credit line."""
    sweep_cost_cents = int((Decimal(shortfall_cents) * Decimal(sweep_rate_bps) / Decimal("10000") * Decimal(days_outstanding) / Decimal("365")).quantize(Decimal("1")))
    cl_cost_cents = int((Decimal(shortfall_cents) * Decimal(credit_line_rate_bps) / Decimal("10000") * Decimal(days_outstanding) / Decimal("365")).quantize(Decimal("1")))
    return {
        "shortfall_cents": shortfall_cents,
        "sweep_cost_cents": sweep_cost_cents,
        "sweep_cost_dollars": str(Decimal(sweep_cost_cents) / Decimal("100")),
        "credit_line_cost_cents": cl_cost_cents,
        "credit_line_cost_dollars": str(Decimal(cl_cost_cents) / Decimal("100")),
        "cheaper": "sweep" if sweep_cost_cents <= cl_cost_cents else "credit_line",
        "savings_cents": abs(sweep_cost_cents - cl_cost_cents),
    }


def stress_test(
    base_paths: list[list[int]],
    min_buffer_cents: int,
    inflow_shock_pct: Decimal,
) -> StressResult:
    """Apply an inflow reduction shock and compare breach probabilities."""
    baseline = breach_probability(base_paths, min_buffer_cents)
    shocked_paths: list[list[int]] = []
    shock_factor = Decimal("1") - inflow_shock_pct
    for path in base_paths:
        shocked = [int(Decimal(p) * shock_factor) for p in path]
        shocked_paths.append(shocked)
    shocked = breach_probability(shocked_paths, min_buffer_cents)
    baseline_min = baseline["min_balance_cents"]
    shocked_min = shocked["min_balance_cents"]
    additional_draw = max(0, min_buffer_cents - shocked_min) if shocked_min < min_buffer_cents else 0
    return StressResult(
        baseline_min_cents=baseline_min,
        shocked_min_cents=shocked_min,
        breach_probability_baseline=baseline["breach_probability"],
        breach_probability_shocked=shocked["breach_probability"],
        additional_draw_cents=additional_draw,
    )


def save_artifact(artifact: ModelArtifact, path: Path | str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, path)


def load_artifact(path: Path | str) -> ModelArtifact:
    return joblib.load(path)
