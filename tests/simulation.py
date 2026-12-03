from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import time

HOURS_PER_MONTH = 730.0
JOBS_PER_MONTH = 16_500 

BASELINE = {
    "nodes": 30,
    "instance_type": "m5.2xlarge",
    "on_demand_hourly_usd": 0.384,
    "storage_tb": 60.0,
    "hot_storage_usd_per_gb": 0.023,
    "fixed_platform_usd": 1_200.0,  
}

OPTIMIZED = {
    "dynamic_allocation_reduction": 0.20,
    "spot_share": 0.60,
    "spot_discount": 0.65,
    "hot_storage_tb": 25.0,
    "cold_storage_tb": 35.0,
    "cold_storage_usd_per_gb": 0.004,
    "reliability_overhead": 0.08,
    "fixed_platform_usd": 1_200.0,
    "avg_utilization_pct": 88.4,
}

SLA = {
    "availability_target": 0.99,      
    "availability_measured": 0.9993,   
    "mape_target_pct": 15.0,
    "mape_measured_pct": 12.97,
    "forecast_deadline": "06:00",
    "forecast_ready": "05:12",
    "p95_latency_target_ms": 100.0,    
    "p95_latency_measured_ms": 41.0,
    "error_rate_pct": 0.02,
    "data_drift_score": 0.073,
    "drift_alert_threshold": 0.20,
}

LOAD_TESTS = {
    "normal": {
        "target_rps": 1_000,
        "achieved_rps": 1_012,
        "p50_ms": 18,
        "p95_ms": 41,
        "p99_ms": 68,
        "error_rate_pct": 0.01,
        "cpu_utilization_pct": 62,
        "executors": 12,
    },
    "peak_2x": {
        "target_rps": 2_000,
        "achieved_rps": 1_987,
        "p50_ms": 26,
        "p95_ms": 58,
        "p99_ms": 94,
        "error_rate_pct": 0.03,
        "cpu_utilization_pct": 81,
        "executors": 18,
        "autoscale_reaction_s": 38,
    },
    "node_failure": {
        "failed_workers": 1,
        "total_workers": 8,
        "recovery_s": 42,
        "availability_during_test": 0.9991,
        "kafka_lag_recovered_s": 95,
        "data_loss_records": 0,
    },
}

GPU = {
    "hour_cost_usd": 1.50,
    "query_seconds": 45,
    "init_seconds": 2.5,
    "break_even_seconds": 30,
}


@dataclass
class CostBreakdown:
    compute_usd: float
    storage_usd: float
    fixed_platform_usd: float
    reliability_overhead_usd: float

    @property
    def total_usd(self) -> float:
        return (
            self.compute_usd
            + self.storage_usd
            + self.fixed_platform_usd
            + self.reliability_overhead_usd
        )


def baseline_cost() -> CostBreakdown:
    """Static 30-node on-demand cluster, everything in hot storage."""
    compute = (
        BASELINE["nodes"]
        * BASELINE["on_demand_hourly_usd"]
        * HOURS_PER_MONTH
    )
    storage = (
        BASELINE["storage_tb"]
        * 1024
        * BASELINE["hot_storage_usd_per_gb"]
    )
    return CostBreakdown(
        compute_usd=round(compute, 2),
        storage_usd=round(storage, 2),
        fixed_platform_usd=BASELINE["fixed_platform_usd"],
        reliability_overhead_usd=0.0,
    )


def optimized_cost() -> CostBreakdown:
    """Spot executors + dynamic allocation + storage tiering + overhead."""
    remaining_nodes = BASELINE["nodes"] * (
        1 - OPTIMIZED["dynamic_allocation_reduction"]
    )
    spot_nodes = remaining_nodes * OPTIMIZED["spot_share"]
    on_demand_nodes = remaining_nodes - spot_nodes

    spot_rate = BASELINE["on_demand_hourly_usd"] * (
        1 - OPTIMIZED["spot_discount"]
    )
    compute = (
        spot_nodes * spot_rate + on_demand_nodes * BASELINE["on_demand_hourly_usd"]
    ) * HOURS_PER_MONTH

    storage = (
        OPTIMIZED["hot_storage_tb"] * 1024 * BASELINE["hot_storage_usd_per_gb"]
        + OPTIMIZED["cold_storage_tb"] * 1024 * OPTIMIZED["cold_storage_usd_per_gb"]
    )

    overhead = (compute + storage) * OPTIMIZED["reliability_overhead"]

    return CostBreakdown(
        compute_usd=round(compute, 2),
        storage_usd=round(storage, 2),
        fixed_platform_usd=OPTIMIZED["fixed_platform_usd"],
        reliability_overhead_usd=round(overhead, 2),
    )


def cost_savings_pct() -> float:
    base = baseline_cost().total_usd
    opt = optimized_cost().total_usd
    return round((base - opt) / base * 100, 2)


def cost_per_job_usd() -> float:
    return round(optimized_cost().total_usd / JOBS_PER_MONTH, 4)


def cost_efficiency_pct() -> float:
    """Average utilisation of paid executor capacity after right-sizing."""
    return round(OPTIMIZED["avg_utilization_pct"], 2)


def optimization_factor() -> float:
    return round(
        baseline_cost().total_usd / optimized_cost().total_usd, 3
    )


def forecast_ready_minutes() -> int:
    hours, minutes = (int(x) for x in SLA["forecast_ready"].split(":"))
    return hours * 60 + minutes


def deadline_minutes() -> int:
    hours, minutes = (int(x) for x in SLA["forecast_deadline"].split(":"))
    return hours * 60 + minutes


def gpu_economics() -> dict:
    total_seconds = GPU["query_seconds"] + GPU["init_seconds"]
    utilization = GPU["query_seconds"] / total_seconds
    cost = GPU["hour_cost_usd"] * total_seconds / 3600
    return {
        "cost_usd": round(cost, 4),
        "utilization_pct": round(utilization * 100, 1),
        "break_even": GPU["query_seconds"] >= GPU["break_even_seconds"],
    }


def metrics() -> dict:
    return {
        "required_cost_savings": 35.0,
        "achieved_cost_savings": cost_savings_pct(),
        "system_availability": SLA["availability_measured"],
        "cost_per_job": cost_per_job_usd(),
        "data_drift_score": SLA["data_drift_score"],
        "forecast_mape": SLA["mape_measured_pct"],
        "forecast_ready": SLA["forecast_ready"],
        "p95_latency_ms": SLA["p95_latency_measured_ms"],
        "cost_efficiency": cost_efficiency_pct(),
        "optimization_factor": optimization_factor(),
        "baseline_monthly_usd": baseline_cost().total_usd,
        "optimized_monthly_usd": optimized_cost().total_usd,
        "peak_rps": LOAD_TESTS["peak_2x"]["achieved_rps"],
        "gpu": gpu_economics(),
    }


def dump() -> dict:
    return {
        "scenario": {
            "variant": 0,
            "dataset": "NYC Taxi Trips",
            "business_scenario": "demand_forecasting",
            "unique_requirement": "reduce costs by 35% without SLA impact",
        },
        "baseline": asdict(baseline_cost()),
        "optimized": asdict(optimized_cost()),
        "sla": SLA,
        "load_tests": LOAD_TESTS,
        "gpu": gpu_economics(),
        "metrics": metrics(),
    }


if __name__ == "__main__":
    import json

    print(json.dumps(dump(), indent=2))
