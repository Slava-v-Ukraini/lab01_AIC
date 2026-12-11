#!/usr/bin/env bash
# ЛР6: кількість рядків у таблиці vacancies.
# Доказ, що POST-транзакції k6 справді записались у PostgreSQL, а не тільки
# повернули 201. Викликати до і після навантажувального тесту.
#
#   ./k8s/count-rows.sh          # -> просто число
set -euo pipefail

NS=ais-lab6
DBPOD=$(kubectl -n "$NS" get pod -l app=db \
  -o jsonpath='{range .items[?(@.status.containerStatuses[0].ready==true)]}{.metadata.name}{"\n"}{end}' \
  | head -1)

if [[ -z "$DBPOD" ]]; then
  echo "ПОМИЛКА: немає готового поду db у namespace $NS" >&2
  exit 1
fi

kubectl -n "$NS" exec "$DBPOD" -- \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT count(*) FROM vacancies"'
