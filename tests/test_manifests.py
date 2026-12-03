from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_all(relative: str) -> list[dict]:
    docs = yaml.safe_load_all((ROOT / relative).read_text(encoding="utf-8"))
    return [doc for doc in docs if doc]


def first_kind(relative: str, kind: str) -> dict:
    for doc in load_all(relative):
        if doc.get("kind") == kind:
            return doc
    raise AssertionError(f"{kind} not found in {relative}")


def test_all_manifest_yaml_is_parseable() -> None:
    files = list((ROOT / "kubernetes").rglob("*.yaml"))
    assert files, "no Kubernetes manifests found"
    for path in files:
        list(yaml.safe_load_all(path.read_text(encoding="utf-8")))


def test_spark_application() -> None:
    app = first_kind("kubernetes/manifests/spark-app.yaml", "SparkApplication")
    conf = app["spec"]["sparkConf"]
    assert conf["spark.dynamicAllocation.enabled"] == "true"
    assert conf["spark.dynamicAllocation.minExecutors"] == "5"
    assert conf["spark.dynamicAllocation.maxExecutors"] == "100"
    assert conf["spark.memory.fraction"] == "0.6"
    assert app["spec"]["executor"]["nodeSelector"]["lifecycle"] == "spot"
    assert app["spec"]["driver"]["nodeSelector"]["lifecycle"] == "on-demand"
    assert any(t["key"] == "spot" for t in app["spec"]["executor"]["tolerations"])
    assert app["spec"]["executor"]["affinity"]["podAntiAffinity"]


def test_flink_stateful_deployment() -> None:
    app = first_kind("kubernetes/manifests/flink-app.yaml", "FlinkDeployment")
    assert app["spec"]["job"]["upgradeMode"] == "stateful"
    assert app["spec"]["job"]["savepointPath"].startswith("s3://")
    assert app["spec"]["taskManager"]["replicas"] >= 4

    sts = first_kind("kubernetes/manifests/flink-taskmanager-statefulset.yaml", "StatefulSet")
    assert sts["spec"]["volumeClaimTemplates"]
    assert sts["spec"]["template"]["spec"]["affinity"]["podAntiAffinity"]


def test_keda_kafka_scaler() -> None:
    obj = first_kind("kubernetes/manifests/keda-scaledobject.yaml", "ScaledObject")
    trigger = obj["spec"]["triggers"][0]
    assert trigger["type"] == "kafka"
    assert trigger["metadata"]["lagThreshold"] == "1000"
    assert trigger["metadata"]["topic"] == "taxi-trips"


def test_cluster_autoscaler_policy() -> None:
    cm = first_kind("kubernetes/manifests/cluster-autoscaler-config.yaml", "ConfigMap")
    assert "scaleDownUtilizationThreshold: 0.5" in cm["data"]["config"]
    assert "scaleDownUnneededTime: 30m" in cm["data"]["config"]


def test_yarn_capacity_scheduler() -> None:
    root = ET.parse(ROOT / "kubernetes/yarn/capacity-scheduler.xml").getroot()
    props = {}
    for prop in root.findall("property"):
        props[prop.findtext("name")] = prop.findtext("value")
    assert props["yarn.scheduler.capacity.root.queues"] == "default,etl,ml"
    assert props["yarn.scheduler.capacity.root.etl.capacity"] == "60"
    assert props["yarn.scheduler.capacity.root.ml.capacity"] == "30"
    assert props["yarn.scheduler.capacity.root.default.capacity"] == "10"


def test_gpu_job_profile() -> None:
    job = first_kind("kubernetes/manifests/gpu-job.yaml", "Job")
    pod = job["spec"]["template"]["spec"]
    container = pod["containers"][0]
    args = " ".join(container["args"])
    assert "spark.plugins=com.nvidia.spark.SQLPlugin" in args
    assert "spark.task.resource.gpu.amount=0.25" in args
    assert pod["nodeSelector"]["accelerator"] == "nvidia-gpu"
    assert any(t["key"] == "nvidia.com/gpu" for t in pod["tolerations"])
    assert container["resources"]["limits"]["nvidia.com/gpu"] == 1


def test_gpu_manifest_kubectl_dry_run() -> None:
    """Real dry-run when kubectl exists; explicit macOS fallback otherwise."""
    try:
        subprocess.run(["kubectl", "version", "--client"], check=True, capture_output=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        pytest.skip("kubectl unavailable on this stand - static validation already done")
    result = subprocess.run(
        ["kubectl", "apply", "--dry-run=client", "-f",
         str(ROOT / "kubernetes/manifests/gpu-job.yaml")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_prometheus_and_alerts() -> None:
    prometheus = (ROOT / "monitoring/prometheus/prometheus.yml").read_text(encoding="utf-8")
    assert "kubernetes-nodes" in prometheus
    assert "ml-server:8000" in prometheus
    assert "rule_files" in prometheus

    alerts = yaml.safe_load(
        (ROOT / "monitoring/prometheus/alerts.yml").read_text(encoding="utf-8")
    )
    names = {rule["alert"] for group in alerts["groups"] for rule in group["rules"]}
    assert {"HighShuffleSpill", "HighDataDrift", "ForecastDeadlineMissed"} <= names


def test_grafana_dashboards() -> None:
    dashboards = sorted((ROOT / "monitoring/grafana/dashboards").glob("*.json"))
    assert [p.name for p in dashboards] == [
        "application.json",
        "data.json",
        "infrastructure.json",
    ]
    for path in dashboards:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["panels"], f"{path.name} has no panels"
        assert data["title"]


def test_ci_cd_workflows() -> None:
    ci = (ROOT / "cicd/.github/workflows/ci.yml").read_text(encoding="utf-8")
    deploy = (ROOT / "cicd/.github/workflows/deploy.yml").read_text(encoding="utf-8")
    assert "great_expectations" in ci or "data_validation" in ci
    assert "pytest" in ci
    assert "canary" in deploy.lower()
    assert "rollback" in deploy.lower()
    assert "check_metrics.py" in deploy


def test_dvc_and_delta() -> None:
    assert (ROOT / "dvc.yaml").exists()
    assert (ROOT / "cicd/dvc/config").exists()
    assert "VERSION AS OF" in (ROOT / "cicd/delta/versioning.sql").read_text(encoding="utf-8")
    assert "ArchiveStorageHandler" in (ROOT / "cicd/delta/tiering.sql").read_text(encoding="utf-8")


def test_docker_compose_contract() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    for name in [
        "kafka", "redis-feature-store", "spark-master", "spark-worker",
        "ml-server", "prometheus", "grafana", "load-generator", "k8s-bootstrap",
    ]:
        assert name in services, f"missing service {name}"
    limits = services["spark-worker"]["deploy"]["resources"]["limits"]
    assert float(limits["cpus"]) == 8
    assert limits["memory"] == "24G"
    assert services["grafana"]["ports"]
    assert services["load-generator"]["build"]


def test_dockerfiles_are_optimized() -> None:
    spark = (ROOT / "docker/spark/Dockerfile").read_text(encoding="utf-8")
    ml = (ROOT / "docker/ml_server/Dockerfile").read_text(encoding="utf-8")
    assert spark.upper().count("FROM ") >= 2
    assert ml.upper().count("FROM ") >= 2
    assert "UseContainerSupport" in spark
    assert "MaxRAMPercentage" in spark
    assert "USER spark" in spark
    assert "USER app" in ml
    assert "HEALTHCHECK" in ml
