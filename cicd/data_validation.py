from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = {
    "trip_id": "object",
    "vendor_id": "int64",
    "pickup_zone": "int64",
    "dropoff_zone": "int64",
    "fare_amount": "float64",
    "trip_distance": "float64",
    "passenger_count": "int64",
    "event_time": "object",
    "ingested_at": "int64",
}

MAX_FARE = 500.0
MAX_DISTANCE = 100.0
MIN_ROWS = 100


def psi(reference: np.ndarray, current: np.ndarray, buckets: int = 10) -> float:
    """Population Stability Index between reference and current fare values."""
    if len(reference) == 0 or len(current) == 0:
        return 0.0
    edges = np.quantile(reference, np.linspace(0, 1, buckets + 1))
    edges = np.unique(edges)
    if len(edges) < 2:
        return 0.0
    ref_hist, _ = np.histogram(reference, bins=edges)
    cur_hist, _ = np.histogram(current, bins=edges)
    ref_pct = np.clip(ref_hist / max(ref_hist.sum(), 1), 1e-6, None)
    cur_pct = np.clip(cur_hist / max(cur_hist.sum(), 1), 1e-6, None)
    return float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))


def validate(input_path: Path, reference_path: Path | None) -> dict:
    df = pd.read_csv(input_path)
    checks: list[dict] = []

    def record(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    record("schema_columns", not missing, f"missing={missing}")
    record("row_count", len(df) >= MIN_ROWS, f"rows={len(df)}")

    if not missing:
        key_nulls = int(df[list(REQUIRED_COLUMNS)].isna().sum().sum())
        record("key_nulls", key_nulls == 0, f"null_cells={key_nulls}")
        record("duplicate_trip_ids", int(df["trip_id"].duplicated().sum()) == 0,
               f"duplicates={int(df['trip_id'].duplicated().sum())}")
        record("fare_positive", bool((df["fare_amount"] > 0).all()),
               f"min_fare={df['fare_amount'].min():.2f}")
        record("fare_range", bool((df["fare_amount"] <= MAX_FARE).all()),
               f"max_fare={df['fare_amount'].max():.2f}")
        record("distance_range", bool(df["trip_distance"].between(0, MAX_DISTANCE).all()),
               f"max_distance={df['trip_distance'].max():.2f}")
        record("pickup_zone_range", bool(df["pickup_zone"].between(1, 265).all()),
               f"min={df['pickup_zone'].min()} max={df['pickup_zone'].max()}")
        record("dropoff_zone_range", bool(df["dropoff_zone"].between(1, 265).all()),
               f"min={df['dropoff_zone'].min()} max={df['dropoff_zone'].max()}")
        record("passenger_range", bool(df["passenger_count"].between(0, 8).all()),
               f"max={df['passenger_count'].max()}")

        parsed = pd.to_datetime(df["event_time"], errors="coerce", utc=True)
        record("event_time_parseable", bool(parsed.notna().all()),
               f"invalid={int(parsed.isna().sum())}")
        record("event_time_not_future",
               bool((parsed <= pd.Timestamp.now(tz="UTC") + pd.Timedelta(minutes=5)).all()),
               f"max={parsed.max()}")

        drift = 0.0
        if reference_path and reference_path.exists():
            ref = pd.read_csv(reference_path)
            if "fare_amount" in ref.columns:
                drift = round(psi(ref["fare_amount"].to_numpy(), df["fare_amount"].to_numpy()), 4)
        record("data_drift", drift < 0.20, f"psi={drift:.4f} threshold=0.20")
    else:
        drift = 1.0

    failed = [c for c in checks if not c["passed"]]
    return {
        "dataset": "nyc_taxi_trips",
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "rows": int(len(df)),
        "data_drift_score": drift,
        "checks": checks,
        "passed": not failed,
        "failed_checks": [c["check"] for c in failed],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="test_data/taxi_sample.csv")
    parser.add_argument("--reference", default=None)
    parser.add_argument("--output", default="reports/data_validation.json")
    args = parser.parse_args()

    report = validate(Path(args.input), Path(args.reference) if args.reference else None)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("## DATA_VALIDATION ##")
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        print(f"validation failed: {report['failed_checks']}", file=sys.stderr)
        return 1
    print("data validation passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
