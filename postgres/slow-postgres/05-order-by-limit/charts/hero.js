const { C, text, rect, line, svg } = require('./common');
const fs = require('fs');
// the queue query with all three indexes on the table, as Postgres planned it
const r = JSON.parse(fs.readFileSync('../bench/bench-pg19.json')).cases.both;
const asc = r.queue_oldest, desc = r.queue_newest, scan = d => d.nodes[1];
// paid orders and table size from the setup output
const setup = fs.readFileSync('../bench/01_setup-pg19.out', 'utf8'), PAID = +setup.match(/^ paid +\| +(\d+)/m)[1];
const N = 5000000, fmt = n => Math.round(n).toLocaleString('en-US');
// the Limit node runs the index scan for 50 / estimated rows of its length: that's where the planner expected to stop
const expected = N * 50 / scan(asc).est_rows, readAsc = scan(asc).removed_by_filter + 50, readDesc = scan(desc).removed_by_filter + 50;
const ms = v => v >= 10 ? Math.round(v) + ' ms' : v.toFixed(2) + ' ms';
const L = 60, W = 880, SY = 420, SH = 64, X = n => L + W * n / N;
let b = '';
b += text(40, 66, 'Oldest first read 4,971,251 rows'.replace('4,971,251', fmt(readAsc)), { size: 46, weight: 500 });
b += text(40, 122, 'to return 50', { size: 46, weight: 500 });
b += text(40, 176, "status = 'paid' ORDER BY created_at LIMIT 50, walking the", { size: 28, fill: C.gray });
b += text(40, 212, 'index on (created_at, id). 5 million orders, PostgreSQL 19.0', { size: 28, fill: C.gray });
// the walk Postgres planned and the one it ran
b += line(X(expected), SY - 150, X(expected), SY - 4, { stroke: C.ink, sw: 3, dash: '6 6' });
b += text(X(expected) + 14, SY - 124, `Postgres planned to stop after ${fmt(expected)} rows`, { size: 26, weight: 700 });
b += line(L, SY - 40, X(readAsc) - 6, SY - 40, { sw: 4, arrow: true });
b += text(L + 30, SY - 56, `ORDER BY created_at: ${fmt(readAsc)} rows, ${ms(asc.plain_ms_median)}`, { size: 26 });
// the index: 5 million entries in time order, paid orders only at the newest end
b += rect(L, SY, W, SH, { fill: C.mist, stroke: C.ink, sw: 2, rx: 4 });
const paidW = Math.max(14, W * scan(asc).est_rows / N);
b += rect(L + W - paidW, SY, paidW, SH, { fill: C.lime, stroke: C.ink, sw: 2, rx: 0 });
b += text(L + 16, SY + 42, 'Jan 1', { size: 26, fill: C.gray });
b += text(L + W / 2, SY + 42, '5,000,000 orders in created_at order', { size: 26, fill: C.gray, anchor: 'middle' });
b += text(L + W - paidW - 12, SY + 42, 'Dec 14', { size: 26, fill: C.gray, anchor: 'end' });
b += text(L + W, SY + SH + 44, `All ${fmt(PAID)} paid orders are from the last 2 days`, { size: 26, weight: 700, anchor: 'end' });
b += line(L + W, SY + SH + 92, X(N - readDesc) - 70, SY + SH + 92, { sw: 4, arrow: true });
b += text(L + W, SY + SH + 134, `ORDER BY created_at DESC: ${fmt(readDesc)} rows, ${ms(desc.plain_ms_median)}`, { size: 26, anchor: 'end' });
fs.writeFileSync('hero.svg', svg(1000, SY + SH + 166, b));
