import http from 'k6/http';
import { check } from 'k6';

// ЛР3 k6/scaling.js — порівняння 2 vs 3 реплік (round robin). Інший експеримент, не LB-розподіл.
// GET /api/v1/vacancies/{id} із спільної БД. Спочатку створити тестовий запис, НЕ змінювати його під час виміру.
//
// Запуск з каталогу ais_lab01 на хості (k6 native в WSL2):
//   k6 run --summary-export results/<series>.json k6/scaling.js
//   k6 run -e VUS=8 -e DURATION=20s -e VACANCY_ID=1 --summary-export results/<series>.json k6/scaling.js
// Однаковий профіль для 2 і 3 реплік; незмінний набір даних; однакові ліміти/БД; ≥3 повтори; зберігати всі+помилки.
// Метрики для порівняння: successful rps, середня, p95, частка помилок; successful окремо від all.
//
// Окремі рівні паралельності (приклад 1/8/32 VU), тривалість, прогрівання (warmup окремо).

const base = __ENV.BASE_URL || 'http://127.0.0.1:8080';
const id = __ENV.VACANCY_ID || '1';
const target = `${base}/api/v1/vacancies/${id}`;

export const options = {
  scenarios: {
    scaling: {
      executor: 'constant-vus',
      vus: Number(__ENV.VUS || 8),
      duration: __ENV.DURATION || '20s',
      gracefulStop: '2s',
    },
  },
};

export default function () {
  const res = http.get(target, { timeout: '5s' });

  let body = null;
  try {
    body = res.json();
  } catch (e) {
    body = null;
  }

  const ok =
    res.status === 200 &&
    body !== null &&
    body.id === Number(id) &&
    typeof body.title === 'string';

  check(ok, { 'vacancy read ok': (v) => v });
}
