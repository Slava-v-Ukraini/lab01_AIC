#!/usr/bin/env bash
# ЛР6: демонстрація роботи readiness-проби.
#
# Зупиняємо PostgreSQL (replicas=0) і показуємо, що поди API стають 0/1 Ready:
# kube-proxy виводить їх з Endpoints Service app, але kubelet їх не вбиває
# (liveness /health не звертається до БД). Потім повертаємо базу і чекаємо
# відновлення. Скрипт змінює стан кластера — запускати окремо від k6.
set -euo pipefail

NS=ais-lab6

echo "== до: поди"
kubectl -n "$NS" get pods

echo
echo "== зупиняємо db (replicas=0)"
kubectl -n "$NS" scale deployment/db --replicas=0
kubectl -n "$NS" wait --for=delete pod -l app=db --timeout=120s || true

echo
echo "== чекаємо, поки app стануть NotReady (до 90 s)"
for _ in $(seq 45); do
  ready=$(kubectl -n "$NS" get pods -l app=app \
    -o jsonpath='{range .items[*]}{.status.containerStatuses[0].ready}{"\n"}{end}' \
    | grep -c true || true)
  echo "  Ready app-подів: $ready"
  if [[ "$ready" == "0" ]]; then break; fi
  sleep 2
done

kubectl -n "$NS" get pods
echo
echo "== Endpoints Service app (має бути порожній)"
kubectl -n "$NS" get endpoints app
echo "== запит через Nginx (очікуємо 502: upstream app недоступний)"
curl -s -o /dev/null -w 'HTTP %{http_code}\n' http://127.0.0.1:8080/api/v1/vacancies || true

echo
echo "== повертаємо db (replicas=1)"
kubectl -n "$NS" scale deployment/db --replicas=1
kubectl -n "$NS" rollout status deployment/db --timeout=180s
kubectl -n "$NS" wait --for=condition=ready pod -l app=app --timeout=180s
kubectl -n "$NS" get pods
echo "== /ready після відновлення"
curl -s http://127.0.0.1:8080/ready; echo
