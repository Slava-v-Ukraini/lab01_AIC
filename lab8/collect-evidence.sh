#!/usr/bin/env bash
# ЛР8: збирає текстові докази для звіту (кластер, моніторинг, Prometheus, Grafana, логи).
#
#   ./lab8/collect-evidence.sh > results/lr8/evidence.txt
set -u

cd "$(dirname "$0")/.."

PROM_URL=${PROM_URL:-http://127.0.0.1:19090}
GRAFANA_URL=${GRAFANA_URL:-http://127.0.0.1:13000}
GRAFANA_USER=${GRAFANA_USER:-admin}
GRAFANA_PASS=${GRAFANA_PASS:-admin}
NS=ais-lab6
MON=monitoring

echo "=== Дата (UTC)"
date -u '+%Y-%m-%d %H:%M:%S UTC'

echo
echo "=== Інструменти"
minikube version 2>&1 | head -2
kubectl version 2>&1 | head -4
k6 version 2>&1 | head -2
"$HOME/.local/bin/helm" version --short 2>&1 || helm version --short 2>&1 || true

echo
echo "=== Helm releases"
"$HOME/.local/bin/helm" list -n "$MON" 2>&1 || helm list -n "$MON" 2>&1 || true

echo
echo "=== Вузол"
kubectl get nodes -o wide
kubectl top nodes 2>&1

echo
echo "=== Namespace $NS: deployment/pods/svc/endpoints"
kubectl -n "$NS" get deploy -o wide
kubectl -n "$NS" get pods -o wide
kubectl -n "$NS" get svc -o wide
kubectl -n "$NS" get endpoints -o wide

echo
echo "=== Фінальні requests/limits"
kubectl -n "$NS" get deploy -o custom-columns='NAME:.metadata.name,REPLICAS:.spec.replicas,REQ_CPU:.spec.template.spec.containers[0].resources.requests.cpu,LIM_CPU:.spec.template.spec.containers[0].resources.limits.cpu,REQ_MEM:.spec.template.spec.containers[0].resources.requests.memory,LIM_MEM:.spec.template.spec.containers[0].resources.limits.memory'

echo
echo "=== kubectl top pods ($NS)"
kubectl -n "$NS" top pods 2>&1

echo
echo "=== Моніторинг: поди та сервіси"
kubectl -n "$MON" get pods -o wide
kubectl -n "$MON" get svc -o wide
kubectl -n "$MON" top pods 2>&1

echo
echo "=== Prometheus: targets"
curl -fsS "$PROM_URL/api/v1/targets" | python3 -c '
import sys, json
d = json.load(sys.stdin)["data"]["activeTargets"]
up = [t for t in d if t["health"] == "up"]
down = [t for t in d if t["health"] != "up"]
print(f"active={len(d)} up={len(up)} down={len(down)}")
for t in sorted(up, key=lambda x: x["labels"].get("job", "")):
    print("  UP  ", t["labels"].get("job", "?"), t["labels"].get("instance", "?"))
for t in down:
    print("  DOWN", t["labels"].get("job", "?"), t["labels"].get("instance", "?"), "-", t.get("lastError", "")[:100])
'

prom_query() {
  local title=$1
  local query=$2
  echo "-- $title"
  echo "   query: $query"
  curl -fsS --get "$PROM_URL/api/v1/query" --data-urlencode "query=$query" | python3 -c '
import sys, json
d = json.load(sys.stdin)
if d.get("status") != "success":
    print("   ERROR:", d)
    raise SystemExit(1)
res = d["data"]["result"]
if not res:
    print("   <порожньо>")
for x in res[:10]:
    m = x.get("metric", {})
    labels = ", ".join(f"{k}={v}" for k, v in sorted(m.items()) if k in ("pod", "node", "instance", "container", "job", "condition"))
    val = x["value"][1]
    print(f"   {val}  {labels}")
'
}

echo
echo "=== Prometheus: метрики вузла, подів і kube-state-metrics"
prom_query "CPU вузла, %" '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100)'
prom_query "RAM вузла, GiB available" 'node_memory_MemAvailable_bytes / 1024 / 1024 / 1024'
prom_query "RAM вузла, GiB total" 'node_memory_MemTotal_bytes / 1024 / 1024 / 1024'
prom_query "kube_pod_info (namespace ais-lab6)" 'kube_pod_info{namespace="ais-lab6"}'
prom_query "kube_pod_status_ready=true (namespace ais-lab6)" 'kube_pod_status_ready{namespace="ais-lab6",condition="true"}'
prom_query "CPU подів ais-lab6, mCPU (rate 1m)" 'sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="ais-lab6",container!=""}[1m])) * 1000'
prom_query "RAM подів ais-lab6, MiB (working set)" 'sum by (pod) (container_memory_working_set_bytes{namespace="ais-lab6",container!=""}) / 1024 / 1024'

echo
echo "=== Grafana"
curl -fsS "$GRAFANA_URL/api/health"; echo
curl -fsS -u "$GRAFANA_USER:$GRAFANA_PASS" "$GRAFANA_URL/api/datasources" | python3 -c '
import sys, json
for ds in json.load(sys.stdin):
    print("  datasource:", ds.get("name"), ds.get("type"), ds.get("url"))
'
curl -fsS -u "$GRAFANA_USER:$GRAFANA_PASS" "$GRAFANA_URL/api/search?type=dash-db&limit=100" | python3 -c '
import sys, json
items = json.load(sys.stdin)
print(f"  dashboards: {len(items)}")
for d in items[:12]:
    print("   -", d.get("title"))
'

echo
echo "=== Логи застосунку (помилки/попередження за останні 10 хв)"
for d in app db proxy; do
  echo "-- deploy/$d"
  kubectl -n "$NS" logs "deploy/$d" --since=10m 2>&1 \
    | grep -iE 'error|exception|traceback|critical|timeout|fail' | tail -10 || echo "   (нічого)"
done

echo
echo "=== Кількість рядків у vacancies"
./k8s/count-rows.sh 2>&1
