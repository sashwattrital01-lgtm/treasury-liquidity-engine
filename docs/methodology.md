# Methodology — Corporate Treasury & Cash-Flow Liquidity Forecaster

## Objective
Project daily cash positions from AR/AP flows, run Monte Carlo liquidity simulations, compute minimum cash buffer breach probability, and compare sweep vs revolving credit-line draw costs under inflow shocks.

## Data
- One observation = one AR/AP document keyed by `document_id` with timestamp, type (invoice/payment), amount (cents), counterparty, due date, paid date, and status.
- Ingestion validates schema, deduplicates by `document_id`, drops rows missing keys/timestamps/amounts, and writes an atomic Parquet cache keyed by raw SHA-256 digest + transform version.
- Bounded retries with linear backoff on transient failures.

## Model
- Daily cash projection: opening balance + cumulative inflows - outflows.
- Monte Carlo: daily inflows/outflows sampled from normal distribution fitted to historical mean/std, truncated at zero.
- Breach probability = fraction of simulated paths whose minimum balance falls below the minimum cash buffer.
- Stress test: inflow reduction shock (e.g., -20%) applied to all path points; compares baseline vs shocked breach probability and additional draw required.

## Cost Model
- Sweep cost = shortfall × sweep_rate_bps × days / 365 (opportunity cost of liquidating investments)
- Credit line cost = shortfall × credit_line_rate_bps × days / 365 (interest on drawn amount)
- Both in exact integer cents; cheaper option identified automatically.

## Guardrails & Disclaimers
- Monetary math uses `Decimal` and integer minor units (cents) end-to-end; no float currency math.
- All outputs are analytical demonstrations, not treasury or legal advice.
- No PII or counterparty identifiers are published. Raw caches live in `data/raw/` (excluded from Git).
- Monte Carlo results depend on the random seed; seed is fixed at 42 for reproducibility.
