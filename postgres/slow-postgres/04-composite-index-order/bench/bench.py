#!/usr/bin/env python3
# Warm timings for every index set in queries.CASES: all relations prewarmed into shared_buffers,
# one EXPLAIN (ANALYZE, BUFFERS) per query, then the plain query 2 + 7 times; median of the last 7 from psql \timing.
# Works on PostgreSQL 17 and 18; output goes to bench-pg<major>.out/.json unless OUT is set.
import json, os, re, statistics, subprocess
from queries import Q, CASES

PSQL = os.environ.get('PSQL', 'psql -h 127.0.0.1 -p 5504 -U postgres').split()
RUNS = 7

def psql(sql, *flags):
    return subprocess.run(PSQL + ['-X', '-v', 'ON_ERROR_STOP=1', *flags], input=sql, capture_output=True, text=True, check=True).stdout

rows = lambda sql: [l.split('|') for l in psql(sql, '-At').strip().split('\n') if l]
idx = {name: int(b) for name, b in rows("SELECT indexrelid::regclass, pg_relation_size(indexrelid) FROM pg_index WHERE indrelid = 'orders'::regclass;")}
version = psql("SHOW server_version;", '-At').strip()
OUT = os.environ.get('OUT', f"bench-pg{version.split('.')[0]}")
stats = rows("SELECT attname, n_distinct, correlation FROM pg_stats WHERE tablename = 'orders' AND attname IN ('status', 'created_at');")
psql("CREATE EXTENSION IF NOT EXISTS pg_prewarm; SELECT sum(pg_prewarm(c)) FROM unnest(ARRAY['orders'] || ARRAY(SELECT indexrelid::regclass::text FROM pg_index WHERE indrelid = 'orders'::regclass)) c;")

script = "SET timezone = 'UTC';\n"
for case, (keep, settings, qs) in CASES.items():
    hide = [i for i in idx if i != 'orders_pkey' and i not in keep]
    script += f"BEGIN;\nDROP INDEX {', '.join(hide)};\n{settings}\n"
    for q in qs:
        script += f"{Q[q]};\n" * 2
        script += f"\\echo @@plan {case} {q}\nEXPLAIN (ANALYZE, BUFFERS) {Q[q]};\n\\echo @@end\n"
    script += "\\timing on\n"
    for r in range(RUNS):
        for q in qs:
            script += f"\\echo @@run {case} {q} {r}\n{Q[q]};\n"
    script += "\\timing off\nROLLBACK;\n"
out = psql(script)
open(f'{OUT}.out', 'w').write(out)

def nodes(plan):
    # each plan node with the shared buffers it reports (index nodes inside a bitmap scan report index pages only)
    out = []
    for line in plan.split('\n'):
        m = re.match(r'\s*(?:->\s+)?([A-Z][^(]*?)\s+\(cost=', line)
        if m:
            out.append({'node': m[1], 'buffers_hit': None})
        b = re.search(r'Buffers: shared hit=(\d+)', line)
        if b and out and out[-1]['buffers_hit'] is None:
            out[-1]['buffers_hit'] = int(b[1])
    return out

res = {'server_version': version, 'index_bytes': idx, 'pg_stats': {a: {'n_distinct': float(n), 'correlation': float(c)} for a, n, c in stats}, 'cases': {}}
for case, q, plan in re.findall(r'@@plan (\S+) (\S+)\n(.*?)\n@@end', out, re.S):
    res['cases'].setdefault(case, {})[q] = {
        'kept_indexes': CASES[case][0], 'settings': CASES[case][1], 'sql': Q[q], 'plan': plan,
        'nodes': nodes(plan),
        'est_cost': float(re.search(r'cost=[\d.]+\.\.([\d.]+)', plan)[1]),
        'execution_ms': float(re.search(r'Execution Time: ([\d.]+)', plan)[1]),
        'buffers_hit': int(re.search(r'Buffers: shared hit=(\d+)', plan)[1]),
        'index_searches': [int(x) for x in re.findall(r'Index Searches: (\d+)', plan)],
    }
for block in out.split('@@run ')[1:]:
    case, q, r = block.split('\n', 1)[0].split()
    res['cases'][case][q].setdefault('plain_ms', []).append(float(re.search(r'^Time: ([\d.]+) ms', block, re.M)[1]))
for case, qs in res['cases'].items():
    for q, d in qs.items():
        d['plain_ms_median'] = round(statistics.median(d['plain_ms']), 3)
        print(f"{case:20} {q:15} {d['plain_ms_median']:9.3f} ms  cost {d['est_cost']:10.0f}  exec {d['execution_ms']:9.3f}  buf {d['buffers_hit']:6}  {[n['node'][:40] + ' ' + str(n['buffers_hit']) for n in d['nodes']]} searches={d['index_searches']}")
json.dump(res, open(f'{OUT}.json', 'w'), indent=1)
