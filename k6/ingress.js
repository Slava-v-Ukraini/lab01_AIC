import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

// ЛР7: навантаження для порівняння NodePort і LoadBalancer.
//
// Одна ітерація надсилає BATCH транзакцій POST /api/v1/vacancies.
// Виконавець constant-arrival-rate задає частоту ітерацій
// RATE = TPS / BATCH, тому сумарна інтенсивність ≈ TPS транзакцій/с.
// Наприклад, за замовчуванням TPS=30, BATCH=5 -> 6 ітерацій/с = 30 POST/с.
//
// Приклади:
//   k6 run -e BASE_URL=http://127.0.0.1:30080 -e TPS=30 -e BATCH=5 \
//     -e DURATION=60s --summary-export results/lr7/nodeport-1.json k6/ingress.js
//   k6 run -e BASE_URL=http://127.0.0.1:18081 ... (LoadBalancer)
//
// Метрики для звіту:
//   http_reqs.rate * (1 - http_req_failed.value) — успішні TPS;
//   http_req_duration['p(95)']                   — p95, мс;
//   http_req_failed.value                        — частка помилок;
//   dropped_iterations.count                     — загублені ітерації (має бути 0).

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:30080';
const TPS = Number(__ENV.TPS || 30);
const BATCH = Math.max(1, Number(__ENV.BATCH || 5));
const DURATION = __ENV.DURATION || '60s';
// ЛР8: граничний p95 фіксуємо до тесту (за замовчуванням 200 мс).
const P95_MS = Number(__ENV.P95_MS || 200);
const RATE = Math.max(1, Math.round(TPS / BATCH));

const transactions = new Counter('lab7_transactions');
const successful = new Counter('lab7_successful');

export const options = {
  scenarios: {
    ingress: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: 20,
      maxVUs: 100,
      gracefulStop: '5s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
    dropped_iterations: ['count==0'],
    http_req_duration: [`p(95)<${P95_MS}`],
  },
};

// k6 віддає заголовки у різному регістрі — шукаємо без урахування регістру.
function header(res, name) {
  if (res.headers[name] !== undefined) return res.headers[name];
  const lower = name.toLowerCase();
  for (const key in res.headers) {
    if (key.toLowerCase() === lower) return res.headers[key];
  }
  return '';
}

export default function () {
  for (let i = 0; i < BATCH; i++) {
    const title = `lab7-${__VU}-${__ITER}-${i}-${Date.now()}`;
    let res = null;
    let body = null;
    let httpStatus = 0;
    let instance = '';

    try {
      res = http.post(`${BASE}/api/v1/vacancies`, JSON.stringify({ title }), {
        headers: { 'Content-Type': 'application/json' },
        timeout: '5s',
      });
      httpStatus = res.status;
      instance = header(res, 'X-Instance-ID');
      try {
        body = res.json();
      } catch (e) {
        body = null;
      }
    } catch (e) {
      httpStatus = 0;
    }

    const valid =
      httpStatus === 201 &&
      body !== null &&
      typeof body.id === 'number' &&
      body.title === title &&
      /^app-[a-z0-9-]+$/.test(instance);

    check(valid, { 'POST /api/v1/vacancies: 201 + id + pod name': (v) => v });

    transactions.add(1);
    if (valid) successful.add(1);
  }
}
