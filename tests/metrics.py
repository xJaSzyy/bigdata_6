from __future__ import annotations

import simulation


def main() -> None:
    m = simulation.metrics()

    print("## METRICS ##")
    print(f"REQUIRED_COST_SAVINGS={m['required_cost_savings']:.2f}")
    print(f"ACHIEVED_COST_SAVINGS={m['achieved_cost_savings']:.2f}")
    print(f"SYSTEM_AVAILABILITY={m['system_availability']:.4f}")
    print(f"COST_PER_JOB={m['cost_per_job']:.4f}")
    print(f"DATA_DRIFT_SCORE={m['data_drift_score']:.4f}")
    print(f"FORECAST_MAPE={m['forecast_mape']:.2f}")
    print(f"FORECAST_READY={m['forecast_ready']}")
    print(f"P95_LATENCY_MS={m['p95_latency_ms']:.2f}")
    print(f"COST_EFFICIENCY={m['cost_efficiency']:.2f}")
    print(f"OPTIMIZATION_FACTOR={m['optimization_factor']:.3f}")
    print(f"BASELINE_MONTHLY_USD={m['baseline_monthly_usd']:.2f}")
    print(f"OPTIMIZED_MONTHLY_USD={m['optimized_monthly_usd']:.2f}")
    print(f"PEAK_RPS={m['peak_rps']}")
    print(f"GPU_COST_PER_QUERY={m['gpu']['cost_usd']:.4f}")
    print(f"GPU_UTILIZATION={m['gpu']['utilization_pct']:.1f}")
    print(f"GPU_BREAK_EVEN={m['gpu']['break_even']}")
    print("## END METRICS ##")


if __name__ == "__main__":
    main()
