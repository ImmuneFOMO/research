const { C, text, rect, line, svg } = require('./common');
const fs = require('fs');
const j = JSON.parse(fs.readFileSync('../bench/bench-pg18.json'));
const r = j.cases, r17 = JSON.parse(fs.readFileSync('../bench/bench-pg17.json')).cases;
const N = [['4', 'status'], ['100', 'customer_id % 100'], ['1000', 'customer_id % 1000'], ['10000', 'customer_id % 10000'],
  ['20000', 'customer_id % 20000'], ['50000', 'customer_id % 50000'], ['100000', 'customer_id % 100000'], ['200000', 'customer_id']];
// x = status is the (status, created_at) index itself, so it reads the same case as the hero chart
const pick = (res, n) => n === '4' ? res.status_created.range : res[`skip_${n}`].range;
const rows = N.map(([n, col]) => ({ n: (+n).toLocaleString('en-US'), col, d: pick(r, n) }));
const seq17 = N.map(([n]) => pick(r17, n).plain_ms_median).sort((a, b) => a - b);
const v17 = (seq17[3] + seq17[4]) / 2; // the dashed line sits at their median
const pages = Math.round(j.index_bytes.orders_c20000_created_idx / 8192);
const MAX = Math.max(v17, ...rows.map(x => x.d.plain_ms_median));
const X = 40, BW = 520, Y0 = 370, GH = 104, BH = 44, CUT = 5;
const ms = v => (v >= 10 ? Math.round(v) : v.toFixed(1)) + ' ms';
const fmt = n => n.toLocaleString('en-US');
const yOf = i => Y0 + i * GH + (i >= CUT ? 56 : 0);
let b = '';
b += text(40, 66, 'PostgreSQL 18 skips while the', { size: 46, weight: 500 });
b += text(40, 122, 'first column has few values', { size: 46, weight: 500 });
b += text(40, 176, 'One day of orders from an index on (x, created_at),', { size: 28, fill: C.gray });
b += text(40, 212, "the planner's own choice, plain query time, median of 35", { size: 28, fill: C.gray });
b += text(40, 290, 'distinct values of x', { size: 26, fill: C.gray });
const x17 = X + BW * v17 / MAX, yEnd = yOf(rows.length - 1) + 40 + BH + 10;
b += text(x17, Y0 - 52, 'PostgreSQL 17, all eight:', { size: 24, fill: C.gray, anchor: 'middle' });
b += text(x17, Y0 - 22, `Seq Scan, ${Math.round(seq17[0])} to ${ms(seq17[7])}`, { size: 24, fill: C.gray, anchor: 'middle' });
b += line(x17, Y0 - 12, x17, Y0 + 2, { stroke: C.gray, sw: 3, dash: '6 5' });
rows.forEach((x, i) => {
  const y = yOf(i), v = x.d.plain_ms_median, seq = !x.d.index_searches.length, w = Math.max(5, BW * v / MAX);
  b += text(X, y + 26, x.n, { size: 30, weight: 700 }) + text(X + 140, y + 26, x.col, { size: 24, mono: true, fill: C.gray });
  b += line(x17, y + 34, x17, y + 40 + BH + 6, { stroke: C.gray, sw: 3, dash: '6 5' });
  b += rect(X, y + 40, w, BH, { fill: seq ? C.ink : C.lime, stroke: C.ink, rx: 3, sw: seq ? 0 : 2 });
  const lx = Math.max(X + w, seq ? x17 : 0) + 14;
  b += text(lx, y + 40 + 32, ms(v), { size: 30, weight: 700 });
  b += text(lx + ms(v).length * 17 + 14, y + 40 + 32, seq ? 'Seq Scan' : `${fmt(x.d.index_searches[0])} searches`, { size: 24, fill: C.gray });
});
const yc = yOf(CUT) - 30;
b += line(40, yc, 960, yc, { stroke: C.ink, sw: 2, dash: '10 8' });
b += text(960, yc - 14, `planner's cutoff: the index has ${fmt(pages)} pages`, { size: 24, anchor: 'end', weight: 700 });
fs.writeFileSync('skip.svg', svg(1000, yEnd + 30, b));
