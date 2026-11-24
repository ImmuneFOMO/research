#!/usr/bin/env python3
# Pools the timed runs of every bench.py round in rounds/bench-pgNN-rK.json into bench-pgNN.json, so a slow
# moment on a busy laptop moves a median less. Plans, buffers and costs come from round 1; it warns if any round differs.
import glob, json, statistics, sys
for v in sys.argv[1:] or ['17', '18']:
    files = sorted(glob.glob(f'rounds/bench-pg{v}-r*.json'))
    res = json.load(open(files[0]))
    res['rounds'] = [f.split('/')[-1] for f in files]
    for f in files[1:]:
        for case, qs in json.load(open(f))['cases'].items():
            for q, d in qs.items():
                r1 = res['cases'][case][q]
                if (r1['buffers_hit'], [n['node'] for n in r1['nodes']]) != (d['buffers_hit'], [n['node'] for n in d['nodes']]):
                    print(f"{f}: {case} {q} plan or buffers differ from round 1 ({d['buffers_hit']} vs {r1['buffers_hit']})")
                r1['plain_ms'] += d['plain_ms']
    for case, qs in res['cases'].items():
        for q, d in qs.items():
            d['plain_ms_median'] = round(statistics.median(d['plain_ms']), 3)
            print(f"pg{v} {case:20} {q:15} {d['plain_ms_median']:9.3f} ms over {len(d['plain_ms'])} runs  buf {d['buffers_hit']:6}  searches={d['index_searches']}")
    json.dump(res, open(f'bench-pg{v}.json', 'w'), indent=1)
