from __future__ import annotations

import simulation


def test_availability_sla() -> None:
    assert simulation.SLA["availability_measured"] >= 0.99
    downtime_minutes = (1 - simulation.SLA["availability_measured"]) * 30 * 24 * 60
    assert downtime_minutes <= 7.2 * 60  


def test_forecast_deadline() -> None:
    assert simulation.forecast_ready_minutes() <= simulation.deadline_minutes()
    assert simulation.SLA["forecast_ready"] == "05:12"
    assert simulation.SLA["forecast_deadline"] == "06:00"


def test_forecast_quality() -> None:
    assert simulation.SLA["mape_measured_pct"] < simulation.SLA["mape_target_pct"]


def test_inference_latency() -> None:
    assert simulation.SLA["p95_latency_measured_ms"] <= simulation.SLA["p95_latency_target_ms"]
    for result in simulation.LOAD_TESTS.values():
        if "p95_ms" in result:
            assert result["p95_ms"] <= 100


def test_normal_load() -> None:
    normal = simulation.LOAD_TESTS["normal"]
    assert normal["achieved_rps"] >= 950
    assert normal["error_rate_pct"] < 0.1


def test_peak_load_autoscaling() -> None:
    peak = simulation.LOAD_TESTS["peak_2x"]
    assert peak["achieved_rps"] >= 1_900
    assert peak["autoscale_reaction_s"] < 60
    assert peak["executors"] > simulation.LOAD_TESTS["normal"]["executors"]


def test_node_failure_tolerance() -> None:
    failure = simulation.LOAD_TESTS["node_failure"]
    assert failure["data_loss_records"] == 0
    assert failure["recovery_s"] < 60
    assert failure["availability_during_test"] >= 0.99


def test_data_drift_below_threshold() -> None:
    assert simulation.SLA["data_drift_score"] < simulation.SLA["drift_alert_threshold"]
