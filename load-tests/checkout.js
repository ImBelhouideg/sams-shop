import { Counter, Trend } from 'k6/metrics';
import { optionsFor, request, verify, summary } from './common.js';
export const options = optionsFor(true);
export const handleSummary = summary;
const duration = new Trend('checkout_ms', true);
const confirmed = new Counter('confirmed');

export default function () {
    if (!verify(request('GET', '/', 200).status === 200)) return;
    if (!verify(request('POST', '/cart/add/1', 302, '').status === 302)) return;
    const cart = request('GET', '/cart', 200);
    const match = /name="idempotency_key" value="([a-f0-9]{64})"/.exec(cart.body);
    if (!verify(cart.status === 200 && !!match)) return;
    const r = request('POST', '/checkout', 302, {
        customer_name: 'Synthetic', customer_email: 'lab@example.test', idempotency_key: match[1],
    });
    duration.add(r.timings.duration);
    if (!verify(r.status === 302 && /^\/orders\/\d+$/.test(r.headers.Location))) return;
    const order = request('GET', r.headers.Location, 200);
    if (verify(order.status === 200 && order.body.includes('Your order is in!'))) confirmed.add(1);
}
