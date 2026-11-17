const { C, text, rect, line, svg } = require('./common');
const fs = require('fs');
// estimates before any ANALYZE saw the new rows: ../bench/04_bulk_load-pg<V>.out and ../bench/timeline-pg<V>.json
const V = process.argv[2] || '18';
const out = fs.readFileSync(`../bench/04_bulk_load-pg${V}.out`, 'utf8');
const sec = n => out.split(`### ${n}.`)[1].split('### ')[0];
const est = s => [...s.matchAll(/^ (?:Seq Scan|Bitmap Heap Scan|Index Scan)[^\n]*rows=(\d+) width/gm)].map(m => +m[1]);
const num = (s, re) => +s.match(re)[1];
const J = JSON.parse(fs.readFileSync(`../bench/timeline-pg${V}.json`));
const archived = +fs.readFileSync(`../bench/timeline-pg${V}.out`, 'utf8').match(/UPDATE (\d+)/)[1];
const total = num(sec(3), /count\s*\n-+\n\s+(\d+)/), sinceOct = num(sec(4), /since_oct \|\s*since_nov\s*\n[-+]+\n\s+(\d+)/);
const temp = sec(7), tempAct = temp.match(/rows\s+\|\s*shipped\s+\|\s*under_1000\s*\n[-+]+\n\s+(\d+) \|\s+(\d+) \|\s+(\d+)/);
const cases = [
  ['SELECT * FROM orders', 'row count: scaled by the current page count', est(sec(3))[0], total],
  ["created_at >= '2026-10-01'", 'with an index on created_at', est(sec(5))[0], sinceOct],
  ["created_at >= '2026-10-01'", 'no index on created_at', est(sec(4))[0], sinceOct],
  ["status = 'archived'", 'a value ANALYZE never saw', J.samples.find(s => s.phase === 'stale').archived_estimate, archived],
  ["status = 'shipped'", 'temp table, never analyzed: default guesses', est(temp)[1], +tempAct[2]],
];
const fmt = n => n.toLocaleString('en-US');
const X0 = 70, X1 = 930, lx = v => X0 + (X1 - X0) * Math.log10(Math.max(v, 1)) / 7;
let b = '', y = 300;
b += text(40, 66, 'What the planner sees without ANALYZE', { size: 46, weight: 500 });
b += text(40, 116, 'Estimated rows (black) against actual rows (lime) after a', { size: 28, fill: C.gray });
b += text(40, 152, 'bulk load and a backfill, both under the analyze threshold', { size: 28, fill: C.gray });
[1, 10, 100, 1000, 10000, 100000, 1000000, 10000000].forEach(v => {
  b += line(lx(v), 200, lx(v), y + cases.length * 128 - 60, { stroke: C.mist, sw: 2 });
  b += text(lx(v), 222, v >= 1e6 ? `${v / 1e6}M` : v >= 1000 ? `${v / 1000}k` : v, { size: 24, fill: C.gray, anchor: 'middle' });
});
cases.forEach(([q, note, e, a]) => {
  const off = Math.max(e, a) / Math.max(1, Math.min(e, a));
  b += text(40, y - 10, q, { size: 27, weight: 700, mono: true });
  b += text(40, y + 26, note, { size: 26, fill: C.gray });
  const yy = y + 58;
  b += line(lx(e), yy, lx(a), yy, { stroke: C.silver, sw: 6 });
  b += `<circle cx="${lx(e)}" cy="${yy}" r="13" fill="${C.ink}"/>`;
  b += `<circle cx="${lx(a)}" cy="${yy}" r="13" fill="${C.lime}" stroke="${C.ink}" stroke-width="2"/>`;
  const label = off < 1.1 || e === 1 ? `${fmt(e)} vs ${fmt(a)}` : `${fmt(e)} vs ${fmt(a)}, ${off >= 100 ? fmt(Math.round(off)) : off.toFixed(off < 10 ? 1 : 0)}x off`;
  b += text(960, y + 26, label, { size: 26, weight: 700, anchor: 'end' });
  y += 128;
});
fs.writeFileSync(V === '18' ? 'blindspots.svg' : `blindspots-pg${V}.svg`, svg(1000, y - 30, b));
