# Методи балансування Nginx (ЛР №3)

Nginx об'єднує репліки в `upstream`. За замовчуванням **round robin** з однаковими вагами (1). Параметр `weight` задає відносну частку (для 5:1:1 очікувано 5/7, 1/7, 1/7). Окремий `server` для кожної репліки.

Перевірені в цій роботі **3 методи**: `round_robin`, `ip_hash`, `weighted`. Нижче — **ще 3 інші** методи (крім round robin із вагами та `ip_hash`). Доступність звірено з документацією Nginx для **open-source Nginx 1.29.7** (образ `nginx:1.29.7-alpine`), який використовує ця робота, проти актуальної документації та **Nginx Plus**. Методи, доступні лише в Nginx Plus, позначено. Реалізувати додаткові методи в обов'язковій частині не потрібно.

**Дата перегляду:** 2026-11-27. **Джерела:** документація Nginx `ngx_http_upstream_module` — https://nginx.org/en/docs/http/ngx_http_upstream_module.html , Nginx Plus `upstream` — https://nginx.org/en/docs/http/load_balancing.html .

## Вже використані в роботі

- `round_robin` — циклічний розподіл; `weight` 1; open-source. Базова політика.
- `weighted` (`weight=5`/`1`/`1`, 5:1:1) — відносні частки 5/7,1/7,1/7; open-source.
- `ip_hash` — репліка за IP клієнта (`$remote_addr`; IPv4 перші 3 октети, /24 спільний ключ); open-source; **не** `X-Forwarded-For`; k6 з одного хоста = один IP. `X-Lab-Client-IP` показує джерело. Стабільність за одного ключа, не діверсифікація.

## Інші методи (ще ≥3)

### 1. `least_conn`

- **Директива:** `least_conn;` у блоці `upstream`.
- **Правило вибору:** сервер із **найменшою кількістю активних з'єднань**; round robin серед рівних; `weight` враховується. Доступний у **open-source Nginx 1.29.7** (не лише Nginx Plus).
- **Умови застосування:** коли час обробки/кількість з'єднань різняться між репліками, довгі запити. Не для строгої рівної частки. Не плутати з `least_time`.
- **Перевірка поведінки:** `ansible-playbook ... -e lb_method=...` → `nginx -t` → reload; створити різні затримки на репліках; `docker logs proxy` (`$upstream_addr`); метрики k6 `instance`, латентність; частки не обов'язково 1/3. 

### 2. `random`

- **Директива:** `random;` або `random two;` / `random two least_conn;`.
- **Правило вибору:** **випадкова** репліка; `weight` враховується. `random two [least_conn]` — обирає 2 випадкові, потім кращий за `least_conn`. Доступний у **open-source Nginx 1.29.7**.
- **Умови застосування:** коли немає потреби в стабільному ключі; велика кількість реплік; `random two least_conn` як компроміс. Розподіл наближається до рівного, але не гарантує ±5% на 600.
- **Перевірка поведінки:** `nginx -t` → reload; k6 `lb_requests` `instance`, `request_id`; частки + помилки; `docker logs proxy`; порівняння з round robin при незмінному наборі.

### 3. `hash`

- **Директива:** `hash key [consistent];`, напр. `hash $request_uri consistent;`, `hash $remote_addr consistent;`, `hash $arg_user consistent;`.
- **Правило вибору:** репліка за **хешем ключа**. `consistent` (**consistent hashing**) мінімізує переміщення при зміні складу; `weight` враховується. Доступний у **open-source Nginx 1.29.7**.
- **Умови застосування:** стійкий розподіл за ключем (URL/користувач/параметр), кеш, sticky без `X-Forwarded-For`-обману. `hash $remote_addr` подібний `ip_hash`, але `ip_hash` для IPv4 бере 3 октети. `X-Forwarded-For` не вважати новим джерелом.
- **Перевірка поведінки:** `nginx -t` → reload; k6 одна і та ж ключова змінна → той самий `instance`, `request_id`; додати/прибрати репліку з `consistent` → перевірити переміщення; `docker network inspect` + `backends.json`.

## Інші методи, доступні НЕ у відкритому Nginx 1.29.7 (не стверджувати, що працюють)

- **`least_time`** (`least_time header|last_byte|last_byte inflight`) — вибір за часом відповіді; **Nginx Plus**. (Open-source не працює; не вмикати.)
- **`sticky`** (`sticky cookie|route|learn`) — прив'язка сесії; **Nginx Plus**.
- `queue`, `slow_start`, `zone` синхронізація, `ntlm`, `least_time` тощо — **Nginx Plus**. `random`, `least_conn`, `hash`, `ip_hash`, `weight` — open-source.
- Сторонні модулі (`nginx-upstream-fair`, `sticky-module`) не частина офіційного `nginx:1.29.7-alpine`; не стверджувати.

## Чому короткі послідовні запити можуть бути недостатнім експериментом

Наш k6 `k6/lb.js` (1 VU, 600, `sleep(0.02)`, `/health`, без `/ready`-навантаження, без прогрівання, один клієнт-IP) добре перевіряє **рівномірний розподіл** для round robin/weighted і **прив'язку для `ip_hash`**, але **не** доводить різницю `least_conn`/`random`/`hash`, не показує поведінку під нерівними затримками/з'єднаннями, не перевіряє `consistent` при зміні складу, не враховує `X-Forwarded-For`, і для `ip_hash` з одного k6-IP дає «один instance». 

**Пропозиція зміни навантаження для одного методу** (напр. `least_conn`): прогрівання окремо; кілька рівнів паралельності (1/8/32 VU); `GET /api/v1/vacancies/{id}` із БД (як `k6/scaling.js`); нерівні затримки/з'єднання на репліках або `random`-сценарій; незмінний `backends.json`; `instance`, `request_id`, `X-Lab-Client-IP`, HTTP-коди; `$upstream_addr` у `docker logs proxy`; ≥3 повтори; сравнити successful rps, p95, error rate. Коротка послідовна серія `sleep(0.02)` не замінює цей експеримент.
