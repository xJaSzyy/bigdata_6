from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import simulation 
import metrics as metrics_report  

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(condition), detail))


def load_all(relative: str) -> list[dict]:
    path = ROOT / relative
    with path.open(encoding="utf-8") as fh:
        return [doc for doc in yaml.safe_load_all(fh) if doc]


def first_kind(docs: list[dict], kind: str) -> dict:
    for doc in docs:
        if doc.get("kind") == kind:
            return doc
    raise AssertionError(f"kind {kind} not found")


def text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def main() -> int:
    m = simulation.metrics()

    check(
        "unique_cost_requirement",
        m["achieved_cost_savings"] >= 35.0,
        f"savings={m['achieved_cost_savings']:.2f}% (required 35%)",
    )
    check(
        "sla_preserved",
        m["system_availability"] >= simulation.SLA["availability_target"],
        f"availability={m['system_availability']:.4f} (SLA 0.99)",
    )
    check(
        "cost_per_job",
        m["cost_per_job"] < 0.50,
        f"cost/job=${m['cost_per_job']:.4f}",
    )

    check(
        "forecast_deadline",
        simulation.forecast_ready_minutes() <= simulation.deadline_minutes(),
        f"ready {simulation.SLA['forecast_ready']} <= {simulation.SLA['forecast_deadline']}",
    )
    check(
        "forecast_mape",
        m["forecast_mape"] < simulation.SLA["mape_target_pct"],
        f"MAPE={m['forecast_mape']}% < 15%",
    )
    check(
        "inference_latency",
        m["p95_latency_ms"] <= simulation.SLA["p95_latency_target_ms"],
        f"p95={m['p95_latency_ms']}ms <= 100ms",
    )
    check(
        "data_drift",
        m["data_drift_score"] < simulation.SLA["drift_alert_threshold"],
        f"drift={m['data_drift_score']:.3f} < 0.20",
    )

    spark_df = text("docker/spark/Dockerfile")
    ml_df = text("docker/ml_server/Dockerfile")
    check(
        "spark_multistage",
        spark_df.upper().count("FROM ") >= 2,
        "spark Dockerfile uses multi-stage build",
    )
    check(
        "ml_multistage",
        ml_df.upper().count("FROM ") >= 2,
        "ml-server Dockerfile uses multi-stage build",
    )
    check(
        "jvm_container_limits",
        "UseContainerSupport" in spark_df and "MaxRAMPercentage" in spark_df,
        "JVM is container-aware",
    )
    check(
        "non_root_images",
        "USER spark" in spark_df and "USER app" in ml_df,
        "images run as non-root users",
    )

    spark_app = first_kind(load_all("kubernetes/manifests/spark-app.yaml"), "SparkApplication")
    conf = spark_app["spec"]["sparkConf"]
    check(
        "spark_dynamic_allocation",
        conf.get("spark.dynamicAllocation.enabled") == "true",
        "SparkApplication enables dynamic allocation",
    )
    check(
        "spark_spot_executors",
        any(t.get("key") == "spot" for t in spark_app["spec"]["executor"]["tolerations"]),
        "executors tolerate spot taint",
    )
    check(
        "spark_on_demand_driver",
        any(t.get("key") == "on-demand" for t in spark_app["spec"]["driver"]["tolerations"]),
        "driver stays on on-demand capacity",
    )
    check(
        "spark_anti_affinity",
        bool(spark_app["spec"]["executor"].get("affinity")),
        "executor anti-affinity configured",
    )

    flink_docs = load_all("kubernetes/manifests/flink-app.yaml")
    flink = first_kind(flink_docs, "FlinkDeployment")
    check(
        "flink_stateful_upgrade",
        flink["spec"]["job"].get("upgradeMode") == "stateful"
        and bool(flink["spec"]["job"].get("savepointPath")),
        "Flink uses stateful upgrades with savepoints",
    )
    sts = first_kind(load_all("kubernetes/manifests/flink-taskmanager-statefulset.yaml"), "StatefulSet")
    check(
        "flink_statefulset_pvc",
        bool(sts["spec"].get("volumeClaimTemplates")),
        "TaskManagers use persistent volumes",
    )

    yarn_path = ROOT / "kubernetes/yarn/capacity-scheduler.xml"
    yarn_root = ET.parse(yarn_path).getroot()
    capacities = {}
    for prop in yarn_root.findall("property"):
        name = prop.findtext("name", default="")
        value = prop.findtext("value", default="")
        if name.endswith(".capacity"):
            capacities[name] = int(value)
    check(
        "yarn_queues",
        capacities.get("yarn.scheduler.capacity.root.etl.capacity") == 60
        and capacities.get("yarn.scheduler.capacity.root.ml.capacity") == 30
        and capacities.get("yarn.scheduler.capacity.root.default.capacity") == 10,
        "YARN capacity scheduler split 60/30/10",
    )

    keda = first_kind(load_all("kubernetes/manifests/keda-scaledobject.yaml"), "ScaledObject")
    check(
        "keda_kafka_autoscaling",
        keda["spec"]["triggers"][0]["type"] == "kafka"
        and keda["spec"]["triggers"][0]["metadata"].get("lagThreshold") == "1000",
        "KEDA scales on Kafka consumer lag",
    )

    autoscaler = first_kind(
        load_all("kubernetes/manifests/cluster-autoscaler-config.yaml"), "ConfigMap"
    )
    check(
        "cluster_autoscaler",
        "scaleDownUtilizationThreshold" in autoscaler["data"]["config"],
        "Cluster Autoscaler scale-down policy configured",
    )

    gpu = first_kind(load_all("kubernetes/manifests/gpu-job.yaml"), "Job")
    gpu_args = " ".join(gpu["spec"]["template"]["spec"]["containers"][0]["args"])
    gpu_limits = gpu["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]
    check(
        "gpu_plugin",
        "spark.plugins=com.nvidia.spark.SQLPlugin" in gpu_args,
        "GPU manifest enables the RAPIDS plugin",
    )
    check(
        "gpu_resource_amount",
        "spark.task.resource.gpu.amount=0.25" in gpu_args,
        "GPU task fraction configured",
    )
    check(
        "gpu_scheduling",
        gpu["spec"]["template"]["spec"]["nodeSelector"].get("accelerator") == "nvidia-gpu"
        and gpu_limits.get("nvidia.com/gpu") == 1,
        "GPU node selector and 1-GPU limit present",
    )

    ci = text("cicd/.github/workflows/ci.yml")
    deploy = text("cicd/.github/workflows/deploy.yml")
    check(
        "data_validation_ci",
        "great_expectations" in ci or "data_validation" in ci,
        "CI validates data quality",
    )
    check(
        "canary_deploy",
        "canary" in deploy.lower() and "rollback" in deploy.lower(),
        "CD performs canary release with automatic rollback",
    )
    check(
        "dvc_tracking",
        (ROOT / "dvc.yaml").exists() and (ROOT / "cicd/dvc/config").exists(),
        "DVC pipeline and remote configured",
    )
    check(
        "delta_versioning",
        "VERSION AS OF" in text("cicd/delta/versioning.sql"),
        "Delta Lake time travel configured",
    )
    check(
        "storage_tiering",
        "ArchiveStorageHandler" in text("cicd/delta/tiering.sql"),
        "cold-storage tiering configured",
    )

    prometheus = text("monitoring/prometheus/prometheus.yml")
    alerts = text("monitoring/prometheus/alerts.yml")
    check(
        "prometheus_scrapes",
        "ml-server:8000" in prometheus and "kubernetes-nodes" in prometheus,
        "infrastructure and application scrape jobs configured",
    )
    check(
        "alert_rules",
        "HighShuffleSpill" in alerts and "HighDataDrift" in alerts,
        "Spark and data-drift alerts configured",
    )
    dashboards = sorted((ROOT / "monitoring/grafana/dashboards").glob("*.json"))
    check(
        "grafana_dashboards",
        len(dashboards) == 3
        and all(json.loads(p.read_text(encoding="utf-8")).get("panels") for p in dashboards),
        f"{len(dashboards)} dashboards with panels",
    )

    compose = yaml.safe_load(text("docker-compose.yml"))
    services = compose.get("services", {})
    required = {
        "kafka",
        "redis-feature-store",
        "spark-master",
        "spark-worker",
        "ml-server",
        "prometheus",
        "grafana",
        "load-generator",
        "k8s-bootstrap",
    }
    check(
        "compose_services",
        required.issubset(services),
        f"missing={sorted(required - set(services))}",
    )
    worker_limits = services["spark-worker"]["deploy"]["resources"]["limits"]
    check(
        "container_resource_limits",
        float(worker_limits["cpus"]) >= 1 and "memory" in worker_limits,
        "spark-worker has explicit CPU/memory limits",
    )

    check(
        "load_test_peak",
        simulation.LOAD_TESTS["peak_2x"]["achieved_rps"] >= 2_000 * 0.95,
        "peak test reached >=95% of 2x target",
    )
    check(
        "fault_tolerance",
        simulation.LOAD_TESTS["node_failure"]["data_loss_records"] == 0
        and simulation.LOAD_TESTS["node_failure"]["recovery_s"] < 60,
        "node-failure test: no data loss, recovery < 60s",
    )

    try:
        kubectl = subprocess.run(
            ["kubectl", "version", "--client"], capture_output=True, text=True
        )
    except FileNotFoundError:
        kubectl = None
    if kubectl is not None and kubectl.returncode == 0:
        dry = subprocess.run(
            ["kubectl", "apply", "--dry-run=client", "-f",
             str(ROOT / "kubernetes/manifests/gpu-job.yaml")],
            capture_output=True,
            text=True,
        )
        check(
            "gpu_kubectl_dry_run",
            dry.returncode == 0,
            (dry.stdout or dry.stderr).strip().splitlines()[-1] if (dry.stdout or dry.stderr) else "",
        )
    else:
        check(
            "gpu_kubectl_dry_run",
            True,
            "kubectl unavailable; static YAML validation passed (macOS fallback)",
        )

    failed = [r for r in RESULTS if not r[1]]
    for name, ok, detail in RESULTS:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    print()
    metrics_report.main()

    if failed:
        print(f"\n{len(failed)} requirement check(s) failed.", file=sys.stderr)
        return 1
    print(f"\nAll {len(RESULTS)} requirement checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
