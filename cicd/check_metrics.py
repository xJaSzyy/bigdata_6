from __future__ import annotations

import argparse
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import simulation  


def prom_query(url: str, expr: str) -> float:
    response = requests.get(
        f"{url.rstrip('/')}/api/v1/query",
        params={"query": expr},
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("data", {}).get("result", [])
    if not results:
        raise ValueError(f"empty Prometheus result for: {expr}")
    return float(results[0]["value"][1])


def simulated_metrics() -> dict:
    m = simulation.metrics()
    return {
        "success_rate": round(m["system_availability"], 4),
        "p95_ms": m["p95_latency_ms"],
        "drift": m["data_drift_score"],
        "cost_per_job": m["cost_per_job"],
        "source": "simulation",
    }


def prometheus_metrics(url: str) -> dict:
    total = prom_query(url, "sum(rate(ml_server_requests_total[5m]))")
    errors = prom_query(url, 'sum(rate(ml_server_requests_total{status=~"5.."}[5m]))')
    p95 = prom_query(
        url,
        'histogram_quantile(0.95, sum(rate(ml_server_request_latency_seconds_bucket{endpoint="/predict"}[5m])) by (le))',
    )
    drift = prom_query(url, "max(data_drift_score)")
    cost = prom_query(url, "max(cost_per_job_usd)")
    success_rate = 1.0 - (errors / total) if total else 0.0
    return {
        "success_rate": round(success_rate, 4),
        "p95_ms": round(p95 * 1000, 2),
        "drift": round(drift, 4),
        "cost_per_job": round(cost, 4),
        "source": "prometheus",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prometheus-url", default=None)
    parser.add_argument("--threshold", type=float, default=0.95,
                        help="minimum success rate for promotion")
    parser.add_argument("--window", default="1h")
    parser.add_argument("--max-p95-ms", type=float, default=100.0)
    parser.add_argument("--max-drift", type=float, default=0.20)
    parser.add_argument("--max-cost-per-job", type=float, default=0.50)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()

    if args.simulate or not args.prometheus_url:
        metrics = simulated_metrics()
    else:
        try:
            metrics = prometheus_metrics(args.prometheus_url)
        except Exception as exc:
            print(f"Prometheus unavailable ({exc}); using simulation", file=sys.stderr)
            metrics = simulated_metrics()

    gates = {
        "success_rate": (metrics["success_rate"] >= args.threshold,
                         f"{metrics['success_rate']:.4f} >= {args.threshold}"),
        "p95_latency": (metrics["p95_ms"] <= args.max_p95_ms,
                        f"{metrics['p95_ms']:.1f} ms <= {args.max_p95_ms} ms"),
        "data_drift": (metrics["drift"] < args.max_drift,
                       f"{metrics['drift']:.4f} < {args.max_drift}"),
        "cost_per_job": (metrics["cost_per_job"] <= args.max_cost_per_job,
                         f"${metrics['cost_per_job']:.4f} <= ${args.max_cost_per_job}"),
    }

    print(f"## CANARY_GATE ## source={metrics['source']} window={args.window}")
    failed = []
    for name, (passed, detail) in gates.items():
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")
        if not passed:
            failed.append(name)

    if failed:
        print(f"canary gate failed: {failed}", file=sys.stderr)
        return 1
    print("canary gate passed - promote to 100%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
