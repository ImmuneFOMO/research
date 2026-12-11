#!/usr/bin/env python3
# Warm timings for every index set in queries.CASES: all relations prewarmed into shared_buffers,
# one EXPLAIN (ANALYZE, BUFFERS) per query, then the plain query 2 + 15 times in a row, timed with psql \timing.
# The whole script runs ROUNDS times (default 3) and the median pools all 45 timed runs: sub-millisecond times
# on a cloud VM jump between rounds more than they do within one.
import json, os, re, statistics, subprocess, sys
from queries import Q, CASES, PAGES

C = sys.argv[1] if len(sys.argv) > 1 else 'sp05-pg18'
# PSQL overrides the docker exec, e.g. PSQL='psql -h 127.0.0.1 -p 5505 -U postgres' for a native install
PSQL = os.environ.get('PSQL', '').split() or ['docker', 'exec', '-i', C, 'psql', '-U', 'postgres']
OUT = os.environ.get('OUT', 'bench')
RUNS = 15
ROUNDS = int(os.environ.get('ROUNDS', 3))

def psql(sql, *flags):
    return subprocess.run(PSQL + ['-X', '-v', 'ON_ERROR_STOP=1', *flags], input=sql, capture_output=True, text=True, check=True).stdout

rows = lambda sql: [l.split('|') for l in psql(sql, '-At').strip().split('\n') if l]
idx = {name: int(b) for name, b in rows("SELECT indexrelid::regclass, pg_relation_size(indexrelid) FROM pg_index WHERE indrelid = 'orders'::regclass;")}
version = psql("SHOW server_version;", '-At').strip()
psql("CREATE EXTENSION IF NOT EXISTS pg_prewarm; SELECT sum(pg_prewarm(c)) FROM unnest(ARRAY['orders'] || ARRAY(SELECT indexrelid::regclass::text FROM pg_index WHERE indrelid = 'orders'::regclass)) c;")

# keyset cursor for page p: the last row of page p - 1, newest first. Page 1 starts above the newest row.
cursor = {1: ('infinity', 0)}
for p in PAGES[1:]:
    cursor[p] = tuple(rows(f"SET timezone = 'UTC'; SELECT created_at, id FROM orders ORDER BY created_at DESC, id DESC OFFSET {(p - 1) * 50 - 1} LIMIT 1;")[-1])
sql = {k: v.format(ts=cursor[int(k.rsplit('_', 1)[1])][0], id=cursor[int(k.rsplit('_', 1)[1])][1]) if k.startswith('keyset') else v for k, v in Q.items()}

script = "SET timezone = 'UTC';\n"
for case, (keep, settings, qs) in CASES.items():
    hide = [i for i in idx if i != 'orders_pkey' and i not in keep]
    script += f"BEGIN;\n{'DROP INDEX ' + ', '.join(hide) + ';' if hide else ''}\n{settings}\n"
    for q in qs:
        script += "\\o /dev/null\n" + f"{sql[q]};\n" * 2 + "\\o\n"
        script += f"\\echo @@plan {case} {q}\nEXPLAIN (ANALYZE, BUFFERS) {sql[q]};\n\\echo @@end\n"
    # result rows go to /dev/null, the Time: lines still print
    script += "\\o /dev/null\n\\timing on\n"
    # each query back to back: two untimed runs right before its timed ones, so a slow query before it
    # doesn't leave the CPU caches cold for a fast one
    for q in qs:
        for r in range(-2, RUNS):
            script += f"\\echo @@run {case} {q} {r}\n{sql[q]};\n"
    script += "\\timing off\n\\o\nROLLBACK;\n"
outs = [psql(script) for _ in range(ROUNDS)]
open(f'{OUT}.out', 'w').write(''.join(f'@@round {i + 1}\n{o}' for i, o in enumerate(outs)))
# plans come from round 1; every round's plans are in the .out
out = outs[0]

def nodes(plan):
    # each plan node with its rows and the shared buffers it reports
    res = []
    for line in plan.split('\n'):
        m = re.match(r'\s*(?:->\s+)?([A-Z][^(]*?)\s+\(cost=([\d.]+)\.\.([\d.]+) rows=(\d+) width=\d+\) \(actual time=[\d.]+\.\.[\d.]+ rows=([\d.]+) loops=(\d+)\)', line)
        if m:
            res.append({'node': m[1], 'cost': [float(m[2]), float(m[3])], 'est_rows': int(m[4]), 'rows': float(m[5]), 'loops': int(m[6]), 'buffers_hit': None})
        b = re.search(r'Buffers: shared hit=(\d+)', line)
        if b and res and res[-1]['buffers_hit'] is None:
            res[-1]['buffers_hit'] = int(b[1])
        f = re.search(r'Rows Removed by Filter: (\d+)', line)
        if f and res:
            res[-1]['removed_by_filter'] = int(f[1])
    return res

res = {'server_version': version, 'rounds': ROUNDS, 'index_bytes': idx, 'cursors': cursor, 'cases': {}}
for case, q, plan in re.findall(r'@@plan (\S+) (\S+)\n(.*?)\n@@end', out, re.S):
    res['cases'].setdefault(case, {})[q] = {
        'kept_indexes': CASES[case][0], 'settings': CASES[case][1], 'sql': sql[q], 'plan': plan,
        'nodes': nodes(plan),
        'execution_ms': float(re.search(r'Execution Time: ([\d.]+)', plan)[1]),
        'buffers_hit': int(re.search(r'Buffers: shared hit=(\d+)', plan)[1]),
    }
for i, o in enumerate(outs):
    for block in o.split('@@run ')[1:]:
        case, q, r = block.split('\n', 1)[0].split()
        if int(r) < 0:
            continue
        d = res['cases'][case][q]
        d.setdefault('plain_ms_rounds', [[] for _ in outs])[i].append(float(re.search(r'^Time: ([\d.]+) ms', block, re.M)[1]))
for case, qs in res['cases'].items():
    for q, d in qs.items():
        d['plain_ms'] = [t for r in d['plain_ms_rounds'] for t in r]
        d['plain_ms_median'] = round(statistics.median(d['plain_ms']), 3)
        d['plain_ms_round_medians'] = [round(statistics.median(r), 3) for r in d['plain_ms_rounds']]
        print(f"{case:12} {q:18} {d['plain_ms_median']:9.3f} ms {d['plain_ms_round_medians']}  exec {d['execution_ms']:9.3f}  buf {d['buffers_hit']:6}  {[(n['node'][:38], n['est_rows'], n['rows'], n.get('removed_by_filter')) for n in d['nodes']]}")
json.dump(res, open(f'{OUT}.json', 'w'), indent=1)
