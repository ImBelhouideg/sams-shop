import http from 'k6/http';
import { Counter, Rate } from 'k6/metrics';

export const base = __ENV.TARGET || 'http://nginx:8080';
const statuses = {};
for (const n of [0, 200, 302, 400, 404, 409, 429, 500, 502, 503, 504, 'other'])
    statuses[n] = new Counter('status_' + n);
const invalid = new Rate('invalid_response');

export function request(method, path, expected, body = null) {
    const r = http.request(method, base + path, body, {
        redirects: 0, timeout: '6s', responseCallback: http.expectedStatuses(expected),
    });
    (statuses[r.status] || statuses.other).add(1);
    return r;
}

export function verify(ok) {
    invalid.add(!ok);
    return ok;
}

export function optionsFor(checkout) {
    const vus = Number(__ENV.VUS || 10);
    const duration = (__ENV.SECONDS || 10) + 's';
    const type = __ENV.TYPE || 'constant';
    let scenario = {executor: 'constant-vus', vus, duration};
    if (checkout) {
        scenario = {executor: 'shared-iterations', vus, iterations: Number(__ENV.ORDERS || 10),
                    maxDuration: duration};
    } else if (type === 'arrival') {
        scenario = {executor: 'constant-arrival-rate', duration, rate: Number(__ENV.RATE || 40),
                    timeUnit: '1s', preAllocatedVUs: vus, maxVUs: vus};
    } else if (type === 'ramp') {
        scenario = {executor: 'ramping-vus', startVUs: 1, stages: [{duration, target: vus}]};
    }
    return {
        scenarios: {lab: {...scenario, gracefulStop: '8s'}},
        noCookiesReset: !checkout,
        summaryTrendStats: ['avg','med','p(90)','p(95)','p(99)','max'],
        thresholds: {
            http_req_failed: ['rate<' + (__ENV.ERROR_RATE || '0.01')],
            invalid_response: ['rate==0'],
            [checkout ? 'checkout_ms' : 'http_req_duration']: ['p(95)<' + (__ENV.P95 || (checkout ? 1000 : 500))],
        },
    };
}

export function summary(data) {
    const m = data.metrics;
    const metric = key => m[key] ? m[key].values : {};
    const status = {};
    for (const key in statuses) {
        const n = metric('status_' + key).count;
        if (n) status[key] = n;
    }
    const result = {status, requests: metric('http_reqs').count, rps: metric('http_reqs').rate,
        failed: metric('http_req_failed').passes || 0, error_rate: metric('http_req_failed').rate,
        dropped: metric('dropped_iterations').count || 0, latency: metric('http_req_duration'),
        invalid: metric('invalid_response').passes || 0, checkout: metric('checkout_ms'),
        confirmed: metric('confirmed').count || 0, elapsed_ms: data.state.testRunDurationMs};
    return {stdout: 'LAB_RESULT ' + JSON.stringify(result) + '\n'};
}
