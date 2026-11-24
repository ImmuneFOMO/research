const { C, text, rect, svg } = require('./common');
const fs = require('fs');
const r = JSON.parse(fs.readFileSync('../bench/bench-pg18.json')).cases;
const r17 = JSON.parse(fs.readFileSync('../bench/bench-pg17.json')).cases;
const rows = [
  ['failed orders,', 'last 7 days', 'eq_range'],
  ['pending orders,', 'any date', 'eq'],
  ['all orders,', 'one day', 'range'],
  ['newest 50', 'failed orders', 'order'],
  ['newest 50 failed', 'or pending', 'order_in'],
];
const plan = d => {
  const n = d.nodes.map(x => x.node);
  if (n.includes('Sort')) return 'Bitmap scan + Sort';
  if (!n.some(x => /Bitmap/.test(x)) && d.index_searches[0] > 1) return `skip scan, ${d.index_searches[0]} searches`;
  return n.find(x => /Scan/.test(x)).replace(/ (using|on) .*/, '').replace('Bitmap Heap', 'Bitmap');
};
const ms = v => (v >= 100 ? Math.round(v) : v.toFixed(1)) + ' ms';
const X1 = 400, X2 = 700, CW = 270, CH = 104, Y0 = 340, GAP = 16, NOTE = 44;
let b = '', y = Y0;
b += text(40, 66, 'Same two columns: PostgreSQL 18', { size: 46, weight: 500 });
b += text(40, 122, 'fixes one of three slow queries', { size: 46, weight: 500 });
b += text(40, 176, '10 million orders, plain query time, median of 35,', { size: 28, fill: C.gray });
b += text(40, 212, 'PostgreSQL 18.7 on an M3 Max laptop', { size: 28, fill: C.gray });
[[X1, '(status,', 'created_at)'], [X2, '(created_at,', 'status)']].forEach(([x, a, c]) => {
  b += text(x + CW / 2, Y0 - 62, a, { size: 27, mono: true, anchor: 'middle', weight: 700 });
  b += text(x + CW / 2, Y0 - 24, c, { size: 27, mono: true, anchor: 'middle', weight: 700 });
});
rows.forEach(([l1, l2, q]) => {
  b += text(40, y + 44, l1, { size: 28, weight: 500 });
  b += text(40, y + 80, l2, { size: 28, fill: C.gray });
  let note = false;
  [[X1, 'status_created'], [X2, 'created_status']].forEach(([x, k]) => {
    const d = r[k][q], d17 = r17[k][q], v = d.plain_ms_median, bad = d.buffers_hit >= 74075;
    b += rect(x, y, CW, CH, { fill: bad ? C.ink : C.lime, stroke: C.ink, sw: bad ? 0 : 2, rx: 8 });
    b += text(x + CW / 2, y + 50, ms(v), { size: 38, weight: 700, anchor: 'middle', fill: bad ? '#FFFFFF' : C.ink });
    b += text(x + CW / 2, y + 84, plan(d), { size: 24, anchor: 'middle', fill: bad ? '#FFFFFF' : C.gray });
    // PostgreSQL 17 only where it picked a different kind of plan
    if (d17.nodes[1].node.split(' ')[0] !== d.nodes[1].node.split(' ')[0]) {
      b += text(x + CW / 2, y + CH + 32, `on 17: ${ms(d17.plain_ms_median)}, ${plan(d17)}`, { size: 26, anchor: 'middle', weight: 700 });
      note = true;
    }
  });
  y += CH + GAP + (note ? NOTE : 0);
});
b += text(40, y + 26, 'Black: the plan read every page of the table.', { size: 26, fill: C.gray });
fs.writeFileSync('hero.svg', svg(1000, y + 60, b));
