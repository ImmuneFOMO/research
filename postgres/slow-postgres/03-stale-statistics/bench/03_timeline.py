#!/usr/bin/env python3
# The backfill and autovacuum, sampled every 5 seconds. Run it right after 02_estimates.sql, with
# autovacuum at its defaults. Takes about 10 minutes.
#   1. 60 s baseline.
#   2. t=0: archive every order from before March 2025 (463,418 rows, under the 10% analyze threshold).
#   3. 5 minutes of waiting: autovacuum wakes up every minute and leaves the table alone.
#   4. t=300: 40,000 shipped orders get delivered, which takes the count past the threshold.
#   5. Sample until autovacuum's ANALYZE has run, then 2 more minutes.
# Each sample: the table's counters, the planner's estimate for status = 'archived', the endpoint's
# plan, and the endpoint timed 5 times in one connection (median of the last 4).
# pgbench runs the endpoint for 15 s once while stale and once after the ANALYZE.
import json, os, re, statistics, subprocess, sys, time
from datetime import datetime, timezone

C = sys.argv[1] if len(sys.argv) > 1 else 'sp03-pg'
PSQL = os.environ.get('PSQL', '').split() or ['docker', 'exec', '-i', C, 'psql', '-U', 'postgres']
PGBENCH = os.environ.get('PGBENCH', '').split() or ['docker', 'exec', C, 'pgbench', '-U', 'postgres']
ENDPOINT = "SELECT id, status, amount_cents, created_at FROM orders WHERE customer_id = 648065 AND status = 'archived'"
BACKFILL = "UPDATE orders SET status = 'archived' WHERE created_at < '2025-03-01'"
DELIVER = "UPDATE orders SET status = 'delivered' WHERE id IN (SELECT id FROM orders WHERE status = 'shipped' ORDER BY id LIMIT 40000)"
STEP, BASE, WAIT, AFTER, MAXWAIT = 5, 60, 300, 120, 240
OUT = os.environ.get('OUT', 'timeline')
log = open(f'{OUT}.out', 'w')

def psql(sql):
    out = subprocess.run(PSQL + ['-X', '-v', 'ON_ERROR_STOP=1'], input=sql, capture_output=True, text=True, check=True)
    return out.stdout + out.stderr

def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def record(title, text):
    log.write(f'### {title} at {now()}\n{text}\n')
    log.flush()

SAMPLE = f"""\\pset format unaligned
\\pset tuples_only on
\\echo @@stats
SELECT s.n_mod_since_analyze, s.autoanalyze_count, coalesce(s.last_autoanalyze::text, '-'), c.reltuples::bigint,
       (current_setting('autovacuum_analyze_threshold')::float + current_setting('autovacuum_analyze_scale_factor')::float * c.reltuples)::bigint
FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid WHERE s.relname = 'orders';
\\echo @@estimate
EXPLAIN SELECT * FROM orders WHERE status = 'archived';
\\echo @@plan
EXPLAIN {ENDPOINT};
\\timing on
\\echo @@runs
""" + f'{ENDPOINT};\n' * 5

def sample(t0, phase):
    out = psql(SAMPLE)
    stats = out.split('@@stats\n')[1].split('\n')[0].split('|')
    s = {'t': round(time.time() - t0, 1), 'at': now(), 'phase': phase,
         'n_mod_since_analyze': int(stats[0]), 'autoanalyze_count': int(stats[1]), 'last_autoanalyze': stats[2],
         'reltuples': int(stats[3]), 'threshold': int(stats[4]),
         'archived_estimate': int(re.search(r'rows=(\d+)', out.split('@@estimate')[1]).group(1)),
         'endpoint_plan': re.search(r'(Index Scan using \w+|Bitmap Heap Scan|Seq Scan)', out.split('@@plan')[1]).group(1),
         'endpoint_ms': [float(x) for x in re.findall(r'^Time: ([\d.]+) ms', out.split('@@runs')[1], re.M)]}
    s['endpoint_median_ms'] = round(statistics.median(s['endpoint_ms'][1:]), 3)
    record(f'sample t={s["t"]} {phase}', out)
    return s

def explain(title):
    record(title, psql(f'EXPLAIN (ANALYZE, BUFFERS) {ENDPOINT};\nEXPLAIN (ANALYZE, BUFFERS) {ENDPOINT};'))

def write(sql, title):
    out = psql(f'\\timing on\n{sql};')
    record(title, out)
    return float(re.findall(r'^Time: ([\d.]+) ms', out, re.M)[-1])

def pgbench(title):
    subprocess.run(['docker', 'exec', '-i', C, 'sh', '-c', 'cat > /tmp/endpoint.sql'], input=ENDPOINT + ';\n', text=True, check=True)
    out = subprocess.run(PGBENCH + ['-n', '-c', '4', '-j', '4', '-T', '15', '-f', '/tmp/endpoint.sql', 'postgres'],
                         capture_output=True, text=True, check=True).stdout
    record(title, out)
    return {'tps': float(re.search(r'tps = ([\d.]+) \(without', out).group(1)),
            'latency_ms': float(re.search(r'latency average = ([\d.]+) ms', out).group(1)),
            'transactions': int(re.search(r'number of transactions actually processed: (\d+)', out).group(1))}

res = {'endpoint': ENDPOINT, 'backfill': BACKFILL, 'deliver': DELIVER, 'samples': [], 'events': {}}
explain('endpoint before the backfill')
t0 = time.time() + BASE
while time.time() < t0:
    res['samples'].append(sample(t0, 'baseline'))
    time.sleep(STEP)

res['events']['backfill'] = {'t': round(time.time() - t0, 1), 'at': now(), 'ms': write(BACKFILL, 'backfill')}
print('backfill', res['events']['backfill'], flush=True)
explain('endpoint right after the backfill')
stale_bench = False
while time.time() - t0 < WAIT:
    res['samples'].append(sample(t0, 'stale'))
    if not stale_bench and time.time() - t0 > 150:
        res['events']['pgbench_stale'] = {'t': round(time.time() - t0, 1), **pgbench('pgbench while stale')}
        print('pgbench stale', res['events']['pgbench_stale'], flush=True)
        stale_bench = True
    time.sleep(STEP)

res['events']['deliver'] = {'t': round(time.time() - t0, 1), 'at': now(), 'ms': write(DELIVER, 'deliver 40,000 orders')}
print('deliver', res['events']['deliver'], flush=True)
count0, fresh_at = res['samples'][-1]['autoanalyze_count'], None
while True:
    s = sample(t0, 'waiting' if fresh_at is None else 'fresh')
    if fresh_at is None and s['autoanalyze_count'] > count0:
        fresh_at = time.time()
        s['phase'] = 'fresh'
        res['events']['autoanalyze_seen'] = {'t': s['t'], 'at': s['at'], 'last_autoanalyze': s['last_autoanalyze']}
        print('autoanalyze', res['events']['autoanalyze_seen'], flush=True)
        explain('endpoint after autovacuum analyzed the table')
    res['samples'].append(s)
    if fresh_at is not None and 'pgbench_fresh' not in res['events'] and time.time() - fresh_at > 30:
        res['events']['pgbench_fresh'] = {'t': round(time.time() - t0, 1), **pgbench('pgbench after the ANALYZE')}
        print('pgbench fresh', res['events']['pgbench_fresh'], flush=True)
    if fresh_at is not None and time.time() - fresh_at > AFTER:
        break
    if fresh_at is None and time.time() - t0 > WAIT + MAXWAIT:
        print('no autoanalyze seen', flush=True)
        break
    time.sleep(STEP)

for phase in ('baseline', 'stale', 'fresh'):
    ms = [s['endpoint_median_ms'] for s in res['samples'] if s['phase'] == phase]
    res[f'{phase}_endpoint_ms'] = {'samples': len(ms), 'median': round(statistics.median(ms), 3), 'min': min(ms), 'max': max(ms)}
    print(phase, res[f'{phase}_endpoint_ms'], flush=True)
json.dump(res, open(f'{OUT}.json', 'w'), indent=1)
