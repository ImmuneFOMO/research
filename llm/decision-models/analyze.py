#!/usr/bin/env python3
"""Valid-only analyses. Usage: uv run --with httpx --with matplotlib analyze.py tables.

Overall rows pool items (micro), not task means. Wilson intervals assume independent
items; they do not account for shared trajectories or establish rank differences.
Outputs describe a snapshot: incomplete model runs remain visible, not imputed.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import math
from pathlib import Path
import statistics
import threading

import httpx
import bench

ROOT = Path(__file__).resolve().parent
EXCLUDED = {'anthropic/claude-sonnet-5.5', 'openai/gpt-6.1-terra'}
LETTERS = 'ABCDEFGHIJ'


def read_rows(path):
    """Ignore only an unfinished final record while the benchmark is appending."""
    if not path.exists():
        return []
    raw = path.read_bytes()
    lines = raw.splitlines()
    rows = []
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except (ValueError, UnicodeError):
            if i == len(lines) - 1 and not raw.endswith(b'\n'):
                print(f'Skipping unfinished last record: {path}')
            else:
                raise ValueError(f'{path}:{i + 1}: invalid JSON') from None
    return rows


def valid(row):
    return not row.get('error') and row.get('choice') in row.get('probs', {})


def dedupe(rows):
    chosen = {}
    for row in rows:
        key = (row['task'], row['id'])
        if key not in chosen or not valid(chosen[key]):
            chosen[key] = row
    return list(chosen.values())


def mean(values):
    return statistics.mean(values) if values else None


def pairs(rows):
    return [(r['probs'][r['choice']], int(r['correct'])) for r in rows if valid(r)]


def bins(rows):
    out = [[] for _ in range(10)]
    for p, z in pairs(rows):
        out[min(9, int(p * 10))].append((p, z))
    return out


def stats(rows):
    decisions = dedupe(rows)
    good = [r for r in decisions if valid(r)]
    ps = pairs(good)
    n = len(good)
    wins = sum(z for _, z in ps)
    lo, hi = bench.wilson(wins, n)
    costs = [r.get('cost_usd') for r in rows]
    return dict(n=n, n_attempted_items=len(decisions), saved_invocations=len(rows),
                errors=len(decisions) - n, error_invocations=sum(not valid(r) for r in rows),
                accuracy=wins / n if n else None, ci_low=lo, ci_high=hi,
                brier_top=mean([(p-z)**2 for p, z in ps]),
                ece=sum(abs(sum(p-z for p, z in b)) for b in bins(good))/n if n else None,
                p50_latency_ms=bench.percentile([r['latency_ms'] for r in good
                                               if r.get('latency_ms') is not None], .5),
                cost_per_1k=1000*sum(costs)/len(costs) if costs and all(c is not None for c in costs) else None)


def common_items(by_model):
    sets = [{(r['task'], r['id']) for r in dedupe(rows) if valid(r)}
            for rows in by_model.values()]
    return set.intersection(*sets) if sets else set()


def position(rows, gold):
    rows = [r for r in dedupe(rows) if valid(r)]
    n = len(rows)
    chosen = Counter(r['choice'] for r in rows)
    truth = Counter(gold[(r['task'], r['id'])]['answer'] for r in rows)
    out = dict(n=n)
    for letter in LETTERS:
        out['chosen_' + letter] = chosen[letter]/n if n else None
        out['gold_' + letter] = truth[letter]/n if n else None
    worst = max(LETTERS, key=lambda k: abs(chosen[k]-truth[k])) if n else None
    gap = abs(chosen[worst]-truth[worst])/n if n else None
    out.update(max_gap=gap, max_gap_letter=worst, flag_gt_5pp=gap > .05 if n else False)
    for name, want_a in [('gold_A', True), ('gold_later', False)]:
        subset = [r for r in rows if (gold[(r['task'], r['id'])]['answer'] == 'A') == want_a]
        out[name + '_n'] = len(subset)
        out[name + '_accuracy'] = mean([int(r['correct']) for r in subset])
    return out


def write_table(name, rows, note='', markdown=True):
    directory = ROOT / 'article/tables'
    directory.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (directory / (name + '.csv')).open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    if markdown:
        def fmt(v):
            return 'NA' if v is None else f'{v:.5f}' if isinstance(v, float) else str(v)
        lines = [note, '', '| ' + ' | '.join(fields) + ' |',
                 '| ' + ' | '.join('---' for _ in fields) + ' |']
        lines += ['| ' + ' | '.join(fmt(r.get(k)).replace('|', '\\|') for k in fields) + ' |' for r in rows]
        (directory / (name + '.md')).write_text('\n'.join(lines) + '\n')


def reliability(all_rows, split):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from chart import short_name
    visible = bench.prefer_direct([m for m in all_rows if all_rows[m]])
    ranked = sorted((m for m in visible if bench.backend_kind(bench.MODELS[m]) != 'chat' and pairs(all_rows[m])),
                    key=lambda m: stats(all_rows[m])['accuracy'], reverse=True)[:6]
    selected = ranked + [m for m in visible if bench.backend_kind(bench.MODELS[m]) == 'chat']
    if not selected:
        return
    fig, axes = plt.subplots(math.ceil(len(selected)/3), 3, figsize=(16, 3.7*math.ceil(len(selected)/3)),
                             squeeze=False, constrained_layout=True)
    for ax, model in zip(axes.flat, selected):
        buckets = [b for b in bins(dedupe(all_rows[model])) if b]
        x = [mean([p for p, _ in b]) for b in buckets]
        y = [mean([z for _, z in b]) for b in buckets]
        intervals = [bench.wilson(sum(z for _, z in b), len(b)) for b in buckets]
        ax.plot([0, 1], [0, 1], '--', color='gray', linewidth=1)
        ax.errorbar(x, y, yerr=[[max(0, v-lo) for v, (lo, hi) in zip(y, intervals)],
                               [max(0, hi-v) for v, (lo, hi) in zip(y, intervals)]],
                    fmt='o-', capsize=3)
        for px, py, bucket in zip(x, y, buckets):
            ax.annotate(str(len(bucket)), (px, py), xytext=(4, 6), textcoords='offset points', fontsize=8)
        ax.set(xlim=(-.03, 1.03), ylim=(-.03, 1.09), xlabel='Chosen probability', ylabel='Accuracy',
               title=short_name(model) + f'\nn={sum(map(len, buckets))}')
        ax.grid(alpha=.15)
    for ax in list(axes.flat)[len(selected):]:
        ax.set_visible(False)
    fig.suptitle(f'{split}: pooled reliability — 10 bins; labels = counts; bars = Wilson 95%')
    directory = ROOT / 'article/charts'
    directory.mkdir(parents=True, exist_ok=True)
    fig.savefig(directory / 'reliability.png', dpi=100)
    plt.close(fig)


def load(split):
    gold = {(task, r['id']): r for task in bench.TASKS
            for r in read_rows(ROOT / 'data' / f'{task}.{split}.jsonl')}
    all_rows = {}
    for model in bench.MODELS:
        if "~" in model:
            continue
        rows = [r for task in bench.TASKS for r in read_rows(bench.result_path(ROOT/'results', model, task, split))
                if not r.get('warmup')]
        # Ground truth is authoritative; stale correctness fields never determine scores.
        for r in rows:
            key = (r['task'], r['id'])
            if key not in gold:
                raise ValueError(f'{model}: result item absent from {split} data: {key}')
            r['correct'] = r.get('choice') == gold[key]['answer']
        all_rows[model] = rows
    return gold, all_rows


def tables(split):
    gold, all_rows = load(split)
    per_task, bias, selective, paired = [], [], [], []
    for model, rows in all_rows.items():
        backend = bench.MODELS[model]
        for task in (*bench.TASKS, 'overall'):
            subset = rows if task == 'overall' else [r for r in rows if r['task'] == task]
            label = dict(split=split, model=model, kind='LLM' if bench.backend_kind(backend) == 'chat' else 'decision', task=task)
            per_task.append(dict(label, **stats(subset)))
            bias.append(dict(label, **position(subset, gold)))
            ps = pairs(dedupe(subset))
            for threshold in (.5, .7, .8, .9, .95):
                accepted = [z for p, z in ps if p >= threshold]
                attempted = len(dedupe(subset))
                lo, hi = bench.wilson(sum(accepted), len(accepted))
                selective.append(dict(label, threshold=threshold, n_valid=len(ps), accepted_n=len(accepted),
                                      coverage=len(accepted)/len(ps) if ps else None,
                                      operational_coverage=len(accepted)/attempted if attempted else None,
                                      accuracy=mean(accepted), ci_low=lo, ci_high=hi))
    for variant in ('all_models', 'excluding_200_item_baselines'):
        models = {m: rows for m, rows in all_rows.items() if variant == 'all_models' or m not in EXCLUDED}
        for task in (*bench.TASKS, 'overall'):
            subsets = {m: rows if task == 'overall' else [r for r in rows if r['task'] == task]
                       for m, rows in models.items()}
            common = common_items(subsets)
            for m, rows in subsets.items():
                matched = [r for r in dedupe(rows) if (r['task'], r['id']) in common and valid(r)]
                s = stats(matched)
                paired.append(dict(split=split, variant=variant, model=m, task=task, n_common=len(common),
                                   accuracy=s['accuracy'], ci_low=s['ci_low'], ci_high=s['ci_high']))
    note = (f'Split: {split}. Snapshot {bench.now()}. Accuracy/calibration/latency are valid-only. '
            'n = valid unique items; errors = unresolved unique items; error_invocations includes recovered failures. '
            'Overall pools items, not task means; Wilson intervals ignore clustering. '
            'Cost/1k includes every saved invocation (including failures/retries), excludes warmups. '
            'Missing data are not errors. Paired sets include every named model, even if empty. '
            'Selective coverage denominator is valid items; operational_coverage includes failures. '
            'Position gaps are descriptive, not a causal test of option-order bias.')
    for name, rows in [('per_task', per_task), ('paired', paired), ('position_bias', bias), ('selective', selective)]:
        write_table(name, rows, note, markdown=name != 'selective')
    reliability(all_rows, split)
    print(f'{split}: tables and reliability.png written; {sum(len(v) for v in all_rows.values())} saved invocations')


def determinism(models, items):
    output = []
    for model in models:
        rows = read_rows(ROOT/'results/repeat'/f'{model}.jsonl')
        grouped = {(i['task'], i['id']): {} for i in items}
        for r in rows:
            key = (r['task'], r['id'])
            if key in grouped:
                grouped[key].setdefault(r['repeat'], r)
        complete = [list(g.values()) for g in grouped.values() if len(g) == 3 and all(valid(r) for r in g.values())]
        identical = sum(len({r['choice'] for r in group}) == 1 for group in complete)
        deltas = [max(r['probs'][r['choice']] for r in group)-min(r['probs'][r['choice']] for r in group)
                  for group in complete]
        output.append(dict(model=model, items_expected=len(items), complete_valid_items=len(complete),
                           recorded_runs=sum(map(len, grouped.values())), expected_runs=3*len(items),
                           identical_choice_pct=100*identical/len(complete) if complete else None,
                           mean_max_delta_p_top=mean(deltas), errors=sum(not valid(r) for r in rows),
                           cost_usd=sum(r.get('cost_usd') or 0 for r in rows)))
    write_table('determinism', output, 'Three repeats/item; identical-choice percentage uses complete valid triplets only. '
                'Delta = max minus min chosen probability (each run’s own argmax). Errors are recorded, not retried on resume.')
    return output


def repeat():
    models = {m: b for m, b in bench.MODELS.items() if m not in EXCLUDED and "~" not in m}
    items = [i for t in bench.TASKS for i in read_rows(ROOT/'data'/f'{t}.dev.jsonl')[:5]]
    assert len(items) == 20
    directory = ROOT/'results/repeat'
    directory.mkdir(parents=True, exist_ok=True)
    # Never ask bench.prices() to create a file in the actively written results tree.
    catalog = json.loads((ROOT/'results/prices.json').read_text())['models']
    services = {m: b['keychain'] if isinstance(b, dict) else 'openrouter-key' for m, b in models.items()}
    secrets = {s: bench.api_key(s) for s in set(services.values())}
    for m, b in models.items():
        if isinstance(b, dict):
            catalog[m] = bench.direct_info(b)
    lock = threading.Lock()
    state = {'cost': sum(r.get('cost_usd') or 0 for m in models for r in read_rows(directory/f'{m}.jsonl')),
             'stop': False}
    def worker(model, backend):
        path = directory/f'{model}.jsonl'
        existing = read_rows(path)
        done = {(r['task'], r['id'], r['repeat']) for r in existing}
        key = secrets[services[model]]
        invocation_cost = [0.0]
        def request_hook(request):
            with lock:
                if state['stop'] or state['cost'] >= .30:
                    raise RuntimeError('Repeat cost limit reached')
        def response_hook(response):
            response.read()
            try:
                data = response.json()
            except ValueError:
                data = {}
            _, _, cost, _ = bench.usage_cost(data, catalog[model])
            with lock:
                if cost is not None:
                    state['cost'] += cost
                    invocation_cost[0] += cost
                if state['cost'] > .30:
                    state['stop'] = True
                # Stop on unknown billed usage as well; no invisible spend continuation.
                if cost is None and not response.is_error:
                    state['stop'] = True
        with httpx.Client(base_url=backend['base_url'] if isinstance(backend, dict) else bench.BASE,
                          timeout=bench.TIMEOUT, headers=bench.request_headers(backend, key),
                          event_hooks={'request': [request_hook], 'response': [response_hook]}) as client:
            for item in items:
                for run in range(3):
                    if (item['task'], item['id'], run) in done:
                        continue
                    with lock:
                        if state['stop'] or state['cost'] >= .30:
                            return
                    try:
                        invocation_cost[0] = 0.0
                        row = bench.decide(client, model, backend, item, catalog[model], secret=key)
                    except RuntimeError:
                        # A guard can interrupt a retry after a billed malformed response.
                        bench.append(path, dict(id=item['id'], task=item['task'], model=model,
                                                repeat=run, choice=None, probs={}, correct=False,
                                                error='repeat_budget_guard', cost_usd=invocation_cost[0]))
                        return
                    row['repeat'] = run
                    bench.append(path, row)
        print(f'{model}: repeat complete', flush=True)
    with ThreadPoolExecutor(max_workers=len(models)) as pool:
        jobs = [pool.submit(worker, m, b) for m, b in models.items()]
        for job in jobs:
            job.result()
    report = determinism(models, items)
    for row in report:
        print(json.dumps(row))
    print(f'Recorded repeat cost: ${state["cost"]:.6f}')
    if state['stop'] or any(r['recorded_runs'] != r['expected_runs'] for r in report):
        raise SystemExit('Repeat stopped: cost/unknown-usage guard or incomplete run. See determinism table.')


def fastmode_stats(std, fast, full):
    common = common_items({'std': std, 'fast': fast})
    out = {'n_pairs': len(common)}
    for name, rows in (('std', std), ('fast', fast)):
        matched = [r for r in dedupe(rows) if valid(r) and (r['task'], r['id']) in common]
        summary = stats(matched)
        for field in ('p50_latency_ms', 'cost_per_1k', 'accuracy'):
            out[name + '_' + field] = summary[field]
        out[name + '_p95_latency_ms'] = bench.percentile([r['latency_ms'] for r in matched
                                                        if r.get('latency_ms') is not None], .95)
        for field in ('provider', 'service_tier'):
            out[name + '_' + field + '_counts'] = json.dumps(dict(sorted(Counter(
                str(r.get(field) or 'unknown') for r in matched).items())))
    for field in ('p50_latency_ms', 'p95_latency_ms', 'cost_per_1k'):
        std_value, fast_value = out['std_' + field], out['fast_' + field]
        out[field + '_ratio'] = fast_value / std_value if std_value and fast_value is not None else None
    full_stats = stats(full)
    out['full_n'] = full_stats['n']
    for field in ('p50_latency_ms', 'cost_per_1k'):
        value, ratio = full_stats[field], out[field + '_ratio']
        out['full_' + field] = value
        out['extrapolated_' + field] = value * ratio if value is not None and ratio is not None else None
    out['extrapolated_accuracy'] = full_stats['accuracy']
    return out


def fastmode(split):
    gold = {(task, r['id']): r['answer'] for task in bench.TASKS
            for r in read_rows(ROOT / 'data' / f'{task}.{split}.jsonl')}
    def load(model):
        rows = [r for task in bench.TASKS
                for r in read_rows(bench.result_path(ROOT / 'results', model, task, split))
                if not r.get('warmup')]
        for r in rows:
            r['correct'] = r.get('choice') == gold[(r['task'], r['id'])]
        return rows
    output = []
    for model in bench.FAST_BASES:
        std, fast, full = load(model + '~std'), load(model + '~fast'), load(model)
        if std or fast:
            output.append(dict(split=split, model=model, **fastmode_stats(std, fast, full)))
    write_table('fastmode', output,
                f'Split: {split}. Ratios are fast/standard on common valid task/item IDs; '
                'first valid invocation per item, warmups excluded. Unknown provider/tier is not proof of routing. '
                'Extrapolations multiply full-run pooled p50 and cost/1k by sample ratios; '
                'accuracy is full-run valid accuracy, not a measured fast full run.')
    print(f'{split}: fastmode.csv/md written ({len(output)} base models)')
    return output


def ranked(ps):
    """(p, correct) pairs as tie groups, most confident first: [(p, n, n_correct)]."""
    groups = {}
    for p, z in ps:
        n, k = groups.get(p, (0, 0))
        groups[p] = (n + 1, k + z)
    return [(p, *groups[p]) for p in sorted(groups, reverse=True)]


def top_accuracy(ps, k):
    """Accuracy of the k most confident answers; a tie group cut at k counts at its mean accuracy."""
    kept = right = 0
    for _, n, z in ranked(ps):
        take = min(n, k - kept)
        kept, right = kept + take, right + z * take / n
        if kept == k:
            break
    return right / k


def aurc(ps):
    """Area under the risk-coverage curve: mean error rate of the top-k answers over every k."""
    kept = err = total = 0
    for _, n, z in ranked(ps):
        for j in range(1, n + 1):
            total += (err + (n - z) * j / n) / (kept + j)
        kept, err = kept + n, err + n - z
    return total / len(ps)


COVERAGE_MODELS = ['subq/subq-snap-1.2', 'baseten/bison-1', 'liquid/d1.2-ultra',
                   'openai/gpt-6.1-terra', 'anthropic-direct/claude-sonnet-5.5']


def coverage(split):
    """Equal-coverage comparison on the items every model answered (the paired all_models set)."""
    _, all_rows = load(split)
    common = common_items(all_rows)
    out, curve = [], []
    for model, rows in all_rows.items():
        ps = [(r['probs'][r['choice']], int(r['correct'])) for r in dedupe(rows)
              if valid(r) and (r['task'], r['id']) in common]
        n, right = len(ps), sum(z for _, z in ps)
        row = dict(split=split, model=model, kind='LLM' if bench.backend_kind(bench.MODELS[model]) == 'chat' else 'decision', n=n)
        for c in (50, 70, 80, 90, 100):
            k = round(n * c / 100)
            row[f'acc_at_{c}'] = top_accuracy(ps, k)
            row[f'lost_right_at_{c}'] = (right - top_accuracy(ps, k) * k) / n
        row['aurc'] = aurc(ps)
        kept = [z for p, z in ps if p >= .9]
        dropped = [z for p, z in ps if p < .9]
        row.update(coverage_p90=len(kept) / n, acc_p90=mean(kept), right_of_all_p90=sum(kept) / n,
                   wrong_of_all_p90=(len(kept) - sum(kept)) / n, dropped_p90=len(dropped),
                   dropped_right_p90=sum(dropped), dropped_acc_p90=mean(dropped))
        out.append(row)
        curve += [dict(split=split, model=model, coverage=c / 100, accuracy=top_accuracy(ps, round(n * c / 100)))
                  for c in range(20, 101, 2)]
    write_table('coverage_curve', curve, markdown=False)
    write_table('coverage', out, f'Split: {split}. Snapshot {bench.now()}. Same {len(common)} items for every model '
                '(the all_models overall set in paired.md). acc_at_N: accuracy of each model\'s own N% most confident '
                'answers, ranked by the probability of the chosen option; a tie group cut at the boundary counts at its '
                'mean accuracy. lost_right_at_N: correct answers outside that N%, as a share of all items. aurc: mean '
                'error rate of the top-k answers over every k, lower is better. *_p90: answers with p >= 0.9; '
                'right/wrong_of_all are shares of all items; dropped_acc_p90 is accuracy among the answers below 0.9.')
    print(f'{split}: coverage table written on {len(common)} shared items')


def selftest():
    lo, hi = bench.wilson(0, 1)
    assert math.isclose(lo, 0, abs_tol=1e-15) and math.isclose(hi, .7934506856227626)
    assert bench.wilson(0, 0) == (None, None)
    lo, hi = bench.wilson(50, 100)
    assert math.isclose(lo, .4038315303659956) and math.isclose(hi, .5961684696340044)
    def row(i, choice='A', error=None, task='t'):
        return dict(task=task, id=i, choice=choice, probs={'A': .8, 'B': .2}, correct=i == 1,
                    error=error, latency_ms=10, cost_usd=.001)
    a = [row(1), row(2), row(3, error='bad'), row(1, error='late')]
    b = [row(1), row(3), row(4), row(2, error='bad')]
    assert common_items({'a': a, 'b': b}) == {('t', 1)}
    assert common_items({'a': a, 'b': []}) == set()
    gold = {('t', i): {'answer': 'A' if i == 1 else 'B'} for i in range(1, 4)}
    p = position(a, gold)
    assert p['chosen_A'] == 1 and p['gold_A'] == .5 and p['max_gap'] == .5
    assert p['gold_A_accuracy'] == 1 and p['gold_later_accuracy'] == 0 and p['flag_gt_5pp']
    assert stats(a)['errors'] == 1 and stats(a)['n'] == 2
    assert math.isclose(stats(a)['brier_top'], .34)
    assert bins([dict(row(1), probs={'A': 1., 'B': 0.})])[-1] == [(1., 1)]
    assert position([], {})['max_gap'] is None
    std = [dict(row(1), latency_ms=100, cost_usd=.001),
           dict(row(2), latency_ms=300, cost_usd=.003), row(3, error='bad'), row(9)]
    fast = [dict(row(1), latency_ms=50, cost_usd=.002, provider='openai/fast', service_tier='priority'),
            dict(row(2), latency_ms=150, cost_usd=.006), row(3), row(8)]
    full = [dict(row(1), latency_ms=400, cost_usd=.01),
            dict(row(2), latency_ms=800, cost_usd=.03)]
    result = fastmode_stats(std + [dict(row(1), error='late')], fast, full)
    assert result['n_pairs'] == 2 and result['std_p50_latency_ms'] == 200
    assert result['std_p95_latency_ms'] == 290 and result['fast_p95_latency_ms'] == 145
    assert result['p50_latency_ms_ratio'] == result['p95_latency_ms_ratio'] == .5
    assert result['std_cost_per_1k'] == 2 and result['fast_cost_per_1k'] == 4
    assert result['cost_per_1k_ratio'] == 2 and result['extrapolated_cost_per_1k'] == 40
    assert result['extrapolated_p50_latency_ms'] == 300 and result['extrapolated_accuracy'] == .5
    assert result['std_accuracy'] == result['fast_accuracy'] == .5
    assert json.loads(result['fast_service_tier_counts']) == {'priority': 1, 'unknown': 1}
    empty = fastmode_stats([], fast, [])
    assert empty['n_pairs'] == 0 and empty['extrapolated_p50_latency_ms'] is None
    ps = [(.9, 1), (.9, 0), (.5, 1), (1.0, 1)]
    assert top_accuracy(ps, 1) == 1 and top_accuracy(ps, 2) == .75 and top_accuracy(ps, 4) == .75
    assert abs(aurc([(1, 1), (.5, 0)]) - .25) < 1e-12 and aurc([(.5, 1), (.5, 0)]) == .5
    print('selftest: passed (Wilson, paired intersection, deduplication, position bias, calibration)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    tab = commands.add_parser('tables')
    tab.add_argument('--split', choices=('dev', 'test'), default='test')
    fast = commands.add_parser('fastmode')
    fast.add_argument('--split', choices=('dev', 'test'), default='test')
    commands.add_parser('repeat')
    cv = commands.add_parser('coverage')
    cv.add_argument('--split', choices=('dev', 'test'), default='test')
    commands.add_parser('selftest')
    args = parser.parse_args()
    if args.command == 'tables':
        tables(args.split)
    elif args.command == 'fastmode':
        fastmode(args.split)
    elif args.command == 'coverage':
        coverage(args.split)
    elif args.command == 'repeat':
        repeat()
    else:
        selftest()
