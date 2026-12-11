#!/usr/bin/env bash
# ЛР6: повна серія навантажувальних тестів.
#
#   ./k6/run-tests.sh          # ~10 хв: smoke, steady, рівні, breakpoint, 8/32 VU
#
# Результати: results/lr6/*.json (--summary-export), top-*.txt (kubectl top),
# rows-before.txt / rows-after.txt (доказ запису в PostgreSQL).
set -euo pipefail

cd "$(dirname "$0")/.."
OUT=results/lr6
mkdir -p "$OUT"

STEADY_RATE=${STEADY_RATE:-25}
STEADY_DURATION=${STEADY_DURATION:-60s}
LEVELS=${LEVELS:-"50 100 150 200 250"}
RAMP=${RAMP:-5m}

echo "== рядків у vacancies до тестів"
./k8s/count-rows.sh | tee "$OUT/rows-before.txt"

echo
echo "===== smoke (1 транзакція)"
k6 run -e SCENARIO=smoke --summary-export "$OUT/smoke.json" k6/post.js

echo
echo "===== steady ${STEADY_RATE} TPS, ${STEADY_DURATION}"
./k8s/top-samples.sh "$OUT/top-steady.txt" 20 3 &
TOP=$!
k6 run -e SCENARIO=steady -e RATE="$STEADY_RATE" -e DURATION="$STEADY_DURATION" \
  --summary-export "$OUT/steady.json" k6/post.js || true
kill "$TOP" 2>/dev/null || true

for rate in $LEVELS; do
  echo
  echo "===== steady ${rate} TPS, 20s"
  k6 run -e SCENARIO=steady -e RATE="$rate" -e DURATION=20s \
    --summary-export "$OUT/rate-$rate.json" k6/post.js || true
done

echo
echo "===== breakpoint 10 -> 200 TPS за ${RAMP}"
./k8s/top-samples.sh "$OUT/top-breakpoint.txt" 110 5 &
TOP=$!
k6 run -e SCENARIO=breakpoint -e RATE_START=10 -e RATE_END=200 -e RAMP="$RAMP" \
  --summary-export "$OUT/breakpoint.json" k6/post.js || true
kill "$TOP" 2>/dev/null || true

for vus in 8 32; do
  echo
  echo "===== POST ${vus} VU, 20s"
  k6 run -e SCENARIO=vus -e VUS="$vus" -e DURATION=20s \
    --summary-export "$OUT/post-$vus.json" k6/post.js || true

  echo
  echo "===== GET ${vus} VU, 20s (як ЛР5)"
  k6 run -e VUS="$vus" -e DURATION=20s \
    --summary-export "$OUT/get-$vus.json" k6/read.js || true
done

echo
echo "== рядків у vacancies після тестів"
./k8s/count-rows.sh | tee "$OUT/rows-after.txt"

echo
echo "Готово: $OUT"
