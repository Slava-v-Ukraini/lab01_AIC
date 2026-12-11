#!/usr/bin/env bash
# ЛР6: швидка перевірка розгорнутої системи.
#   ./k8s/check.sh
set -euo pipefail

NS=ais-lab6
BASE=${BASE_URL:-http://127.0.0.1:8080}

echo "== Поди"
kubectl -n "$NS" get pods -o wide

echo
echo "== Усі об'єкти namespace"
kubectl -n "$NS" get all

echo
echo "== /health"
curl -s "$BASE/health"; echo
echo "== /ready"
curl -s "$BASE/ready"; echo

echo
echo "== 12 запитів /health: розподіл по подах"
for _ in $(seq 12); do curl -s "$BASE/health"; echo; done \
  | grep -o 'instance":"[^"]*' | sort | uniq -c

echo
echo "== POST /api/v1/vacancies (заголовки)"
curl -si -X POST "$BASE/api/v1/vacancies" \
  -H 'Content-Type: application/json' \
  -d '{"title":"k8s-check"}' \
  | grep -iE '^HTTP/|x-instance-id|x-lab-client-ip'

echo
echo "== kubectl top pods"
kubectl -n "$NS" top pods
