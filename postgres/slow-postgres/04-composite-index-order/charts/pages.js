const { C, text, rect, svg } = require('./common');
const fs = require('fs');
const r = JSON.parse(fs.readFileSync('../bench/bench-pg18.json')).cases;
// index pages from the index-only count(*), heap pages = the full query's buffers minus those
const rows = [['status_created', '(status, created_at)', C.ink], ['created_status', '(created_at, status)', C.ink]].map(([k, label, fill]) => {
  const idx = r[k].eq_range_count.buffers_hit, all = r[k].eq_range.buffers_hit;
  return { label, fill, idx, heap: all - idx, all, ms: r[k].eq_range.plain_ms_median };
});
const fmt = n => n.toLocaleString('en-US');
const X = 40, BW = 900, MAX = Math.max(...rows.map(x => x.all)), Y0 = 330, GH = 210, BH = 70;
let b = '';
b += text(40, 66, `Same ${fmt(4031)} rows,`, { size: 46, weight: 500 });
b += text(40, 122, `${Math.round(rows[1].idx / rows[0].idx)} times the index pages`, { size: 46, weight: 500 });
b += text(40, 176, 'Failed orders in the last 7 days: pages each plan', { size: 28, fill: C.gray });
b += text(40, 212, 'touched, PostgreSQL 18.7 (17.7 reads the same pages)', { size: 28, fill: C.gray });
b += rect(40, 246, 26, 26, { fill: C.ink, rx: 3, sw: 0 }) + text(80, 268, 'index pages', { size: 26, fill: C.gray });
b += rect(270, 246, 26, 26, { fill: C.silver, rx: 3, sw: 0 }) + text(310, 268, 'heap pages, the same in both', { size: 26, fill: C.gray });
rows.forEach((x, i) => {
  const y = Y0 + i * GH, wi = Math.max(6, BW * x.idx / MAX), wh = BW * x.heap / MAX;
  b += text(X, y + 30, x.label, { size: 30, mono: true, weight: 700 });
  b += rect(X, y + 50, wi, BH, { fill: x.fill, sw: 0, rx: 3 });
  b += rect(X + wi, y + 50, wh, BH, { fill: C.silver, sw: 0, rx: 3 });
  b += text(X + wi + wh - 16, y + 50 + 46, fmt(x.heap), { size: 28, anchor: 'end' });
  b += text(X, y + 50 + BH + 40, `${fmt(x.idx)} index pages, ${x.ms.toFixed(1)} ms`, { size: 30, weight: 700 });
});
fs.writeFileSync('pages.svg', svg(1000, Y0 + rows.length * GH + 20, b));
