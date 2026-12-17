#!/usr/bin/env bash
# ЛР7: запуск серії вимірювань для одного типу ingress.
#
#   ./lab7/run-lab7.sh nodeport       # http://127.0.0.1:30080 (Service proxy, NodePort)
#   ./lab7/run-lab7.sh loadbalancer   # http://<EXTERNAL-IP>:18081 (Service proxy-lb)
#
# Для кожного повтору:
#   - у фоні знімаються kubectl top pods (results/lr7/top-<mode>-<i>.txt);
#   - k6 виконує k6/ingress.js (results/lr7/<mode>-<i>.json).
# Потім ./lab7/summarize.py зводить усе в таблицю.
set -euo pipefail

cd "$(dirname "$0")/.."

MODE=${1:-}
NS=${NS:-ais-lab6}
OUT=${OUT:-results/lr7}
RUNS=${RUNS:-3}
TPS=${TPS:-30}
BATCH=${BATCH:-5}
DURATION=${DURATION:-60s}
WARMUP=${WARMUP:-10s}
# kubectl top віддає метрики metrics-server із затримкою ~10-15 с, тому
# перші знімки після старту навантаження ще показують простій. Знімаємо
# CPU у сталій фазі: початок через TOP_DELAY секунд, далі кожні SINTERVAL.
TOP_DELAY=${TOP_DELAY:-18}
SAMPLES=${SAMPLES:-8}
SINTERVAL=${SINTERVAL:-5}

case "$MODE" in
  nodeport)
    BASE=${BASE_URL:-http://127.0.0.1:30080}
    ;;
  loadbalancer)
    if [[ -z "${BASE_URL:-}" ]]; then
      IP=$(kubectl -n "$NS" get svc proxy-lb \
        -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null || true)
      if [[ -z "$IP" ]]; then
        IP=$(kubectl -n "$NS" get svc proxy-lb \
          -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || true)
      fi
      if [[ -z "$IP" ]]; then
        echo "ПОМИЛКА: у Service proxy-lb немає EXTERNAL-IP. Запустіть 'minikube tunnel'." >&2
        exit 1
      fi
      BASE="http://$IP:18081"
    fi
    ;;
  *)
    echo "Використання: $0 nodeport|loadbalancer" >&2
    exit 1
    ;;
esac

mkdir -p "$OUT"

echo "== ЛР7: ingress=$MODE  BASE=$BASE  TPS=$TPS  BATCH=$BATCH  DURATION=$DURATION"
curl -fsS "$BASE/health"; echo

echo
echo "== прогрів $WARMUP (не входить у результати)"
k6 run -q -e BASE_URL="$BASE" -e TPS="$TPS" -e BATCH="$BATCH" \
  -e DURATION="$WARMUP" k6/ingress.js \
  > "$OUT/warmup-$MODE.log" 2>&1 || true

for i in $(seq "$RUNS"); do
  echo
  echo "===== $MODE: повтор $i/$RUNS"
  ( sleep "$TOP_DELAY"; \
    ./k8s/top-samples.sh "$OUT/top-$MODE-$i.txt" "$SAMPLES" "$SINTERVAL" ) &
  TOP_PID=$!
  k6 run -e BASE_URL="$BASE" -e TPS="$TPS" -e BATCH="$BATCH" \
    -e DURATION="$DURATION" \
    --summary-export "$OUT/$MODE-$i.json" k6/ingress.js \
    > "$OUT/$MODE-$i.log" 2>&1 || true
  wait "$TOP_PID" || true
  echo "k6: $(grep -E 'http_reqs|http_req_duration|http_req_failed' "$OUT/$MODE-$i.log" | tail -3 | tr '\n' ' ')"
done

echo
echo "Готово: $OUT"
