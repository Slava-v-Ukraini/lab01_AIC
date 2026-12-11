#!/usr/bin/env bash
# ЛР6: періодично знімає kubectl top pods під час навантаження.
#
#   ./k8s/top-samples.sh <файл> [кількість знімків] [інтервал, с]
#   ./k8s/top-samples.sh results/lr6/top-steady.txt 20 3
set -euo pipefail

OUT=${1:-/dev/stdout}
COUNT=${2:-15}
INTERVAL=${3:-2}
NS=ais-lab6

: > "$OUT"
for _ in $(seq "$COUNT"); do
  {
    echo "--- $(date +%H:%M:%S)"
    kubectl -n "$NS" top pods
  } >> "$OUT" 2>&1
  sleep "$INTERVAL"
done
