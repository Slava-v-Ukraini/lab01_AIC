#!/usr/bin/env bash
# ЛР6: розгортання HR-системи в Kubernetes (minikube).
#
#   ./k8s/deploy.sh                # зібрати образ, завантажити в minikube і застосувати маніфести
#   ./k8s/deploy.sh --skip-build   # тільки застосувати маніфести (образ уже в кластері)
#
# Secret із паролем і ConfigMap зі схемою генеруються з .env та schema.sql,
# тому в git не потрапляють ні пароль, ні дубль SQL.
set -euo pipefail

cd "$(dirname "$0")/.."

NS=ais-lab6
IMAGE=${IMAGE:-ais-lab6-api:lab}

if [[ ! -f .env ]]; then
  echo "ПОМИЛКА: немає .env з POSTGRES_USER / POSTGRES_PASSWORD / POSTGRES_DB" >&2
  echo "Скопіюйте .env.example у .env і заповніть значення." >&2
  exit 1
fi

if [[ "${1:-}" != "--skip-build" ]]; then
  echo "==> docker build -t $IMAGE api/"
  docker build -t "$IMAGE" api/
  echo "==> minikube image load $IMAGE"
  minikube image load "$IMAGE"
fi

echo "==> namespace $NS"
kubectl apply -f k8s/00-namespace.yaml

echo "==> Secret db-credentials (з .env, CRLF вирізаємо)"
SECRET_TMP=$(mktemp)
tr -d '\r' < .env > "$SECRET_TMP"
kubectl -n "$NS" create secret generic db-credentials \
  --from-env-file="$SECRET_TMP" \
  --dry-run=client -o yaml | kubectl apply -f -
rm -f "$SECRET_TMP"

echo "==> ConfigMap db-schema (з schema.sql)"
kubectl -n "$NS" create configmap db-schema \
  --from-file=schema.sql \
  --dry-run=client -o yaml | kubectl apply -f -

echo "==> PostgreSQL"
kubectl apply -f k8s/10-postgres.yaml
kubectl -n "$NS" rollout status deployment/db --timeout=180s

echo "==> API"
kubectl apply -f k8s/20-app.yaml
kubectl -n "$NS" rollout status deployment/app --timeout=180s

echo "==> Nginx"
kubectl apply -f k8s/30-proxy.yaml
kubectl -n "$NS" rollout status deployment/proxy --timeout=120s

echo
kubectl -n "$NS" get pods -o wide
kubectl -n "$NS" get svc
echo
echo "==> Перевірка через Nginx (localhost:8080)"
curl -fsS http://127.0.0.1:8080/health; echo
curl -fsS http://127.0.0.1:8080/ready; echo
