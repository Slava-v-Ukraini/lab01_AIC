import http from 'k6/http';
import { check } from 'k6';

export const options = {
    vus: Number(__ENV.VUS) || 1,
    duration: __ENV.DURATION || '10s',
    thresholds: {
        http_req_failed: ['rate<0.01'],     // менше 1% помилок
        http_req_duration: ['p(95)<500'],   // 95% запитів швидші за 500 мс
    },
};

const baseUrl = __ENV.BASE_URL || 'http://127.0.0.1:8080';
const jsonHeaders = { headers: { 'Content-Type': 'application/json' } };

export default function () {
    const health = http.get(`${baseUrl}/health`);
    check(health, { 'health is 200': (r) => r.status === 200 });

    const title = `k6 vacancy ${__VU}-${__ITER}`;
    const created = http.post(
        `${baseUrl}/api/v1/vacancies`,
        JSON.stringify({ title }),
        jsonHeaders
    );
    check(created, { 'create is 201': (r) => r.status === 201 });
    if (created.status !== 201) return;
    const id = created.json('id');

    const read = http.get(`${baseUrl}/api/v1/vacancies/${id}`);
    check(read, {
        'read is 200': (r) => r.status === 200,
        'read returns same id': (r) => r.json('id') === id,
    });

    const updated = http.put(
        `${baseUrl}/api/v1/vacancies/${id}`,
        JSON.stringify({ title: `${title} (updated)` }),
        jsonHeaders
    );
    check(updated, { 'update is 200': (r) => r.status === 200 });

    const found = http.get(`${baseUrl}/api/v1/vacancies?q=k6`);
    check(found, { 'search is 200': (r) => r.status === 200 });
}