const { C, text, rect, svg } = require('./common');
const fs = require('fs');
// the NOTICE lines of section 2 in ../bench/03_pagination-pg19.out
const out = fs.readFileSync('../bench/03_pagination-pg19.out', 'utf8');
const lt = out.match(/created_at < cursor: (\d+) pages, (\d+) rows returned, (\d+) of (\d+)/);
const le = out.match(/created_at <= cursor: page (\d+) is the same 50 rows/), leRows = +out.match(/created_at <= cursor: \d+ pages, (\d+) rows returned/)[1];
const rc = out.match(/\(created_at, id\) < cursor: (\d+) pages, (\d+) rows returned/);
const N = +lt[4], fmt = n => (+n).toLocaleString('en-US');
const X = 40, W = 900, Y0 = 290, GH = 190, BH = 48, w = n => Math.max(8, W * n / N);
let b = '';
b += text(40, 66, 'Without a tie-breaker the cursor', { size: 44, weight: 500 });
b += text(40, 118, 'loses rows or gets stuck', { size: 44, weight: 500 });
b += text(40, 172, 'Every page of 5 million orders, 50 at a time, newest first.', { size: 28, fill: C.gray });
b += text(40, 208, '100 imports of 500 orders each share one created_at.', { size: 28, fill: C.gray });
const row = (i, label, n, fill, note, noteW) => {
  const y = Y0 + i * GH;
  b += text(X, y, label, { size: 28, mono: true, weight: 700 });
  b += rect(X, y + 22, W, BH, { fill: C.mist, stroke: C.silver, sw: 1.5, rx: 3 });
  b += rect(X, y + 22, w(n), BH, { fill, stroke: C.ink, sw: fill === C.lime ? 2 : 0, rx: 3 });
  b += text(X, y + 22 + BH + 40, note, { size: 27, weight: noteW || 400 });
};
row(0, 'created_at < $1', lt[2], C.ink, `${fmt(lt[2])} returned, ${fmt(lt[3])} never shown`);
row(1, 'created_at <= $1', leRows, C.ink, `stuck at page ${fmt(le[1])}: the same 50 rows forever`);
row(2, '(created_at, id) < ($1, $2)', rc[2], C.lime, `all ${fmt(rc[2])}, each exactly once`, 700);
fs.writeFileSync('cursor.svg', svg(1000, Y0 + 2 * GH + 130, b));
