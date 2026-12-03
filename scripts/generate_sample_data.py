from __future__ import annotations

import csv
import hashlib
import random
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROWS = 500
random.seed(20261203)
start = datetime(2026, 11, 1, 0, 0, 0)

rows = []
for index in range(ROWS):
    event_time = start + timedelta(minutes=index * 37)
    rows.append(
        {
            "trip_id": f"trip-{index:08d}",
            "vendor_id": random.choice([1, 2]),
            "pickup_zone": random.randint(1, 265),
            "dropoff_zone": random.randint(1, 265),
            "fare_amount": round(random.uniform(4.5, 95.0), 2),
            "trip_distance": round(random.uniform(0.4, 19.0), 2),
            "passenger_count": random.randint(1, 6),
            "event_time": event_time.isoformat() + "Z",
            "ingested_at": int(event_time.timestamp()),
        }
    )

header = list(rows[0])
for target in [ROOT / "test_data/taxi_sample.csv", ROOT / "data/raw/taxi_sample.csv"]:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)

data_file = ROOT / "data/raw/taxi_sample.csv"
digest = hashlib.md5(data_file.read_bytes()).hexdigest()
size = data_file.stat().st_size
(ROOT / "data/raw/taxi_sample.csv.dvc").write_text(
    "outs:\n"
    f"- md5: {digest}\n"
    f"  size: {size}\n"
    "  hash: md5\n"
    "  path: taxi_sample.csv\n",
    encoding="utf-8",
)
print(f"wrote {ROWS} rows; md5={digest}; size={size}")
