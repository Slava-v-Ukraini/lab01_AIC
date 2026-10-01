import http from 'k6/http';
import { check } from 'k6';

export const options = {
  vus: Number(__ENV.VUS || 1),
  duration: __ENV.DURATION || '15s',
};

const baseUrl = __ENV.BASE_URL || 'http://localhost:8080';

export default function () {
  const health = http.get(`${baseUrl}/health`);
  check(health, { 'health is 200': (response) => response.status === 200 });

  const created = http.post(
    `${baseUrl}/api/v1/notes`,
    JSON.stringify({ content: `k6 note ${__VU}-${__ITER}` }),
    { headers: { 'Content-Type': 'application/json' } },
  );
  check(created, { 'note is created': (response) => response.status === 201 });
}
