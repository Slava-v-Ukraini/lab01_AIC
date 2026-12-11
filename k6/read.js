import http from 'k6/http';
import { check } from 'k6';

// ЛР6: та сама GET-операція, що в ЛР5 (scaling.js), щоб порівняти статистику
// з Docker Compose. Читання не пише в БД, тому тут домінує вартість
// нового з'єднання psycopg2 на кожен запит.
//
//   k6 run -e VUS=8  -e DURATION=20s k6/read.js
//   k6 run -e VUS=32 -e DURATION=20s --summary-export results/lr6/get-32.json k6/read.js

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8080';
const VUS = Number(__ENV.VUS || 8);
const DURATION = __ENV.DURATION || '20s';
const VACANCY_ID = Number(__ENV.VACANCY_ID || 1);

export const options = {
  scenarios: {
    reads: { executor: 'constant-vus', vus: VUS, duration: DURATION, gracefulStop: '2s' },
  },
  thresholds: {
    http_req_failed: ['rate==0'],
    checks: ['rate==1'],
  },
};

export default function () {
  const res = http.get(`${BASE}/api/v1/vacancies/${VACANCY_ID}`, { timeout: '5s' });

  let body = null;
  try {
    body = res.json();
  } catch (e) {
    body = null;
  }

  check(
    res.status === 200 && body !== null && body.id === VACANCY_ID,
    { 'GET vacancy: 200 + id': (v) => v },
  );
}
