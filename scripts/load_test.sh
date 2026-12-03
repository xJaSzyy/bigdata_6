set -euo pipefail
cd "$(dirname "$0")/.."

MODE="${MODE:-normal}"
RATE="${RATE:-1000}"
DURATION="${DURATION:-300}"
case "${MODE}" in
  normal)  RATE="${RATE}" ;;
  peak)    RATE="${RATE}" ;;
  failure) RATE="${RATE}" ;;
  *) echo "unknown MODE=${MODE}"; exit 1 ;;
esac

mkdir -p reports
echo "load profile: MODE=${MODE} RATE=${RATE} DURATION=${DURATION}s"

docker compose run --rm \
  -e MODE="${MODE}" \
  -e RATE="${RATE}" \
  -e DURATION="${DURATION}" \
  -e TARGET_URL="http://ml-server:8000" \
  load-generator | tee "reports/load_test_${MODE}.log"

echo "summary saved to reports/load_test_${MODE}.log"
