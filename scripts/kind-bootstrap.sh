set -uo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-lab6}"
WORKSPACE="${WORKSPACE:-/workspace}"
K8S_ENABLED="${K8S_ENABLED:-true}"

log() { printf '[bootstrap] %s\n' "$*"; }

if [[ "${K8S_ENABLED}" != "true" ]]; then
  log "K8S_ENABLED=false - skipping cluster provisioning"
  exit 0
fi

if ! docker info >/dev/null 2>&1; then
  log "Docker socket not reachable - stack-only mode, skipping kind"
  exit 0
fi

if kind get clusters 2>/dev/null | grep -qx "${CLUSTER_NAME}"; then
  log "kind cluster ${CLUSTER_NAME} already exists"
else
  log "creating kind cluster ${CLUSTER_NAME}"
  kind create cluster --name "${CLUSTER_NAME}" \
    --image kindest/node:v1.27.3 \
    --wait 180s \
    --config - <<EOF
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
networking:
  apiServerAddress: "0.0.0.0"
nodes:
  - role: control-plane
    extraPortMappings:
      - containerPort: 30080
        hostPort: 30080
        protocol: TCP
  - role: worker
  - role: worker
EOF
fi

API_PORT="$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}' | sed 's/.*://')"
kubectl config set-cluster "kind-${CLUSTER_NAME}" \
  --server="https://host.docker.internal:${API_PORT}" \
  --insecure-skip-tls-verify=true >/dev/null

kubectl wait --for=condition=Ready nodes --all --timeout=180s || true

log "loading locally built lab images into kind"
for image in \
  devops-lab6/spark:3.3.0-opt \
  devops-lab6/ml-server:1.4.0 \
  devops-lab6/redis-feature-store:7.2; do
  kind load docker-image "${image}" --name "${CLUSTER_NAME}" >/dev/null 2>&1 \
    || log "warning: could not load ${image} into kind"
done

log "installing metrics-server (HPA) and KEDA (event-driven autoscaling)"
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml >/dev/null 2>&1 || true
kubectl patch deployment metrics-server -n kube-system --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' \
  >/dev/null 2>&1 || true
kubectl apply -f https://github.com/kedacore/keda/releases/download/v2.14.0/keda-2.14.0.yaml >/dev/null 2>&1 || true

log "installing Spark and Flink operators"
kubectl apply -f "${WORKSPACE}/kubernetes/spark-operator/spark-operator.yaml" || true
kubectl apply -f "${WORKSPACE}/kubernetes/flink-operator/flink-operator.yaml" || true
kubectl wait --for=condition=Established \
  crd/sparkapplications.sparkoperator.k8s.io \
  crd/flinkdeployments.flink.apache.org --timeout=120s || true

log "applying platform manifests"
for manifest in \
  namespace.yaml \
  storageclass.yaml \
  kafka.yaml \
  feature-store.yaml \
  ml-server.yaml \
  networkpolicy.yaml \
  flink-taskmanager-statefulset.yaml \
  flink-app.yaml \
  spark-app.yaml \
  spark-stream-consumer.yaml \
  cluster-autoscaler-config.yaml \
  gpu-job.yaml; do
  kubectl apply -f "${WORKSPACE}/kubernetes/manifests/${manifest}" || \
    log "warning: ${manifest} was not fully applied (CRD may still be starting)"
done

kubectl apply -f "${WORKSPACE}/kubernetes/manifests/keda-scaledobject.yaml" || \
  log "warning: KEDA CRDs not ready, ScaledObject skipped"

log "installing Kubernetes Dashboard"
kubectl apply -f https://raw.githubusercontent.com/kubernetes/dashboard/v2.7.0/aio/deploy/recommended.yaml >/dev/null 2>&1 || true
kubectl create serviceaccount dashboard-admin -n kubernetes-dashboard >/dev/null 2>&1 || true
kubectl create clusterrolebinding dashboard-admin \
  --clusterrole=cluster-admin \
  --serviceaccount=kubernetes-dashboard:dashboard-admin >/dev/null 2>&1 || true

log "cluster ready: kubectl get pods -n bigdata-prod"
kubectl get nodes || true
kubectl get pods -n bigdata-prod || true

log "starting kubectl proxy on :8001 (dashboard UI)"
exec kubectl proxy --address=0.0.0.0 --port=8001 --accept-hosts='.*'
