set -euo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-lab6}"

if command -v kind >/dev/null 2>&1; then
  kind delete cluster --name "${CLUSTER_NAME}" || true
else
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
    kindest/node:v1.27.3 true
  echo "kind CLI not installed on the host; use: docker compose run --rm k8s-bootstrap kind delete cluster --name ${CLUSTER_NAME}"
fi

echo "Removing lab compose volumes..."
docker compose down -v
