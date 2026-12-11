import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

// ЛР6: операція, що змінює стан системи — POST /api/v1/vacancies.
// Перевіряємо 201 + id + title і що X-Instance-ID має формат імені поду
// (app-<hash>-<suffix>), тобто відповідь справді прийшла з пода кластера.
//
// Один скрипт, чотири сценарії (SCENARIO):
//   smoke       — одна транзакція, перевірка що ланцюг живий;
//   steady      — стала інтенсивність RATE запитів/с (constant-arrival-rate),
//                 робоча точка; threshold dropped_iterations == 0;
//   breakpoint  — плавний ріст RATE_START -> RATE_END за RAMP (ramping-arrival-rate),
//                 пошук межі апаратної конфігурації;
//   vus         — сталі VUS (constant-vus) для порівняння з ЛР3-5.
//
// Приклади:
//   k6 run -e SCENARIO=smoke k6/post.js
//   k6 run -e SCENARIO=steady -e RATE=25 -e DURATION=60s k6/post.js
//   k6 run -e SCENARIO=breakpoint -e RATE_START=10 -e RATE_END=200 -e RAMP=5m k6/post.js
//   k6 run -e SCENARIO=vus -e VUS=8 -e DURATION=20s k6/post.js
//   ... --summary-export results/lr6/steady.json
//
// Чому arrival-rate, а не просто N VU: з фіксованими VU повільний сервер сам
// знижує навантаження (closed model). Arrival-rate тримає темп, як реальні
// клієнти, і перевантаження видно чесно — через dropped_iterations.

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8080';
const SCENARIO = __ENV.SCENARIO || 'smoke';
const VUS = Number(__ENV.VUS || 8);
const DURATION = __ENV.DURATION || '20s';
const RATE = Number(__ENV.RATE || 25);
const RATE_START = Number(__ENV.RATE_START || 10);
const RATE_END = Number(__ENV.RATE_END || 200);
const RAMP = __ENV.RAMP || '5m';

const writes = new Counter('k8s_writes');

const scenarios = {
  smoke: {
    executor: 'shared-iterations',
    vus: 1,
    iterations: 1,
    maxDuration: '1m',
  },
  steady: {
    executor: 'constant-arrival-rate',
    rate: RATE,
    timeUnit: '1s',
    duration: DURATION,
    preAllocatedVUs: 50,
    maxVUs: 200,
    gracefulStop: '5s',
  },
  breakpoint: {
    executor: 'ramping-arrival-rate',
    startRate: RATE_START,
    timeUnit: '1s',
    preAllocatedVUs: 100,
    maxVUs: 400,
    stages: [{ target: RATE_END, duration: RAMP }],
    gracefulStop: '10s',
  },
  vus: {
    executor: 'constant-vus',
    vus: VUS,
    duration: DURATION,
    gracefulStop: '2s',
  },
};

const thresholds = {
  smoke: { http_req_failed: ['rate==0'], checks: ['rate==1'] },
  steady: {
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
    // Головний критерій робочої точки: k6 встигав відправляти всі ітерації.
    dropped_iterations: ['count==0'],
    http_req_duration: ['p(95)<500'],
  },
  breakpoint: { http_req_failed: ['rate<0.01'] },
  vus: { http_req_failed: ['rate==0'], checks: ['rate==1'] },
};

export const options = {
  scenarios: { load: scenarios[SCENARIO] },
  thresholds: thresholds[SCENARIO],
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
  // Унікальний title, щоб кожен POST створював новий рядок.
  const title = `k8s-${SCENARIO}-${__VU}-${__ITER}-${Date.now()}`;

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
      body = null; // невалідний JSON — це помилка, вона потрапить у метрику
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

  writes.add(1, {
    instance: instance || 'unknown',
    http_status: String(httpStatus),
    valid: String(valid),
  });
}
