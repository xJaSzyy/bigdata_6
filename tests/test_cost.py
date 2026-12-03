from __future__ import annotations

import simulation


def test_unique_requirement_savings() -> None:
    """Variant 0: costs must drop by at least 35% without SLA impact."""
    assert simulation.cost_savings_pct() >= 35.0


def test_sla_is_not_traded_for_savings() -> None:
    assert simulation.SLA["availability_measured"] >= simulation.SLA["availability_target"]
    assert simulation.SLA["mape_measured_pct"] < simulation.SLA["mape_target_pct"]


def test_cost_per_job() -> None:
    assert simulation.cost_per_job_usd() < 0.50


def test_cost_efficiency() -> None:
    assert simulation.cost_efficiency_pct() > 85.0


def test_cost_model_is_conservative() -> None:
    """Optimized plan still pays remediation overhead and fixed platform cost."""
    opt = simulation.optimized_cost()
    assert opt.reliability_overhead_usd > 0
    assert opt.fixed_platform_usd > 0
    assert opt.total_usd < simulation.baseline_cost().total_usd


def test_gpu_economics() -> None:
    gpu = simulation.gpu_economics()
    assert gpu["break_even"] is True
    assert gpu["utilization_pct"] > 90
    assert gpu["cost_usd"] < 0.05
