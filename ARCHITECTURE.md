# Architecture — treasury-liquidity-engine

```mermaid
flowchart LR
    Raw[AR/AP ledger CSV/Parquet] --> Ingest[Ingestion: validate schema, dedupe by document_id, atomic Parquet cache]
    Ingest --> EDA[Statistical EDA: inflow/outflow totals, payment lag days, monthly seasonality]
    EDA --> Forecast[Quant Engine: daily cash projection, Monte Carlo paths, breach probability]
    Forecast --> Cost[Cost model: sweep vs credit-line draw comparison in exact cents]
    Cost --> API[FastAPI Decimal API: /v1/catalog, /v1/ingest, /v1/forecast, /v1/stress, /v1/sweep-vs-credit-line, /v1/runs/{id}, /v1/report.csv, /v1/report.pdf]
    API --> UI[Interactive dashboard: buffer & shock sliders, KPI cards, sweep/CL comparison, CSV/PDF export]
    API --> MC[Monte Carlo: integer-cent cash paths, seed=42 reproducible]
```

**Financial math policy:** `Decimal` and integer minor units (cents) end-to-end; no unrounded float currency math.
