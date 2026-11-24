const { C, text, rect, svg } = require('./common');
const fs = require('fs');
const r = JSON.parse(fs.readFileSync('../bench/bench-pg18.json')).cases;
const groups = [['eq_range', 'last 7 days'], ['eq_range_30d', 'last 30 days'], ['eq_range_90d', 'last 90 days']];
const series = [
  ['status_created', 'one index on (status, created_at)', C.lime, C.ink, 2],
  ['two_single', 'two single indexes, the plan Postgres picked', C.silver, C.silver, 0],
  ['two_single_bitmap', 'two single indexes, BitmapAnd forced', C.mist, C.ink, 2],
];
const MAX = Math.max(...groups.flatMap(([q]) => series.map(([k]) => r[k][q].plain_ms_median)));
const X = 40, BW = 720, Y0 = 380, GH = 230, BH = 40;
const ms = v => (v >= 10 ? Math.round(v) : v.toFixed(1)) + ' ms';
let b = '';
b += text(40, 66, 'One composite index against', { size: 46, weight: 500 });
b += text(40, 122, 'two single ones', { size: 46, weight: 500 });
b += text(40, 176, "status = 'failed' AND a created_at range, plain query", { size: 28, fill: C.gray });
b += text(40, 212, 'time, median of 35, PostgreSQL 18.7', { size: 28, fill: C.gray });
series.forEach(([, label, f, st, sw], i) => {
  b += rect(40, 244 + i * 38, 26, 26, { fill: f, stroke: st, rx: 3, sw }) + text(80, 266 + i * 38, label, { size: 26, fill: C.gray });
});
groups.forEach(([q, label], g) => {
  const y = Y0 + g * GH;
  b += text(40, y + 22, label, { size: 30, weight: 700 });
  series.forEach(([k, , f, st, sw], i) => {
    const d = r[k][q], v = d.plain_ms_median, w = Math.max(4, BW * v / MAX), yy = y + 42 + i * (BH + 10);
    const via = k === 'two_single' ? 'via the ' + d.nodes.find(n => /Scan/.test(n.node)).node.match(/using orders_(\w+)_idx/)[1].replace('created', 'created_at') + ' index' : '';
    b += rect(X, yy, w, BH, { fill: f, stroke: st, rx: 3, sw });
    b += text(X + w + 12, yy + 30, ms(v), { size: 28, weight: k === 'status_created' ? 700 : 400 });
    if (via) b += text(X + w + 110, yy + 30, via, { size: 24, fill: C.gray });
  });
});
fs.writeFileSync('bitmap.svg', svg(1000, Y0 + groups.length * GH - 10, b));
