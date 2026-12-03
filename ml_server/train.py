from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_percentage_error
from sklearn.model_selection import train_test_split

FEATURES = [
    "pickup_zone",
    "hour",
    "day_of_week",
    "is_weekend",
    "is_holiday",
    "avg_fare",
    "avg_distance",
    "lag_7d",
    "temperature_c",
    "precipitation_mm",
]

ZONES = 265
SEED = 42


def generate_dataset(rows: int = 120_000) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(SEED)
    zone = rng.integers(1, ZONES + 1, rows)
    hour = rng.integers(0, 24, rows)
    day_of_week = rng.integers(0, 7, rows)
    is_weekend = (day_of_week >= 5).astype(int)
    is_holiday = (rng.random(rows) < 0.03).astype(int)
    avg_fare = np.clip(rng.normal(16, 6, rows), 3, 80)
    avg_distance = np.clip(rng.normal(3.5, 1.5, rows), 0.2, 25)
    lag_7d = np.clip(rng.normal(180, 60, rows), 5, 900)
    temperature_c = rng.normal(14, 9, rows)
    precipitation_mm = np.clip(rng.exponential(1.2, rows), 0, 40)

    zone_popularity = 1.0 + 0.9 * np.sin(zone / 17.0) + rng.normal(0, 0.08, rows)
    rush = np.where(
        ((hour >= 7) & (hour <= 9)) | ((hour >= 17) & (hour <= 19)), 1.55, 1.0
    )
    night = np.where((hour <= 5), 0.45, 1.0)
    weekend_boost = 1.0 + 0.22 * is_weekend
    weather_penalty = 1.0 - np.clip(precipitation_mm / 80.0, 0, 0.35)
    holiday_boost = 1.0 + 0.30 * is_holiday
    noise = rng.normal(0, 0.02, rows)

    demand = (
        (35 + lag_7d * 0.40)
        * zone_popularity
        * rush
        * night
        * weekend_boost
        * weather_penalty
        * holiday_boost
        * (1 + noise)
    )
    demand = np.clip(demand, 10, None)

    X = np.column_stack(
        [
            zone,
            hour,
            day_of_week,
            is_weekend,
            is_holiday,
            avg_fare,
            avg_distance,
            lag_7d,
            temperature_c,
            precipitation_mm,
        ]
    ).astype(np.float32)
    return X, demand.astype(np.float32)


def train(output: Path) -> dict:
    X, y = generate_dataset()
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=SEED
    )
    model = HistGradientBoostingRegressor(
        max_iter=300,
        max_depth=8,
        learning_rate=0.08,
        l2_regularization=1.0,
        random_state=SEED,
    )
    model.fit(X_train, y_train)
    mape = float(mean_absolute_percentage_error(y_test, model.predict(X_test)) * 100)

    output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": model,
            "features": FEATURES,
            "model_version": "1.4.0",
            "trained_at": "2026-12-01T02:00:00Z",
            "mape_pct": round(mape, 2),
        },
        output,
    )
    metadata = {
        "model_version": "1.4.0",
        "mape_pct": round(mape, 2),
        "rows": int(X.shape[0]),
        "features": FEATURES,
    }
    print(json.dumps(metadata))
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="model/model.joblib")
    args = parser.parse_args()
    train(Path(args.output))


if __name__ == "__main__":
    main()
