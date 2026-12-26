import { optionsFor, request, verify, summary } from './common.js';
export const options = optionsFor(false);
export const handleSummary = summary;
export default function () {
    const r = request('GET', '/', 200);
    verify(r.status === 200 && r.body.includes('Canvas Tote Bag'));
}
