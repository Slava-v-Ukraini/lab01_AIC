import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter } from 'k6/metrics';

// ЛР3 k6/lb.js — перевірка балансування через Nginx (за зразком k6/lb.student.js).
// Запуск з каталогу ais_lab01 на хості (k6 встановлено нативно в WSL2):
//   k6 run --out json=results/baseline.json k6/lb.js            # round_robin baseline
//   k6 run -e ITERATIONS=12 --out json=results/smoke.json k6/lb.js
//   k6 run --out json=results/selected.json k6/lb.js            # після Ansible ip_hash / weighted
// Політика змінюється через Ansible, НЕ через k6. Не знижувати пороги. Помилки в знаменник.

const iterations = Number(__ENV.ITERATIONS || 600);
const target = __ENV.TARGET_URL || 'http://127.0.0.1:8080/health';
const observations = new Counter('lb_requests');

// список реплік із backends.json; шлях відносно k6/lb.js -> ../backends.json
const backendsList = JSON.parse(open('../backends.json')).backends;
const knownInstances = backendsList.map((b) => b.instance);

export const options = {
  scenarios: {
    distribution: {
      executor: 'shared-iterations',
      vus: 1,
      iterations,
      maxDuration: '2m',
    },
  },
  maxRedirects: 0,
  thresholds: {
    http_req_failed: ['rate==0'],
    checks: ['rate==1'],
    lb_requests: [`count==${iterations}`],
  },
};

function header(res, name) {
  // k6 може подати заголовок як X-Lab-Client-IP або X-Lab-Client-Ip — порівняти без урахування регістру
  if (res.headers[name] !== undefined) return res.headers[name];
  const lower = name.toLowerCase();
  for (const key in res.headers) {
    if (key.toLowerCase() === lower) return res.headers[key];
  }
  return '';
}

export default function () {
  let res = null;
  let body = null;
  let httpStatus = 0;
  let clientIp = '';

  try {
    res = http.get(target, { timeout: '5s' }); // рівно один запит, без retries/дод. запитів
    httpStatus = res.status;
    clientIp = header(res, 'X-Lab-Client-IP');
    try {
      body = res.json();
    } catch (e) {
      body = null; // невдалий розбір JSON теж має потрапити в метрику
    }
  } catch (e) {
    res = null;
    body = null;
    httpStatus = 0; // відсутня відповідь
    clientIp = '';
  }

  const valid =
    httpStatus === 200 &&
    body !== null &&
    body.status === 'ok' &&
    body.release === 'v1' &&
    knownInstances.includes(body.instance) &&
    clientIp !== '';

  const instance = body && typeof body.instance === 'string' ? body.instance : 'unknown';

  check(valid, { 'response valid': (v) => v });

  // рівно одна подія на спробу, включно з помилкою
  observations.add(1, {
    instance, // з відповіді, не з ітерації
    client_ip: clientIp,
    http_status: String(httpStatus),
    valid: String(valid),
    request_id: `${__VU}:${__ITER}`,
  });

  sleep(0.02);
}
