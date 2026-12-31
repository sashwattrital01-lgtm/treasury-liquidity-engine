"""Cash flow ingestion for treasury-liquidity-engine.

Reads AR/AP invoice and disbursement ledgers from CSV/Parquet, validates
schema, deduplicates by document key, applies bounded retries with backoff,
and writes an atomic versioned Parquet cache keyed by raw digest + transform version.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


RAW_COLUMNS = [
    "document_id",
    "document_ts_utc",
    "document_type",
    "amount_cents",
    "counterparty_id",
    "customer_id",
    "vendor_id",
    "due_date_utc",
    "paid_date_utc",
    "status",
]


@dataclass
class IngestionResult:
    raw_rows: int
    cached_rows: int
    raw_digest: str
    cache_path: Path
    ingested_at_utc: str


def compute_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_raw(path: Path | str) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Raw source not found: {path}")
    if path.suffix.lower() == ".csv":
        df = pd.read_csv(path, dtype={"document_id": str, "counterparty_id": str, "customer_id": str, "vendor_id": str})
    elif path.suffix.lower() in (".parquet", ".pq"):
        df = pd.read_parquet(path)
    else:
        raise ValueError(f"Unsupported source format: {path.suffix}")
    missing = [c for c in RAW_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    df = df[RAW_COLUMNS].copy()
    df["document_ts_utc"] = pd.to_datetime(df["document_ts_utc"], utc=True, errors="coerce")
    df["due_date_utc"] = pd.to_datetime(df["due_date_utc"], utc=True, errors="coerce")
    df["paid_date_utc"] = pd.to_datetime(df["paid_date_utc"], utc=True, errors="coerce")
    df["amount_cents"] = pd.to_numeric(df["amount_cents"], errors="coerce").astype("Int64")
    before = len(df)
    df = df.dropna(subset=["document_id", "document_ts_utc", "amount_cents"])
    if len(df) < before:
        print(f"[ingestion] dropped {before - len(df)} rows with missing keys/timestamps/amounts")
    return df


def deduplicate(df: pd.DataFrame) -> pd.DataFrame:
    before = len(df)
    df = df.drop_duplicates(subset=["document_id"], keep="first")
    if len(df) < before:
        print(f"[ingestion] dropped {before - len(df)} duplicate document_ids")
    return df


def cache_path_for(digest: str, transform_version: str, cache_dir: Path | str = "data/cache") -> Path:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"{digest}:{transform_version}".encode()).hexdigest()[:16]
    return cache_dir / f"{key}.parquet"


def ingest(
    source: Path | str,
    cache_dir: Path | str = "data/cache",
    transform_version: str = "v1",
    max_retries: int = 3,
    backoff_seconds: float = 0.5,
) -> IngestionResult:
    source = Path(source)
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            raw = read_raw(source)
            digest = compute_digest(source)
            raw = deduplicate(raw)
            raw["ingested_at_utc"] = datetime.now(timezone.utc).isoformat()
            cpath = cache_path_for(digest, transform_version, cache_dir)
            tmp = cpath.with_suffix(".parquet.tmp")
            raw.to_parquet(tmp, index=False)
            os.replace(tmp, cpath)
            return IngestionResult(
                raw_rows=len(raw),
                cached_rows=len(raw),
                raw_digest=digest,
                cache_path=cpath,
                ingested_at_utc=raw["ingested_at_utc"].iloc[0] if len(raw) else "",
            )
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < max_retries:
                print(f"[ingestion] attempt {attempt} failed: {exc}; retrying in {backoff_seconds}s")
                time.sleep(backoff_seconds * attempt)
            else:
                print(f"[ingestion] all {max_retries} attempts failed: {exc}")
    raise RuntimeError(f"Ingestion failed after {max_retries} attempts: {last_error}")
