const { C, text, rect, line, svg } = require('./common');
const fs = require('fs');
// estimates from ../bench/05_extended-pg<V>.out, section by section
const V = process.argv[2] || '18';
const out = fs.readFileSync(`../bench/05_extended-pg${V}.out`, 'utf8');
const sec = n => out.split(`### ${n}.`)[1].split('### ')[0];
const top = s => [...s.matchAll(/^ (\w[\w ]*?)\s+\(cost=[\d.]+\.\.[\d.]+ rows=(\d+) width/gm)].map(m => +m[2]);
const actual = sec(1).match(/^\s+(\d+) \|\s+(\d+) \|\s+(\d+)$/m), groups = +sec(1).match(/city_postcode_groups\s*\n-+\n\s+(\d+)/)[1];
const none = top(sec(2)), dep = top(sec(3)).slice(1), mcv = top(sec(4)), nd = top(sec(5));
const fmt = n => n.toLocaleString('en-US');
const cases = [
  { q: "country = 'PT' AND city = 'Lisbon'", act: +actual[1], bars: [['no extended stats', none[0]], ['dependencies', dep[0]], ['mcv', mcv[0]]] },
  { q: "country = 'ES' AND city = 'Lisbon'", act: +actual[2], bars: [['no extended stats', none[1]], ['dependencies', dep[1]], ['mcv', mcv[1]]] },
  { q: 'GROUP BY city, postcode', act: groups, bars: [['no extended stats', none[2]], ['ndistinct', nd[0]]] },
];
// log scale from 1 to 1,000,000 rows
const X0 = 330, X1 = 900, lx = v => X0 + (X1 - X0) * Math.log10(Math.max(v, 1)) / 6, BH = 34;
let b = '', y = 250;
b += text(40, 66, 'Fresh statistics, wrong estimate', { size: 46, weight: 500 });
b += text(40, 116, 'Estimated rows, or groups for GROUP BY, on a log scale.', { size: 28, fill: C.gray });
b += text(40, 152, 'Dashed: the real count. Lime: within 2x of it.', { size: 28, fill: C.gray });
cases.forEach(c => {
  b += text(40, y, c.q, { size: 28, weight: 700, mono: true });
  b += text(40, y + 38, `actual: ${fmt(c.act)}`, { size: 26, fill: C.gray });
  y += 64;
  c.bars.forEach(([k, v]) => {
    const good = c.act === 0 ? v <= 10 : v / c.act < 2 && c.act / v < 2;
    b += text(X0 - 16, y + 26, k, { size: 26, anchor: 'end' });
    b += rect(X0, y, Math.max(4, lx(v) - X0), BH, { fill: good ? C.lime : C.ink, stroke: C.ink, rx: 3, sw: good ? 2 : 0 });
    b += text(Math.max(X0 + 4, lx(v)) + 12, y + 27, fmt(v), { size: 26, weight: 700 });
    y += BH + 12;
  });
  if (c.act > 0) b += line(lx(c.act), y - c.bars.length * (BH + 12) - 8, lx(c.act), y - 4, { stroke: C.ink, sw: 3, dash: '6 5' });
  y += 56;
});
fs.writeFileSync(V === '18' ? 'extended.svg' : `extended-pg${V}.svg`, svg(1000, y - 20, b));
