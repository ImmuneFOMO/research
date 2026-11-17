const { C, text, line, svg } = require('./common');
const fs = require('fs');
// every sample from ../bench/timeline-pg<V>.json: endpoint time (median of 4 runs) and n_mod_since_analyze, every 5 s
// node hero.js writes hero.svg from PostgreSQL 18; node hero.js 17 writes hero-pg17.svg
const V = process.argv[2] || '18';
const J = JSON.parse(fs.readFileSync(`../bench/timeline-pg${V}.json`));
const S = J.samples, E = J.events, st = S.find(s => s.phase === 'stale');
const fmt = n => Math.round(n).toLocaleString('en-US');
const T0 = -60, T1 = Math.ceil(S[S.length - 1].t / 60) * 60;
const L = 70, R = 950, x = t => L + (R - L) * (t - T0) / (T1 - T0);
const AY0 = 360, AY1 = 610, YMAX = Math.ceil(Math.max(...S.map(s => s.endpoint_median_ms)) / 10) * 10;
const ya = v => AY1 - (AY1 - AY0) * v / YMAX;
const BY0 = 720, BY1 = 900, NMAX = 550000, yb = v => BY1 - (BY1 - BY0) * v / NMAX;
const tAn = E.autoanalyze_seen.t, thr = st.threshold;
let b = '';
b += text(40, 66, 'Postgres planned for 1 row', { size: 46, weight: 500 });
b += text(40, 122, `and read ${fmt(st.n_mod_since_analyze)} on every call`, { size: 46, weight: 500 });
b += text(40, 176, 'One endpoint query timed every 5 seconds around a', { size: 28, fill: C.gray });
b += text(40, 212, `backfill, PostgreSQL ${V}, 4 vCPU cloud VM`, { size: 28, fill: C.gray });
b += `<rect x="${x(0)}" y="${AY0 - 40}" width="${x(tAn) - x(0)}" height="${BY1 - AY0 + 40}" fill="${C.lime}" opacity="0.3"/>`;
[[0, ['backfill'], 'start'], [E.deliver.t, ['+40,000', 'changes'], 'end'], [tAn, ['autovacuum', 'ANALYZE'], 'start']].forEach(([t, s, a]) => {
  b += line(x(t), AY0 - 40, x(t), BY1, { stroke: C.ink, sw: 2 });
  s.forEach((w, i) => { b += text(x(t) + (a === 'start' ? 8 : -8), 262 + i * 30, w, { size: 27, weight: 700, anchor: a }); });
});
b += text(L - 30, AY0 - 52, 'ms per call', { size: 26, fill: C.gray });
[0, YMAX / 2, YMAX].forEach(v => {
  b += line(L, ya(v), R, ya(v), { stroke: C.silver, sw: 1, dash: '3 5' });
  b += text(L - 12, ya(v) + 9, v, { size: 26, fill: C.gray, anchor: 'end' });
});
S.forEach(s => { b += `<circle cx="${x(s.t).toFixed(1)}" cy="${ya(s.endpoint_median_ms).toFixed(1)}" r="5" fill="${C.ink}"/>`; });
b += text((x(0) + x(E.deliver.t)) / 2, ya(J.stale_endpoint_ms.median) + 70, `${J.stale_endpoint_ms.median.toFixed(1)} ms, estimate: 1 row`, { size: 30, weight: 700, anchor: 'middle' });
b += text(x(tAn) + 14, ya(0) - 22, `${J.fresh_endpoint_ms.median.toFixed(2)} ms`, { size: 30, weight: 700 });
// inside the shaded band, right of the backfill line, so no event line crosses it
b += text(x(0) + 12, BY0 - 30, 'rows changed since the last ANALYZE', { size: 26, fill: C.gray });
b += line(L, yb(thr), R, yb(thr), { stroke: C.ink, sw: 2, dash: '8 7' });
b += text(R, yb(thr) - 12, `threshold ${fmt(thr)}`, { size: 26, anchor: 'end', weight: 700 });
b += `<polyline points="${S.map(s => `${x(s.t).toFixed(1)},${yb(s.n_mod_since_analyze).toFixed(1)}`).join(' ')}" fill="none" stroke="${C.ink}" stroke-width="4" stroke-linejoin="round"/>`;
b += text((x(0) + x(E.deliver.t)) / 2, yb(st.n_mod_since_analyze) + 36, `${fmt(st.n_mod_since_analyze)}: under it, no ANALYZE`, { size: 27, anchor: 'middle' });
b += line(L, BY1, R, BY1, { stroke: C.silver, sw: 2 });
for (let m = T0 / 60; m <= T1 / 60; m += 1) b += text(x(m * 60), BY1 + 34, m === 0 ? '0' : `${m > 0 ? '+' : ''}${m}`, { size: 26, fill: C.gray, anchor: 'middle' });
b += text(R, BY1 + 72, 'minutes after the backfill', { size: 26, fill: C.gray, anchor: 'end' });
fs.writeFileSync(V === '18' ? 'hero.svg' : `hero-pg${V}.svg`, svg(1000, BY1 + 96, b));
