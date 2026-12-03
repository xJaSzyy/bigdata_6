from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "dashboards"
OUT.mkdir(parents=True, exist_ok=True)
DATASOURCE = {"type": "prometheus", "uid": "prometheus"}


def target(expr: str, legend: str = "", ref: str = "A") -> dict:
    return {
        "datasource": DATASOURCE,
        "expr": expr,
        "legendFormat": legend,
        "refId": ref,
        "editorMode": "code",
        "range": True,
    }


def timeseries(title: str, exprs: list[tuple[str, str]], grid: dict, unit: str = "short", thresholds: list[dict] | None = None) -> dict:
    return {
        "type": "timeseries",
        "title": title,
        "datasource": DATASOURCE,
        "gridPos": grid,
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "custom": {
                    "drawStyle": "line",
                    "lineInterpolation": "linear",
                    "fillOpacity": 12,
                    "showPoints": "never",
                },
                "thresholds": {
                    "mode": "absolute",
                    "steps": thresholds or [{"color": "green", "value": None}],
                },
            },
            "overrides": [],
        },
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom"},
            "tooltip": {"mode": "multi"},
        },
        "targets": [
            target(expr, legend, chr(ord("A") + i))
            for i, (expr, legend) in enumerate(exprs)
        ],
    }


def stat(title: str, expr: str, grid: dict, unit: str = "short", thresholds: list[dict] | None = None, text_size: int = 28) -> dict:
    return {
        "type": "stat",
        "title": title,
        "datasource": DATASOURCE,
        "gridPos": grid,
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "text": {"valueSize": text_size},
                "thresholds": {
                    "mode": "absolute",
                    "steps": thresholds or [{"color": "green", "value": None}],
                },
            },
            "overrides": [],
        },
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "value",
            "graphMode": "area",
            "justifyMode": "auto",
        },
        "targets": [target(expr)],
    }


def gauge(title: str, expr: str, grid: dict, unit: str, thresholds: list[dict]) -> dict:
    return {
        "type": "gauge",
        "title": title,
        "datasource": DATASOURCE,
        "gridPos": grid,
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "min": 0,
                "max": 100,
                "thresholds": {"mode": "absolute", "steps": thresholds},
            },
            "overrides": [],
        },
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "showThresholdLabels": True,
            "showThresholdMarkers": True,
        },
        "targets": [target(expr)],
    }


def row(title: str, y: int) -> dict:
    return {
        "type": "row",
        "title": title,
        "collapsed": False,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": y},
        "panels": [],
    }


def dashboard(uid: str, title: str, tags: list[str], panels: list[dict], description: str) -> dict:
    return {
        "uid": uid,
        "title": title,
        "description": description,
        "tags": tags,
        "timezone": "browser",
        "editable": True,
        "graphTooltip": 1,
        "refresh": "30s",
        "time": {"from": "now-6h", "to": "now"},
        "timepicker": {"refresh_intervals": ["5s", "10s", "30s", "1m", "5m"]},
        "templating": {"list": []},
        "annotations": {"list": []},
        "schemaVersion": 39,
        "version": 1,
        "panels": panels,
    }


infrastructure = dashboard(
    "infra",
    "1. Infrastructure - Taxi BigData",
    ["bigdata", "infrastructure", "variant-0"],
    [
        row("Cluster capacity", 0),
        stat("Nodes ready", "count(kube_node_info)", {"h": 4, "w": 6, "x": 0, "y": 1}),
        stat("Running pods (bigdata-prod)", "count(kube_pod_info{namespace=\"bigdata-prod\"})", {"h": 4, "w": 6, "x": 6, "y": 1}),
        gauge("CPU utilization", "100 - (avg(rate(node_cpu_seconds_total{mode=\"idle\"}[5m])) * 100)", {"h": 4, "w": 6, "x": 12, "y": 1}, "percent", [{"color": "green", "value": None}, {"color": "yellow", "value": 70}, {"color": "red", "value": 85}]),
        gauge("Memory utilization", "(1 - (sum(node_memory_MemAvailable_bytes) / sum(node_memory_MemTotal_bytes))) * 100", {"h": 4, "w": 6, "x": 18, "y": 1}, "percent", [{"color": "green", "value": None}, {"color": "yellow", "value": 75}, {"color": "red", "value": 90}]),
        timeseries("CPU by node", [("100 - (avg by (instance) (rate(node_cpu_seconds_total{mode=\"idle\"}[5m])) * 100)", "{{instance}}")], {"h": 8, "w": 12, "x": 0, "y": 5}, "percent"),
        timeseries("Network throughput", [("sum(rate(node_network_receive_bytes_total{device!~\"lo\"}[5m]))", "RX"), ("sum(rate(node_network_transmit_bytes_total{device!~\"lo\"}[5m]))", "TX")], {"h": 8, "w": 12, "x": 12, "y": 5}, "Bps"),
        timeseries("Node availability", [("up{job=\"kubernetes-nodes\"}", "{{instance}}")], {"h": 6, "w": 12, "x": 0, "y": 13}),
        timeseries("Spot vs on-demand nodes", [("sum(kube_node_labels{label_lifecycle=\"spot\"})", "spot"), ("sum(kube_node_labels{label_lifecycle=\"on-demand\"})", "on-demand")], {"h": 6, "w": 12, "x": 12, "y": 13}),
        timeseries("Persistent volume usage", [("sum(kubelet_volume_stats_used_bytes{namespace=\"bigdata-prod\"})", "used"), ("sum(kubelet_volume_stats_capacity_bytes{namespace=\"bigdata-prod\"})", "capacity")], {"h": 7, "w": 24, "x": 0, "y": 19}, "bytes"),
    ],
    "Node CPU/memory/network, spot capacity and storage for the taxi platform.",
)

application = dashboard(
    "app",
    "2. Application - Spark / Flink / ML serving",
    ["bigdata", "spark", "flink", "ml"],
    [
        row("Spark batch and streaming", 0),
        stat("Active executors", "sum(spark_executor_count)", {"h": 4, "w": 4, "x": 0, "y": 1}),
        stat("Shuffle spill (GB)", "sum(spark_shuffle_spill_memory) / 1e9", {"h": 4, "w": 4, "x": 4, "y": 1}, "decgbytes", [{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 5}]),
        stat("Failed stages (1h)", "increase(spark_stage_failed_total[1h])", {"h": 4, "w": 4, "x": 8, "y": 1}, "short", [{"color": "green", "value": None}, {"color": "red", "value": 1}]),
        stat("Kafka consumer lag", "max(kafka_consumergroup_lag{consumergroup=\"spark-taxi-group\"})", {"h": 4, "w": 4, "x": 12, "y": 1}, "short", [{"color": "green", "value": None}, {"color": "yellow", "value": 1000}, {"color": "red", "value": 5000}]),
        stat("Flink checkpoints (1h)", "increase(flink_jobmanager_job_numberOfCompletedCheckpoints[1h])", {"h": 4, "w": 4, "x": 16, "y": 1}),
        stat("Spot interruptions (1h)", "increase(spot_interruption_total[1h])", {"h": 4, "w": 4, "x": 20, "y": 1}),
        timeseries("Shuffle spill by app", [("sum by (app) (spark_shuffle_spill_memory)", "{{app}}")], {"h": 8, "w": 12, "x": 0, "y": 5}, "bytes"),
        timeseries("Checkpoint duration", [("flink_jobmanager_job_lastCheckpointDuration", "last checkpoint"), ("flink_jobmanager_job_lastCheckpointSize", "size")], {"h": 8, "w": 12, "x": 12, "y": 5}),
        timeseries("Executor count vs dynamic allocation limit", [("sum(spark_executor_count)", "executors"), ("max(spark_dynamic_allocation_maxExecutors)", "max")], {"h": 6, "w": 12, "x": 0, "y": 13}),
        timeseries("Kafka lag by topic", [("sum by (topic) (kafka_consumergroup_lag)", "{{topic}}")], {"h": 6, "w": 12, "x": 12, "y": 13}),
        row("ML inference", 19),
        stat("Requests / sec", "sum(rate(ml_server_requests_total[5m]))", {"h": 4, "w": 6, "x": 0, "y": 20}),
        stat("p95 latency (ms)", "histogram_quantile(0.95, sum(rate(ml_server_request_latency_seconds_bucket{endpoint=\"/predict\"}[5m])) by (le)) * 1000", {"h": 4, "w": 6, "x": 6, "y": 20}, "ms", [{"color": "green", "value": None}, {"color": "yellow", "value": 50}, {"color": "red", "value": 100}]),
        stat("Error rate %", "sum(rate(ml_server_requests_total{status=~\"5..\"}[5m])) / sum(rate(ml_server_requests_total[5m])) * 100", {"h": 4, "w": 6, "x": 12, "y": 20}, "percent", [{"color": "green", "value": None}, {"color": "red", "value": 1}]),
        stat("Replicas", "count(up{job=\"ml-server\"} == 1)", {"h": 4, "w": 6, "x": 18, "y": 20}),
        timeseries("Inference latency quantiles", [("histogram_quantile(0.50, sum(rate(ml_server_request_latency_seconds_bucket[5m])) by (le))", "p50"), ("histogram_quantile(0.95, sum(rate(ml_server_request_latency_seconds_bucket[5m])) by (le))", "p95"), ("histogram_quantile(0.99, sum(rate(ml_server_request_latency_seconds_bucket[5m])) by (le))", "p99")], {"h": 8, "w": 12, "x": 0, "y": 24}, "s"),
        timeseries("Load generator RPS and errors", [("sum(rate(loadgen_requests_total[5m]))", "rps"), ("sum(rate(loadgen_requests_total{status=\"error\"}[5m]))", "errors")], {"h": 8, "w": 12, "x": 12, "y": 24}),
    ],
    "Spark shuffle/checkpoints, Kafka lag, ML latency and error rate.",
)

data = dashboard(
    "data",
    "3. Data quality - drift, freshness, forecast",
    ["bigdata", "data-quality", "cost"],
    [
        row("Data quality and drift", 0),
        gauge("Data drift score", "max(data_drift_score)", {"h": 5, "w": 6, "x": 0, "y": 1}, "percentunit", [{"color": "green", "value": None}, {"color": "yellow", "value": 0.15}, {"color": "red", "value": 0.2}]),
        stat("Schema violations (1h)", "increase(schema_violations_total[1h])", {"h": 5, "w": 6, "x": 6, "y": 1}, "short", [{"color": "green", "value": None}, {"color": "red", "value": 1}]),
        stat("Forecast MAPE %", "max(forecast_mape_pct)", {"h": 5, "w": 6, "x": 12, "y": 1}, "percent", [{"color": "green", "value": None}, {"color": "yellow", "value": 12}, {"color": "red", "value": 15}]),
        stat("Forecast ready (last)", "forecast_last_success_timestamp_seconds * 1000", {"h": 5, "w": 6, "x": 18, "y": 1}, "dateTimeAsIso"),
        timeseries("Data drift over time", [("data_drift_score", "drift"), ("0.2", "alert threshold")], {"h": 8, "w": 12, "x": 0, "y": 6}, "percentunit", [{"color": "green", "value": None}, {"color": "red", "value": 0.2}]),
        timeseries("Input freshness (seconds)", [("time() - max(taxi_trips_last_ingest_timestamp_seconds)", "age")], {"h": 8, "w": 12, "x": 12, "y": 6}, "s", [{"color": "green", "value": None}, {"color": "yellow", "value": 300}, {"color": "red", "value": 900}]),
        timeseries("Forecast MAPE by model version", [("forecast_mape_pct", "{{model_version}}")], {"h": 7, "w": 12, "x": 0, "y": 14}, "percent", [{"color": "green", "value": None}, {"color": "red", "value": 15}]),
        timeseries("Rows processed / rejected", [("sum(rate(taxi_rows_processed_total[5m]))", "processed"), ("sum(rate(taxi_rows_rejected_total[5m]))", "rejected")], {"h": 7, "w": 12, "x": 12, "y": 14}),
        row("Cost", 21),
        stat("Monthly cost (USD)", "monthly_cost_usd", {"h": 4, "w": 6, "x": 0, "y": 22}, "currencyUSD"),
        stat("Cost per job (USD)", "cost_per_job_usd", {"h": 4, "w": 6, "x": 6, "y": 22}, "currencyUSD", [{"color": "green", "value": None}, {"color": "yellow", "value": 0.5}]),
        stat("Cost savings vs baseline %", "cost_savings_pct", {"h": 4, "w": 6, "x": 12, "y": 22}, "percent", [{"color": "red", "value": None}, {"color": "green", "value": 35}]),
        stat("Spot share %", "spot_share_pct", {"h": 4, "w": 6, "x": 18, "y": 22}, "percent"),
        timeseries("Daily spend by queue", [("sum by (queue) (daily_spend_usd)", "{{queue}}")], {"h": 8, "w": 12, "x": 0, "y": 26}, "currencyUSD"),
        timeseries("Cost savings trajectory", [("cost_savings_pct", "savings"), ("35", "target")], {"h": 8, "w": 12, "x": 12, "y": 26}, "percent", [{"color": "green", "value": None}, {"color": "yellow", "value": 35}]),
    ],
    "Drift, schema compliance, forecast deadline/MAPE and cost efficiency.",
)

for name, board in {
    "infrastructure.json": infrastructure,
    "application.json": application,
    "data.json": data,
}.items():
    (OUT / name).write_text(
        json.dumps(board, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"wrote {OUT / name}")
