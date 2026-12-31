# Corporate Treasury & Cash-Flow Liquidity Forecaster

Production-oriented FinTech and quantitative finance application for cash-flow forecasting, Monte Carlo liquidity simulation, and sweep vs credit-line cost optimization.

## Architecture

```mermaid
flowchart LR
    Raw[AR/AP ledger CSV/Parquet] --> Ingest[Ingestion: validate schema, dedupe by document_id, atomic Parquet cache]
    Ingest --> EDA[Statistical EDA: inflow/outflow totals, payment lag, seasonality]
    EDA --> Forecast[Quant Engine: daily cash projection, Monte Carlo paths, breach probability]
    Forecast --> Cost[Cost model: sweep vs credit-line draw comparison]
    Cost --> API[FastAPI Decimal API]
    API --> ForecastAPI[POST /v1/forecast: cash path + breach probability]
    API --> StressAPI[POST /v1/stress: inflow shock stress test]
    API --> SweepAPI[POST /v1/sweep-vs-credit-line: funding cost comparison]
    API --> Report[GET /v1/report.csv | /v1/report.pdf]
    API --> UI[Interactive dashboard: buffer & shock sliders, KPI cards, cost comparison, CSV/PDF export]
```

## UI / Dashboard Preview

![Corporate Treasury & Cash-Flow Liquidity Forecaster Dashboard](docs/assets/dashboard-preview.svg)

The interactive dashboard (`web/index.html`) connects to the FastAPI service at `http://localhost:8000` and provides:

- **KPI cards** with tabular-nums monospace formatting for min balance, breach probability
- **Opening balance, min buffer, inflow shock & simulation count controls**
- **Daily cash position fan** with P10/P50/P90 Monte Carlo paths
- **Sweep vs credit-line cost comparison** with cheaper-option identification
- **CSV and PDF export** tied to the active run ID
- **Dark/light mode support** with high-contrast institutional styling

## Financial Math Policy
All currency values use exact `Decimal` and integer minor units (cents) end-to-end. Monte Carlo simulation runs in integer cents. No unrounded floating-point arithmetic is used for balances, costs, or breach calculations.

## Quick Start

```powershell
# 1. Install Python dependencies
pip install fastapi uvicorn pandas joblib pyarrow reportlab numpy

# 2. Stage an AR/AP ledger CSV (see tests/fixtures schema)
#    Place it at data/raw/sample_ledger.csv

# 3. Start the API
uvicorn treasury_liquidity_engine.service.api:app --reload

# 4. Ingest data
curl -X POST http://localhost:8000/v1/ingest \
  -H "Content-Type: application/json" \
  -d '{"source":"data/raw/sample_ledger.csv","transform_version":"v1"}'

# 5. Run cash flow forecast
curl -X POST http://localhost:8000/v1/forecast \
  -H "Content-Type: application/json" \
  -d '{"opening_cents":100000000,"inflows_cents":[12000000,11000000,13000000],"outflows_cents":[10000000,11500000,10500000],"min_buffer_cents":20000000,"n_simulations":1000}'

# 6. Run stress test
curl -X POST http://localhost:8000/v1/stress \
  -H "Content-Type: application/json" \
  -d '{"opening_cents":100000000,"inflows_cents":[12000000,11000000,13000000],"outflows_cents":[10000000,11500000,10500000],"min_buffer_cents":20000000,"inflow_shock_pct":"0.20","n_simulations":1000}'

# 7. Compare sweep vs credit-line
curl -X POST http://localhost:8000/v1/sweep-vs-credit-line \
  -H "Content-Type: application/json" \
  -d '{"shortfall_cents":50000000,"sweep_rate_bps":50,"credit_line_rate_bps":100,"days_outstanding":30}'

# 8. Open the dashboard
#    web/index.html (connects to http://localhost:8000)
```

## Run Tests

```powershell
pip install pytest
python -m pytest tests/ -v
```

## Repository Contents

| Path | Purpose |
|------|---------|
| `src/treasury_liquidity_engine/ingestion.py` | Schema validation, dedupe, atomic Parquet cache, retry/backoff |
| `src/treasury_liquidity_engine/eda.py` | Inflow/outflow totals, payment lag, seasonality |
| `src/treasury_liquidity_engine/engine.py` | Cash projection, Monte Carlo, breach probability, sweep/CL cost, stress test |
| `src/treasury_liquidity_engine/service/api.py` | FastAPI catalog, ingest, forecast, stress, sweep, CSV/PDF reports |
| `src/treasury_liquidity_engine/service/engine.py` | Decimal cents/dollars conversion helpers |
| `tests/test_full.py` | Unit + API tests for ingestion, EDA, engine, and service |
| `web/index.html` | Interactive dashboard: buffer/shock sliders, KPI cards, cost comparison, CSV/PDF export |
| `docs/methodology.md` | Methodology, cost model, guardrails, disclaimers |

## Repository Structure

```
treasury-liquidity-engine/
  CONTEXT.md                 responsibilities, contracts, published URL
  ARCHITECTURE.md            Mermaid data-flow diagram
  README.md                  setup, quick start, tests, structure
  .gitignore                 excludes caches, env, node_modules, pycache
  src/treasury_liquidity_engine/
    ingestion.py
    eda.py
    engine.py
    service/api.py
    service/engine.py
  tests/test_full.py
  web/index.html
  docs/methodology.md
  artifacts/                 serialized model artifacts (excluded from Git)
  data/cache/                versioned Parquet cache (excluded from Git)
  .github/workflows/ci.yml   CI test workflow
```

## Disclaimer
Model outputs, stress scenarios, breach probabilities, and funding cost comparisons are analytical demonstrations only and do not constitute treasury or legal advice. Use at your own risk.

## Repository
https://github.com/sashwattrital01-lgtm/treasury-liquidity-engine
