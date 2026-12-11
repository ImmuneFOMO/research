const { C, text, line, svg } = require('./common');
const fs = require('fs');
const r = JSON.parse(fs.readFileSync('../bench/bench-pg19.json')).cases;
// country shares from the setup output, e.g. " US      | 2000000 | 40.00"
const share = Object.fromEntries([...fs.readFileSync('../bench/01_setup-pg19.out', 'utf8').matchAll(/^ ([A-Z]{2}) +\| +(\d+) \| +([\d.]+)$/gm)].map(m => [m[1], +m[3]]));
const cs = Object.keys(r.sort_only).filter(k => k.startsWith('country_')).map(k => k.slice(8));
const pts = cs.map(c => {
  const q = 'country_' + c, picked = r.both[q].nodes.some(n => n.node.startsWith('Sort')) ? 'filter' : 'sort';
  return { c, f: share[c], sort: r.sort_only[q].plain_ms_median, filter: r.filter_only[q].plain_ms_median, picked };
}).sort((a, b) => a.f - b.f);
const L = 110, R = 720, T = 320, B = 880, LX0 = -2, LX1 = Math.log10(40), LY0 = Math.log10(0.03), LY1 = Math.log10(500);
const X = f => L + (Math.log10(f) - LX0) / (LX1 - LX0) * (R - L);
const Y = ms => B - (Math.log10(ms) - LY0) / (LY1 - LY0) * (B - T);
let b = '';
b += text(40, 66, 'An index on the sort column wins', { size: 44, weight: 500 });
b += text(40, 118, 'until the filter gets rare', { size: 44, weight: 500 });
b += text(40, 172, "WHERE country = ? ORDER BY created_at DESC LIMIT 50,", { size: 28, fill: C.gray });
b += text(40, 208, 'plain query time, median of 45, PostgreSQL 19.0', { size: 28, fill: C.gray });
b += `<circle cx="54" cy="252" r="10" fill="${C.ink}" stroke="#FFFFFF" stroke-width="3"/>` + text(76, 261, 'the plan Postgres picked with both indexes', { size: 26, fill: C.gray });
[0.1, 1, 10, 100].forEach(v => {
  b += line(L, Y(v), R, Y(v), { stroke: '#E4E4E4', sw: 1.5 });
  b += text(L - 14, Y(v) + 9, v < 1 ? '0.1' : v, { size: 26, fill: C.gray, anchor: 'end' });
});
b += line(L, B, R, B, { stroke: C.gray, sw: 2 });
b += text(L - 14, T - 20, 'ms', { size: 26, fill: C.gray, anchor: 'end' });
[[0.01, '0.01%'], [0.1, '0.1%'], [1, '1%'], [10, '10%'], [40, '40%']].forEach(([f, s]) => {
  b += line(X(f), B, X(f), B + 10, { stroke: C.gray, sw: 2 });
  b += text(X(f), B + 44, s, { size: 26, fill: C.gray, anchor: 'middle' });
});
b += text((L + R) / 2, B + 90, 'share of orders from that country (log scale)', { size: 26, fill: C.gray, anchor: 'middle' });
const d = k => pts.map((p, i) => (i ? 'L' : 'M') + X(p.f).toFixed(1) + ' ' + Y(p[k]).toFixed(1)).join(' ');
b += `<path d="${d('filter')}" fill="none" stroke="${C.ink}" stroke-width="4" stroke-linejoin="round"/>`;
b += `<path d="${d('sort')}" fill="none" stroke="${C.ink}" stroke-width="11" stroke-linejoin="round" stroke-linecap="round"/>`;
b += `<path d="${d('sort')}" fill="none" stroke="${C.lime}" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"/>`;
b += pts.map(p => `<circle cx="${X(p.f)}" cy="${Y(p[p.picked])}" r="10" fill="${C.ink}" stroke="#FFFFFF" stroke-width="3"/>`).join('');
const last = pts[pts.length - 1], first = pts[0], LX = R + 18;
b += text(LX, Y(last.filter) + 2, 'index on country,', { size: 26, weight: 700 }) + text(LX, Y(last.filter) + 34, 'then sort', { size: 26, weight: 700 });
b += text(LX, Y(last.filter) + 66, `${Math.round(last.filter)} ms at ${last.f}%`, { size: 26, fill: C.gray });
b += text(LX, Y(last.sort) - 30, 'index on', { size: 26, weight: 700 }) + text(LX, Y(last.sort) + 2, 'created_at,', { size: 26, weight: 700 });
b += text(LX, Y(last.sort) + 34, 'stop at 50', { size: 26, weight: 700 });
b += text(X(first.f) + 16, Y(first.sort) - 18, `${Math.round(first.sort)} ms at ${first.f}%`, { size: 26, fill: C.gray });
fs.writeFileSync('crossover.svg', svg(1000, B + 120, b));
