from __future__ import annotations

import argparse
import sys
import time

import requests


def check(name: str, condition: bool, detail: str) -> bool:
    print(f"[{'PASS' if condition else 'FAIL'}] {name}: {detail}")
    return condition


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default="http://localhost:8000")
    parser.add_argument("--expected-version", default=None)
    args = parser.parse_args()

    base = args.endpoint.rstrip("/")
    ok = True
    try:
        health = requests.get(f"{base}/healthz", timeout=5)
        ok &= check("healthz", health.status_code == 200, str(health.status_code))
        ready = requests.get(f"{base}/readyz", timeout=5)
        ok &= check("readyz", ready.status_code == 200, ready.text[:200])

        started = time.perf_counter()
        prediction = requests.post(
            f"{base}/predict",
            json={
                "pickup_zone": 132,
                "hour": 18,
                "day_of_week": 3,
                "is_weekend": 0,
                "avg_fare": 16.5,
                "avg_distance": 3.4,
                "lag_7d": 210,
                "temperature_c": 12,
                "precipitation_mm": 0.4,
            },
            timeout=5,
        )
        latency_ms = (time.perf_counter() - started) * 1000
        ok &= check("predict_status", prediction.status_code == 200, prediction.text[:200])
        if prediction.status_code == 200:
            body = prediction.json()
            ok &= check("predict_payload", "demand" in body, str(body))
            ok &= check("predict_latency", latency_ms < 100, f"{latency_ms:.1f} ms")

        forecast = requests.get(f"{base}/forecast?zone=132", timeout=5)
        ok &= check("forecast", forecast.status_code == 200 and len(forecast.json().get("forecast", [])) == 24,
                    f"status={forecast.status_code}")

        drift = requests.get(f"{base}/drift", timeout=5)
        ok &= check("drift", drift.status_code == 200 and drift.json()["data_drift_score"] < 0.2,
                    drift.text[:200])

        info = requests.get(f"{base}/model/info", timeout=5)
        if args.expected_version and info.status_code == 200:
            version = info.json().get("model_version", "")
            ok &= check("version", version.startswith(args.expected_version),
                        f"served={version} expected={args.expected_version}")
    except requests.RequestException as exc:
        ok &= check("connectivity", False, str(exc))

    print("smoke tests passed" if ok else "smoke tests failed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
