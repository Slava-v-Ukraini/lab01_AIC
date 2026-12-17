#!/usr/bin/env bash
# ЛР8: один сталий тест 30 TPS на NodePort + зняття метрик із Prometheus.
#
#   ./lab8/run-phase.sh baseline
#   ./lab8/run-phase.sh tuned-v1
#
# Результати: results/lr8/<label>-k6.json/.log, <label>-prom.json.
set -euo pipefail

cd "$(dirname "$0")/.."

LABEL=${1:?Використання: $0 <label>}
OUT=${OUT:-results/lr8}
BASE=${BASE_URL:-http://127.0.0.1:30080}
PROM_URL=${PROM_URL:-http://127.0.0.1:19090}
TPS=${TPS:-30}
BATCH=${BATCH:-5}
DURATION=${DURATION:-60s}
# 70s прогріву: PromQL rate(...[1m]) на початку вимірюваного інтервалу
# дивиться на попередню хвилину, тому вона має містити лише стале
# навантаження (без старту подів і простою).
WARMUP=${WARMUP:-70s}
NS=ais-lab6

mkdir -p "$OUT"

echo "== ЛР8: $LABEL, TPS=$TPS, BATCH=$BATCH, DURATION=$DURATION"
echo "== health: $(curl -fsS "$BASE/health")"
echo "== перевірка Prometheus"
curl -fsS "$PROM_URL/-/ready" >/dev/null
curl -fsS "$PROM_URL/api/v1/targets" | python3 -c "
import sys, json
d = json.load(sys.stdin)['data']['activeTargets']
up = sum(1 for t in d if t['health'] == 'up')
print(f'   targets: {up}/{len(d)} up')"
echo "== pods:"
kubectl -n "$NS" get pods -o wide
PODS=$(kubectl -n "$NS" get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' | paste -sd, -)
echo "== фіксуємо поди для метрик: $PODS"
kubectl -n "$NS" get deploy -o custom-columns='NAME:.metadata.name,REPLICAS:.spec.replicas,REQ_CPU:.spec.template.spec.containers[0].resources.requests.cpu,LIM_CPU:.spec.template.spec.containers[0].resources.limits.cpu,REQ_MEM:.spec.template.spec.containers[0].resources.requests.memory,LIM_MEM:.spec.template.spec.containers[0].resources.limits.memory' > "$OUT/$LABEL-resources.txt"

echo
echo "== прогрів $WARMUP (не входить у результати)"
k6 run -q -e BASE_URL="$BASE" -e TPS="$TPS" -e BATCH="$BATCH" \
  -e DURATION="$WARMUP" k6/ingress.js \
  > "$OUT/$LABEL-warmup.log" 2>&1 || true

echo
echo "== тест $LABEL: $DURATION"
START=$(date +%s.%N)
k6 run -e BASE_URL="$BASE" -e TPS="$TPS" -e BATCH="$BATCH" \
  -e DURATION="$DURATION" --summary-export "$OUT/$LABEL-k6.json" k6/ingress.js \
  > "$OUT/$LABEL-k6.log" 2>&1 || true
END=$(date +%s.%N)

grep -E 'http_req_duration|http_req_failed|http_reqs|dropped_iterations' \
  "$OUT/$LABEL-k6.log" | tail -6 || true

echo
echo "== метрики Prometheus за інтервал тесту"
python3 lab8/prom_metrics.py --start "$START" --end "$END" \
  --prom-url "$PROM_URL" --pods "$PODS" --out "$OUT/$LABEL-prom.json"

kubectl -n "$NS" get pods -o wide > "$OUT/$LABEL-pods.txt"
kubectl -n "$NS" top pods > "$OUT/$LABEL-top.txt" 2>&1 || true
echo "== готово: $OUT/$LABEL-*"
