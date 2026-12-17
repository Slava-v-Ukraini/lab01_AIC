# ЛР6–8 — HR-система в Kubernetes (minikube)

Проєкт лабораторних робіт №6–8 з дисципліни «Адміністрування інформаційних
систем»: систему з ЛР1-5 (FastAPI + PostgreSQL + Nginx) розгорнуто в кластері
Kubernetes (minikube), описано маніфестами, досліджено навантаженням k6,
налаштовано моніторинг і підібрано ресурси подів.

- **ЛР6** — розгортання системи в Kubernetes (NodePort-ingress).
- **ЛР7** — порівняння NodePort і LoadBalancer для вхідного HTTP-трафіку
  (див. розділ [ЛР7](#лр7--порівняння-nodeport-і-loadbalancer)).
- **ЛР8** — kube-prometheus-stack (Prometheus + Grafana) і підбір
  requests/limits для стабільних 30 TPS (див. розділ [ЛР8](#лр8--моніторинг-і-налаштування-ресурсів)).

Тут немає нічого, крім потрібного для цих робіт: застосунок, схема БД,
маніфести, k6-сценарії та скрипти. Docker Compose, Terraform і Ansible
з попередніх робіт сюди не входять.

## Структура

```
.
├── api/                 FastAPI-застосунок (app.py, Dockerfile, requirements.txt)
├── k8s/                 маніфести та скрипти розгортання
│   ├── 00-namespace.yaml
│   ├── 10-postgres.yaml     PVC + Deployment db + Service db
│   ├── 20-app.yaml          Deployment app (3 репліки) + Service app
│   ├── 30-proxy.yaml        ConfigMap + Deployment proxy + Service NodePort
│   ├── 31-proxy-lb.yaml     ЛР7: альтернативний Service proxy-lb (LoadBalancer)
│   ├── deploy.sh            build -> image load -> Secret/ConfigMap -> apply
│   ├── check.sh             health/ready/POST/розподіл/top
│   ├── count-rows.sh        кількість рядків у vacancies (доказ запису в БД)
│   ├── readiness-demo.sh    демонстрація readiness при вимкненій БД
│   ├── top-samples.sh       знімки kubectl top під навантаженням
│   └── diagram.dot          схема компонентів (graphviz)
├── k6/                  сценарії навантаження
│   ├── post.js              smoke / steady / breakpoint / vus
│   ├── ingress.js           ЛР7: 30 TPS POST (BATCH=5 за ітерацію)
│   ├── read.js              GET для порівняння з ЛР5
│   └── run-tests.sh         повна серія
├── lab7/                скрипти ЛР7
│   ├── run-lab7.sh          серія 3 повторів для nodeport/loadbalancer + kubectl top
│   └── summarize.py         зведення результатів у таблиці
├── monitoring/          ЛР8: моніторинг
│   └── values-lab8.yaml     values для kube-prometheus-stack (Prometheus + Grafana)
├── lab8/                скрипти ЛР8
│   ├── run-phase.sh         один сталий тест 30 TPS + метрики Prometheus за інтервал
│   ├── prom_metrics.py      вибірка CPU/RAM/тротлінгу подів із Prometheus
│   ├── summarize.py         зведена таблиця baseline/final
│   └── collect-evidence.sh  докази: вузол, поди, targets, Grafana, логи
├── schema.sql           схема БД (ConfigMap db-schema)
└── .env.example         шаблон змінних; справжній .env у git не комітиться
```

## Схема компонентів

```
k6 (хост WSL2) ──► http://127.0.0.1:8080
                      │  minikube --ports=8080:30080
                      ▼
        Service proxy (NodePort 30080)
                      │
        Deployment proxy — Nginx 1.29.7 :80
                      │  proxy_pass app:8000
        Service app (ClusterIP :8000)
             ├── Pod app-…  (FastAPI)
             ├── Pod app-…  (FastAPI)
             └── Pod app-…  (FastAPI)
                      │  DATABASE_URL=…@db:5432
        Service db (ClusterIP :5432)
                      │
        Deployment db — PostgreSQL 15  ──►  PVC db-data (1 Gi)

Secret db-credentials (з .env)   ConfigMap db-schema (з schema.sql)
ConfigMap proxy-config (nginx.conf)
```

Повна схема у PNG: `dot -Tpng k8s/diagram.dot -o results/lr6/component-diagram.png`.

## Кластер

```bash
minikube start --driver=docker \
  --memory=4096 \
  --ports=8080:30080 \
  --addons=metrics-server

kubectl config current-context     # minikube
kubectl get nodes -o wide
kubectl get node minikube -o jsonpath='{.status.capacity}{"\n"}{.status.allocatable}{"\n"}'
```

Фактичні параметри цього запуску (перевірено `docker inspect minikube` і
`kubectl describe node`): одна нода, Kubernetes v1.37.0, containerd 2.3.4,
**12 vCPU** і **4 GiB RAM** (пам'ять обмежена контейнером minikube,
`Memory=4294967296`; kubelet при цьому показує 7.4 GiB, бо читає пам'ять
хоста, а не cgroup контейнера). Прапорець `--cpus` у цій збірці minikube не
застосувався (`NanoCpus=0`), тому вузол бачить усі 12 CPU; `--disk-size` теж
ігнорується для docker-драйвера — kubelet показує диск хоста. У звіті
наведено те, що реально бачить кластер, а не бажане.

`--ports=8080:30080` діє лише під час створення кластера: порт 8080 хоста
прокидається в контейнер minikube на NodePort 30080, тому k6 працює з тією ж
адресою, що й у ЛР3-5. Якщо кластер уже створено без `--ports`, адресу дає
`minikube service -n ais-lab6 proxy --url`.

`metrics-server` потрібен для `kubectl top` (і для HPA в наступних роботах).

## Розгортання

```bash
cp .env.example .env      # заповнити POSTGRES_USER / POSTGRES_PASSWORD / POSTGRES_DB

docker build -t ais-lab6-api:lab api/
minikube image load ais-lab6-api:lab
minikube image ls | grep ais-lab6-api

./k8s/deploy.sh           # або ./k8s/deploy.sh --skip-build
```

Тег `lab`, а не `latest`: для `latest` Kubernetes ставить
`imagePullPolicy: Always` і йде по образ у реєстр, якого тут немає — под
падає з `ErrImagePull`. З власним тегом і `IfNotPresent` кластер бере образ,
який уже лежить у його containerd (minikube має окремий Docker daemon,
тому потрібен саме `minikube image load`, а не `docker build` на хості).

Secret `db-credentials` і ConfigMap `db-schema` генерує `deploy.sh`:

```bash
kubectl -n ais-lab6 create secret generic db-credentials --from-env-file=.env \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n ais-lab6 create configmap db-schema --from-file=schema.sql \
  --dry-run=client -o yaml | kubectl apply -f -
```

Тому пароль не лежить у git, а `schema.sql` не дублюється в маніфесті.
Secret у Kubernetes — це base64 у etcd, а не шифрування: він захищає від
випадкового витоку в git і логи.

## Перевірка

```bash
./k8s/check.sh
kubectl -n ais-lab6 get all
kubectl -n ais-lab6 describe pod -l app=app | grep -A3 -E 'Readiness|Liveness|Limits|Requests'
curl -s http://127.0.0.1:8080/health
curl -s http://127.0.0.1:8080/ready
curl -si -X POST http://127.0.0.1:8080/api/v1/vacancies \
  -H 'Content-Type: application/json' -d '{"title":"k8s-smoke"}'
```

Очікувано: `/health` → `{"status":"ok","instance":"app-…","release":"v1"}`,
`/ready` → `{"status":"ok","db":"up"}`, POST → `201 Created` із заголовком
`X-Instance-ID: app-…` (ім'я поду, який обслужив запит).

Демонстрація readiness (окремо, не під час k6):

```bash
./k8s/readiness-demo.sh
```

Поки БД немає, поди API стають `0/1` (не Ready), Service `app` має порожні
Endpoints, Nginx віддає 503; kubelet поди не вбиває, бо liveness `/health`
не звертається до БД. Після повернення бази все відновлюється саме.

## Проби

| Проба | Що перевіряє | Навіщо саме так |
|---|---|---|
| `app` readiness `/ready` | `SELECT 1` до PostgreSQL | поки БД недоступна, под не отримує трафік, але не перезапускається |
| `app` liveness `/health` | процес живий, без БД | відмова БД не повинна вбивати здорові поди API |
| `db` readiness/liveness `pg_isready` | PostgreSQL приймає з'єднання | інакше API стартує раніше за БД |
| `proxy` readiness `/health` | Nginx віддає відповідь | трафік іде лише в готовий проксі |

## requests / limits

Методика: мінімальні requests (гарантія планувальника) і пробні limits, далі
навантаження k6, `kubectl top pods` і cgroup-статистика
(`/sys/fs/cgroup/cpu.max`, `cpu.stat`: `nr_throttled`, `throttled_usec`).
Ліміти підвищували, поки система не перестала тротлитися на цільових
150 запитах/с.

Ключовий вимір: API відкриває **нове psycopg2-з'єднання на кожен запит**
(пулу немає). Один конект коштує PostgreSQL ~14 ms CPU (fork + SCRAM), тому
вузьке місце — CPU БД, а не Nginx і не мережа (`/health` без БД тримає
~420 запитів/с).

| Компонент | requests | limits | Обґрунтування |
|---|---|---|---|
| app | 100m / 96Mi | 900m / 256Mi | простій 5-15m, ~36Mi; 3×900m = 2.7 CPU покриває клієнтську частину 150 конектів/с |
| db | 100m / 96Mi | 3000m / 384Mi | 150 запитів/с ≈ 1.9 CPU; 3 CPU без тротлінгу (`nr_throttled` не росте) |
| proxy | 20m / 24Mi | 200m / 64Mi | Nginx не вузьке місце (6-15m під навантаженням) |

Сума requests — 420m CPU і ~0.4 GiB RAM; сума limits — 5.9 CPU (≤ 12 vCPU
вузла) і 0.9 GiB (≤ 4 GiB пам'яті контейнера minikube). Клас QoS — Burstable:
гарантія за requests, стеля за limits.

| limits app/db | 8 VU POST | 150 запитів/с | Висновок |
|---|---|---|---|
| 500m / 500m | 30.5 rps, p95 379 ms | ~126 rps, 201 ітерація загублена | cgroup тротлить БД |
| 1000m / 2000m | 131.9 rps, p95 90 ms | 126.7 rps, 201 загублена | клієнт розвантажено, БД ще тротлить |
| 900m / 3000m | 185.2 rps, p95 91 ms | 149.9 rps, 0 загублених, p95 27 ms | ціль 150 запитів/с досягнута |

## Навантажувальні тести

```bash
./k6/run-tests.sh            # smoke, steady, рівні 50..250, breakpoint, 8/32 VU

# окремі запуски
k6 run -e SCENARIO=smoke k6/post.js
k6 run -e SCENARIO=steady -e RATE=25 -e DURATION=60s k6/post.js
k6 run -e SCENARIO=breakpoint -e RATE_START=10 -e RATE_END=200 -e RAMP=5m k6/post.js
k6 run -e SCENARIO=vus -e VUS=8 -e DURATION=20s k6/post.js
k6 run -e VUS=8 -e DURATION=20s k6/read.js
```

Пороги: `steady` вимагає `http_req_failed < 1 %`, `checks > 99 %`,
`dropped_iterations == 0` і `p95 < 500 ms`. `breakpoint` свідомо без порогу
на `dropped_iterations` — саме там і видно межу.

Результати (minikube: 12 vCPU, 4 GiB RAM, 3 репліки app, ліміти 900m/3000m):

| Сценарій | Запитів | RPS | avg / p95, ms | Помилки | Dropped |
|---|---|---|---|---|---|
| `/health` 32 VU (без БД) | 6363 | 420.7 | 75.8 / 102.9 | 0 | 0 |
| steady 25 TPS, 60 s | 1500 | 25.0 | 21 / 26 | 0 | 0 |
| POST 8 VU | 3609 | 180.0 | 44 / 95 | 0 | 0 |
| POST 32 VU | 3706 | 183.0 | 173 / 424 | 0 | 0 |
| GET 8 VU | 3877 | 193.6 | 41 / 92 | 0 | 0 |
| GET 32 VU | 3805 | 189.2 | 168 / 314 | 0 | 0 |
| breakpoint 10 → 200 TPS, 5 хв | 31 435 | 104.6 (сер.) | 70 / 310 | 0 | 64 |

| Ціль, запитів/с | Досягнуто | Загублено ітерацій | avg / p95, ms | Помилки |
|---|---|---|---|---|
| 50 | 50.0 | 0 | 20 / 25 | 0 |
| 100 | 99.9 | 0 | 21 / 26 | 0 |
| 150 | 149.9 | 0 | 24 / 37 | 0 |
| 200 | 178.8 | 259 | 637 / 1298 | 0.91 % |
| 250 | 185.2 | 1115 | 913 / 1708 | 0.08 % |

`kubectl top` під навантаженням (максимум): app 645m / 47Mi на под, db 2363m /
164Mi, proxy 115m / 8Mi — тобто ліміти 900m/3000m/200m підібрані з запасом, а
не «на око». Доказ запису в БД: `k8s/count-rows.sh` до серії — 58 131 рядок,
після — 111 973 (+53 842 транзакції).

Межа апаратної конфігурації — **~185-190 запитів/с**: подальше зростання
інтенсивності не підвищує RPS, а лише накопичує чергу (`dropped_iterations`).
Порівняно з ЛР5 (Compose, GET 8 VU = 289 rps / 27 ms) k8s-варіант повільніший:
додалися kube-proxy/veth і cgroup-ліміти CPU, яких у Compose не було.

Спостереження: Service `app` балансує ймовірнісно (kube-proxy iptables), а не
строгим round robin (12 запитів → 4/1/7 по подах, на 600+ частки
вирівнюються). `X-Lab-Client-IP` у Kubernetes — адреса kube-proxy
(10.244.0.1), а не клієнта.

## ЛР7 — порівняння NodePort і LoadBalancer

Мета: для тієї самої системи (ті самі Nginx та 3 репліки `app`) виміряти
успішні TPS, p95, частку помилок і середнє CPU Nginx/app для двох типів
вхідного трафіку — NodePort і LoadBalancer, по 3 повтори кожен.

Кластер для ЛР7 створено з прямим NodePort на хості (`30080:30080`), бо порт
8080 на хості зайнятий іншим сервісом:

```bash
minikube start --driver=docker --memory=4096 \
  --ports=30080:30080 --addons=metrics-server
./k8s/deploy.sh --skip-build          # або без --skip-build

# metrics-server за замовчуванням оновлює метрики раз на 60 с — занадто грубо
# для 60-секундного тесту; ставимо 15 с (10 с не можна: має бути більше за
# kubelet-request-timeout=10s)
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p '[{"op":"replace","path":"/spec/template/spec/containers/0/args/4","value":"--metric-resolution=15s"}]'

# NodePort (Service proxy, 30080)
curl http://127.0.0.1:30080/health
./lab7/run-lab7.sh nodeport

# LoadBalancer (Service proxy-lb, порт 18081; 8081 зайнятий Jenkins)
kubectl apply -f k8s/31-proxy-lb.yaml
minikube tunnel                       # в окремому терміналі, не закривати
kubectl -n ais-lab6 get svc proxy-lb  # EXTERNAL-IP=127.0.0.1
curl http://127.0.0.1:18081/health
./lab7/run-lab7.sh loadbalancer

# Зведена таблиця
python3 lab7/summarize.py --out results/lr7 --csv results/lr7/summary.csv
```

Параметри серії за замовчуванням: `TPS=30`, `BATCH=5` (5 POST на ітерацію,
6 ітерацій/с), `DURATION=60s`, `RUNS=3`, прогрів 10 с, `kubectl top pods`
кожні 5 с у сталій фазі (8 знімків через `TOP_DELAY=18`). Для кожного знімка
CPU подів `app-*` сумується, потім усереднюється; CPU Nginx — середнє поду
`proxy-*`.

Результати, сирі дані, докази та звіт: `results/lr7/report.md`,
`results/lr7/summary.md`, `results/lr7/summary.csv`,
`results/lr7/evidence.txt`, `results/lr7/*.json`, `results/lr7/top-*.txt`.

## ЛР8 — моніторинг і налаштування ресурсів

Мета: за даними системи моніторингу підібрати requests/limits і кількість
реплік, за яких система стабільно тримає **N = 30 TPS** (межа 25–50 TPS) на
тому самому ingress (NodePort, `http://127.0.0.1:30080`), сценарії
`k6/ingress.js` і наборі даних, що й у ЛР7.

Встановлено Helm-пакет `kube-prometheus-stack` (Prometheus + Operator +
Grafana + node-exporter + kube-state-metrics; Alertmanager вимкнено, щоб
зекономити RAM у minikube):

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install lab8 prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace -f monitoring/values-lab8.yaml

kubectl -n monitoring get pods
kubectl -n monitoring port-forward --address 127.0.0.1 svc/lab8-kube-prometheus-stack-prometheus 19090:9090 &
kubectl -n monitoring port-forward --address 127.0.0.1 svc/lab8-grafana 13000:80 &
# Prometheus: http://127.0.0.1:19090, Grafana: http://127.0.0.1:13000 (admin/admin)
```

У `values-lab8.yaml`: retention 6h, scrape/evaluation 15s, обмежені
resources моніторингу; Grafana отримала limit 512Mi (зі 192Mi падала з
`OOMKilled`). Prometheus бачить 12/15 цілей `UP`; три `DOWN` — це
`kube-etcd`, `kube-scheduler`, `kube-controller-manager`, які в minikube не
відкриті для scrape. Дані про вузол (`node-exporter`), поди
(`kube-state-metrics`, cAdvisor/kubelet), CPU/RAM і тротлінг надходять.

Методика вимірювання:

```bash
./lab8/run-phase.sh baseline      # початкові requests/limits з ЛР6/7
./lab8/run-phase.sh final-1       # фінальні requests/limits, повтор 1
./lab8/run-phase.sh final-2       # повтор 2
python3 lab8/summarize.py --out results/lr8
./lab8/collect-evidence.sh > results/lr8/evidence.txt
```

- Критерії до тесту: `p95 < 200 ms`, помилки `< 1 %` (успішних `> 99 %`),
  `dropped_iterations = 0`.
- Прогрів — **70 с**, потім вимірюваний тест 60 с. Це потрібно, бо
  `rate(...[1m])` у PromQL на початку тесту дивиться на попередню хвилину:
  із коротким прогрівом у метрики потрапляли старт подів і простій.
- `lab8/prom_metrics.py` фільтрує метрики лише за актуальними подами
  поточного прогону, сумує CPU трьох `app-*` на кожному кроці 5 с, окремо
  рахує `db-*` і `proxy-*`, RAM — `container_memory_working_set_bytes`,
  тротлінг — `container_cpu_cfs_throttled_periods_total` /
  `container_cpu_cfs_periods_total`.

Підібрані requests/limits:

| Компонент | Початково (ЛР6/7) | Обрано (ЛР8) | Обґрунтування |
|---|---|---|---|
| app (3 репліки) | 100m/96Mi → 900m/256Mi | **70m/48Mi → 400m/96Mi** | ~62m CPU і ~38MiB на репліку; 300m дав сплеск тротлінгу 0.18 %, 400m — запас (залишковий тротлінг 0.07–0.09 %) |
| db (1 репліка) | 100m/96Mi → 3000m/384Mi | **250m/64Mi → 1500m/192Mi** | ~220–230m CPU, 22–27MiB; 400m тротлив ~3 %, 1000m дав 0 % у більшості прогонів, 1500m — запас на пікові підключення |
| proxy (1 репліка) | 20m/24Mi → 200m/64Mi | **20m/8Mi → 100m/32Mi** | ~15m CPU, ~4.5MiB; 50m тротлив, 100m — без тротлінгу |

Суми: CPU limits **5.9 → 2.8 CPU** (~53 % менше), memory limits
**1216 → 512Mi** (~58 % менше); CPU requests 420m → 480m (для `db` request
піднято з 100m до 250m, бо реальне споживання ~230m), memory requests
408 → 216Mi (~47 % менше).

Результати (30 TPS, 60 с; фінальна конфігурація — 2 повтори):

| Конфігурація | TPS | p95, мс | Помилки | Dropped | CPU app/db/proxy, m | RAM app/db/proxy, MiB | Тротлінг app/db/proxy, % |
|---|---|---|---|---|---|---|---|
| baseline (1 прогін) | 30,0 | 16,3 | 0 | 0 | 190 / 229 / 15 | 113 / 22 / 4,4 | 0 / 0 / 0 |
| final-1 | 30,0 | 15,5 | 0 | 0 | 185 / 219 / 15 | 116 / 25 / 4,6 | 0,09 / 0 / 0 |
| final-2 | 30,0 | 15,3 | 0 | 0 | 183 / 226 / 15 | 116 / 27 / 4,4 | 0,07 / 0 / 0 |

Обидва фінальні прогони проходять k6-пороги (`p(95)<200`, `rate<0.01`,
`count==0`), практично не відрізняються від baseline за TPS, p95, CPU та
пам’яттю, але споживають суттєво менші limits. Для стабільних 30 TPS
потрібно **3 готові репліки app + 1 proxy + 1 db (5 подів)**. Окремий прогін
із 2 репліками app теж пройшов критерії (p95 15,5 мс, 0 помилок), але дав
0,74 % тротлінгу app, тому лишено 3 репліки.

Результати й докази: `results/lr8/summary.md`, `results/lr8/evidence.txt`,
`results/lr8/{baseline,final-1,final-2}-*` (k6/Prometheus/логи/ресурси);
проміжні прогони підбору — `results/lr8/tuning/` (каталог `results/` у
`.gitignore`).

## Очищення

```bash
kubectl delete -f k8s/ --ignore-not-found     # видалити об'єкти namespace
minikube stop                                 # зберегти кластер
minikube delete                               # видалити кластер повністю
```
