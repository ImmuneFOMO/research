#!/usr/bin/env python3
"""Headline benchmark charts. Run: uv run --with matplotlib chart.py [--split dev|test]."""
import argparse
import csv
import math
from datetime import date
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patheffects
from matplotlib.lines import Line2D
from matplotlib.path import Path as PlotPath
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.ticker import FuncFormatter, MaxNLocator, NullLocator
from matplotlib.transforms import Bbox

ROOT = Path(__file__).resolve().parent
CHAT = {'google/gemini-3.1-flash-lite', 'openai/gpt-6-luna',
        'anthropic/claude-haiku-5.5', 'deepseek/deepseek-v4.1-flash',
        'anthropic/claude-sonnet-5.5', 'openai/gpt-6.1-terra',
        'anthropic-direct/claude-haiku-5.5', 'anthropic-direct/claude-sonnet-5.5'}
VENDORS = {
    'baseten': 'Baseten', 'liquid': 'Liquid AI', 'liquid-direct': 'Liquid AI',
    'perplexity': 'Perplexity', 'subq': 'Subquadratic', 'nace-ai': 'Nace.AI',
    'microsoft': 'Microsoft', 'google': 'Google', 'typesafe': 'TypeSafe',
    'cloudflare': 'Cloudflare', 'openai': 'OpenAI', 'anthropic': 'Anthropic',
    'deepseek': 'DeepSeek', 'celeris': 'Celeris', 'anthropic-direct': 'Anthropic',
}
MARKER_PX = 50  # Includes the ring/frame and collision clearance at the export DPI.
NAMES = {
    'pplx-decider-v1.3:free': 'Decider v1.3',
    'pplx-decider-flash-v1.3:free': 'Decider Flash',
    'subq-snap-1.2': 'SubQ Snap 1.2',
    'microsoft-decision-1.1': 'Microsoft Decision',
    'gemini-decision-1': 'Gemini Decision',
    'gemini-3.1-flash-lite': 'Gemini Flash Lite',
    'gpt-6-luna': 'GPT-6 Luna',
    'gpt-6-luna-decisions': 'GPT-6 Luna (decisions)',
    'claude-haiku-5.5': 'Haiku 5.5',
    'claude-sonnet-5.5': 'Sonnet 5.5',
    'gpt-6.1-terra': 'GPT-6.1 Terra',
    'celeris-1.1-decision': 'Celeris 1.1',
    'deepseek-v4.1-flash': 'DeepSeek Flash',
    'drex-max': 'Drex Max', 'clef': 'Clef', 'jev-1.14': 'Jev 1.14',
}


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def read_rows(split):
    path = ROOT / 'results' / f'summary-{split}.csv'
    if not path.exists():
        return []
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def short_name(model):
    vendor, _, name = model.partition('/')
    name = name or vendor
    return NAMES.get(name, name) + (' (direct)' if vendor.endswith('-direct') else '')


def draw_logos(ax, points, models, faded=None):
    """Draw every logo at its measured coordinates; only labels may move."""
    fig = ax.figure
    fig.canvas.draw()
    anchors = ax.transData.transform(points)
    for index, (xy, model) in enumerate(zip(points, models)):
        alpha = .45 if faded and faded[index] else 1
        vendor = model.partition('/')[0]
        path = ROOT / 'assets' / 'logos' / f"{vendor.removesuffix('-direct')}.png"
        if vendor in VENDORS and path.exists():
            logo = plt.imread(path)
            # OffsetImage sizes are points, keeping PNG and SVG geometry identical.
            image = OffsetImage(logo, zoom=(32 * 72 / fig.dpi) / logo.shape[1])
            chat = model in CHAT
            badge = AnnotationBbox(image, xy, frameon=True, pad=0,
                                   bboxprops=dict(boxstyle='square,pad=0.3' if chat else 'circle,pad=0.35',
                                                  facecolor='white', edgecolor='#454545' if chat else '#87908d',
                                                  linewidth=2 if chat else .8),
                                   zorder=5, annotation_clip=False)
            badge.patch.set_alpha(alpha)
            image.image.set_alpha(alpha)
            ax.add_artist(badge)
        else:
            ax.scatter(*xy, s=70, color='#888888', edgecolors='white', alpha=alpha, zorder=5)
    return anchors


def repel_labels(ax, points, names, anchors, avoid_crossings=False, preferred_offsets=None):
    """Place text in display pixels, repel padded boxes and every marker, then add leaders."""
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    texts = [ax.text(x, y, name, fontsize=10.3, color='#161616', ha='center', va='center',
                     zorder=6, path_effects=[patheffects.withStroke(linewidth=4, foreground='white')])
             for (x, y), name in zip(points, names)]
    sizes = np.array([(t.get_window_extent(renderer).width + 16,
                       t.get_window_extent(renderer).height + 12) for t in texts])
    targets = anchors + np.array([0., 43.])
    for i, name in enumerate(names):
        if name in (preferred_offsets or {}):
            targets[i] = anchors[i] + preferred_offsets[name]
    positions = targets.copy()
    bounds = ax.get_window_extent().padded(-12)
    # Coincident anchors get deterministic, separate starting directions.
    for i in range(len(positions)):
        positions[i, 0] += (i % 3 - 1) * 12
    for iteration in range(1600):
        force = (targets - positions) * 0.008
        collisions = 0
        for i in range(len(positions)):
            for j in range(i):
                delta = positions[i] - positions[j]
                overlap = (sizes[i] + sizes[j]) / 2 - abs(delta)
                if min(overlap) > 0:
                    dim = int(np.argmin(overlap))
                    push = (overlap[dim] + 1) * (1 if delta[dim] >= 0 else -1) * .55
                    force[i, dim] += push
                    force[j, dim] -= push
                    collisions += 1
            for anchor in anchors:
                delta = positions[i] - anchor
                overlap = sizes[i] / 2 + MARKER_PX / 2 + 3 - abs(delta)
                if min(overlap) > 0:
                    dim = int(np.argmin(overlap))
                    force[i, dim] += (overlap[dim] + 1) * (1 if delta[dim] >= 0 else -1) * .7
                    collisions += 1
        positions += np.clip(force, -8, 8)
        positions = np.maximum(bounds.p0 + sizes / 2, np.minimum(bounds.p1 - sizes / 2, positions))
        if collisions == 0:
            break
    # Resolve any residual conflicts by searching the nearest free label slot.
    placed, leaders = [], []
    marker_boxes = [Bbox.from_bounds(x - MARKER_PX / 2, y - MARKER_PX / 2,
                                           MARKER_PX, MARKER_PX) for x, y in anchors]
    order = sorted(range(len(texts)), key=lambda i: -sizes[i, 0])
    if avoid_crossings:
        # Crowded logos need first choice of the few unobstructed directions.
        order.sort(key=lambda i: sum(sorted(np.linalg.norm(anchors - anchors[i], axis=1))[1:4]))
    # Retry a fixed sequence of orders if an early label blocks a later leader.
    rng = np.random.default_rng(7)
    for attempt in range(100 if avoid_crossings else 1):
        placed, leaders = [], []
        for i in order:
            candidates = [targets[i], positions[i]]
            for radius in range(28, 750, 14):
                for angle in np.linspace(0, 2 * np.pi, max(12, radius // 5), endpoint=False):
                    candidates.append(anchors[i] + radius * np.array([np.cos(angle), np.sin(angle)]))
            for position in candidates:
                box = Bbox.from_bounds(*(position - sizes[i] / 2), *sizes[i])
                leader = PlotPath([anchors[i], position])
                if (bounds.contains(*box.p0) and bounds.contains(*box.p1)
                        and not any(box.overlaps(other) for other in placed + marker_boxes)
                        and (not avoid_crossings or (
                            not any(leader.intersects_bbox(other) for other in
                                    placed + marker_boxes[:i] + marker_boxes[i + 1:])
                            and not any(other.intersects_bbox(box) or leader.intersects_path(other)
                                        for other in leaders)))):
                    positions[i] = position
                    placed.append(box)
                    leaders.append(leader)
                    break
            else:
                break
        else:
            break
        rng.shuffle(order)
    else:
        raise RuntimeError("Labels do not fit; enlarge the plot or shorten names.")
    inverse = ax.transData.inverted()
    for text, anchor, position in zip(texts, anchors, positions):
        if '\nfast tier: no speedup' in text.get_text():
            text.set_text(text.get_text().split('\n')[0])
            text.set_position(inverse.transform(position + [0, 10]))
            ax.text(*inverse.transform(position + [0, -12]), 'fast tier: no speedup',
                    fontsize=8, color='#777777', ha='center', va='center', zorder=6,
                    path_effects=[patheffects.withStroke(linewidth=4, foreground='white')])
        else:
            text.set_position(inverse.transform(position))
        if np.linalg.norm(position - anchor) > 36:
            ax.annotate('', xy=inverse.transform(anchor), xytext=inverse.transform(position),
                        arrowprops=dict(arrowstyle='-', color='#999999', lw=.6,
                                        shrinkA=10, shrinkB=14), zorder=3)
    # Padded placements guarantee label separation and clearance from every point.
    assert not any(a.overlaps(b) for i, a in enumerate(placed) for b in placed[:i])
    assert not any(a.overlaps(b) for a in placed for b in marker_boxes)
    if avoid_crossings:
        assert not any(a.intersects_path(b) for i, a in enumerate(leaders) for b in leaders[:i])
        assert not any(line.intersects_bbox(box) for i, line in enumerate(leaders)
                       for j, box in enumerate(placed) if i != j)


def draw(rows, all_rows, split, kind, handle):
    replaced = {r['model'].replace('anthropic-direct/', 'anthropic/', 1)
                for r in rows if r['model'].startswith('anthropic-direct/')}
    rows = [r for r in rows if r['model'] not in replaced]
    cost = kind == 'cost'
    key = 'cost_per_1k' if cost else 'p50_latency_ms'
    selected = [r for r in rows if number(r.get(key)) is not None
                and (number(r.get(key)) >= 0 if cost else number(r.get(key)) > 0)
                and (not cost or r['model'] != 'liquid-direct/d1.2-ultra')]
    selected = [r for r in selected if '~' not in r['model']]
    fast_path = ROOT / 'tables/fastmode.csv'
    fast_rows = {}
    if fast_path.exists():
        with fast_path.open(newline='') as stream:
            fast_rows = {r['model']: r for r in csv.DictReader(stream) if r.get('split') == split}
    originals = list(selected)
    for row in originals:
        value = number(fast_rows.get(row['model'], {}).get('extrapolated_' + key))
        if value is not None and value > 0:
            if not cost and abs(value / number(row[key]) - 1) < .05:
                row['no_speedup'] = True
                continue
            selected.append(dict(row, **{key: value}, fast=True))
    if not selected:
        raise ValueError(f'No models with valid {key} in {split}')
    raw_x = np.array([number(r[key]) for r in selected])
    y = np.array([number(r['valid_accuracy']) * 100 for r in selected])
    # A log-price coordinate with an explicitly separate, non-logarithmic free category.
    positive = raw_x[raw_x > 0]
    if cost:
        low = math.floor(math.log10(min(positive))) if len(positive) else -2
        high = math.ceil(math.log10(max(positive))) if len(positive) else -1
        free_x = low - .7
        x = np.array([math.log10(v) if v > 0 else free_x for v in raw_x])
        xlim = (free_x - .35, max(high, low + 1) + .25)
        ticks = [free_x] + list(range(low, max(high, low + 1) + 1))
        labels = ['free'] + [f'${10 ** v:g}' for v in ticks[1:]]
    else:
        x = raw_x
        xlim = (min(x) / 1.22, max(2000, max(x) * 1.18))
    yspan = max(float(np.ptp(y)), 8)
    ylim = (max(0, min(y) - yspan * .20), min(100, max(y) + yspan * .22))
    mid_x, mid_y = median(x), median(y)
    fig, ax = plt.subplots(figsize=(12, 10), dpi=150)
    fig.subplots_adjust(left=.09, right=.94, bottom=.21, top=.81)
    fig.patch.set_facecolor('white')
    if not cost:
        ax.set_xscale('log')
    ax.set(xlim=xlim, ylim=ylim)
    # Regular halftone dots grow toward the bottom right, matching the reference's texture.
    gx, gy = np.meshgrid(np.linspace(0, 1, 220), np.linspace(0, 1, 135))
    danger = gx * (.30 + .70 * (1 - gy))
    ax.scatter(gx.ravel(), gy.ravel(), s=(danger.ravel() ** 1.3) * 3.8,
               c='#d63e37', alpha=.72, linewidths=0, transform=ax.transAxes, zorder=0, rasterized=True)
    for spine in ax.spines.values():
        spine.set_visible(False)
    arrows = dict(arrowstyle='<->', color='#555555', linewidth=1.1, mutation_scale=13)
    ax.annotate('', xy=(xlim[1], mid_y), xytext=(xlim[0], mid_y), arrowprops=arrows, zorder=2)
    ax.annotate('', xy=(mid_x, ylim[1]), xytext=(mid_x, ylim[0]), arrowprops=arrows, zorder=2)
    ax.tick_params(axis='both', colors='#888888', labelsize=9, length=0, pad=10)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6, integer=True))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:g}%'))
    if cost:
        ax.set_xticks(ticks, labels)
        if np.any(raw_x == 0):
            ax.axvline((free_x + low) / 2, color='#dddddd', ls=(0, (2, 4)), lw=.7, zorder=1)
    else:
        ax.set_xticks([v for v in [100, 150, 200, 300, 500, 1000, 2000, 3000, 5000]
                       if xlim[0] <= v <= xlim[1]])
        ax.xaxis.set_minor_locator(NullLocator())
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:,.0f}'))
    points = np.column_stack((x, y))
    faded = [r.get('fast', False) for r in selected]
    logo_positions = draw_logos(ax, points, [r['model'] for r in selected], faded)
    for index, row in enumerate(selected):
        if row.get('fast'):
            origin = next(i for i, r in enumerate(originals) if r['model'] == row['model'])
            ax.annotate('', xy=points[index], xytext=points[origin],
                        arrowprops=dict(arrowstyle='->', linestyle='--', color='#888888',
                                        lw=.8, shrinkA=10, shrinkB=10), zorder=3)
    names = ['fast' if r.get('fast') else short_name(r['model']) +
             ('\nfast tier: no speedup' if r.get('no_speedup') else '') for r in selected]
    repel_labels(ax, points, names, logo_positions, avoid_crossings=not cost,
                 preferred_offsets={'Haiku 5.5 (direct)': (140, 0),
                                    'DeepSeek Flash': (130, -5)} if cost else None)
    for text in ax.texts:
        if text.get_text() == 'fast':
            text.set_fontsize(8)
            text.set_color('#777777')
    fig.text(.07, .954, 'How cooked is your\ndecision model?', fontsize=26,
             weight='bold', ha='left', va='top', linespacing=1.08)
    fig.text(.94, .947, handle, fontsize=12, color='#888888', ha='right', va='top', weight='bold')
    legend = [Line2D([], [], marker='o', ls='', markerfacecolor='white', markeredgewidth=.8, color='#87908d',
                     markersize=12, label='decision model (logo in ring)'),
              Line2D([], [], marker='s', ls='', markerfacecolor='white', color='#4c4c4c',
                     markeredgewidth=2, markersize=12, label='regular LLM (logo in frame)')]
    if any(faded):
        legend.append(Line2D([], [], marker='s', ls='--', color='#888888', alpha=.45,
                             markerfacecolor='white', markersize=10, label='fast tier (sample-based)'))
    fig.legend(handles=legend, loc='upper right', bbox_to_anchor=(.949, .955), frameon=False,
               fontsize=9, ncol=1, handletextpad=.8, labelspacing=1.0)
    left_top, right_top = ('Smart and cheap', 'Smart and pricey') if cost else ('Smart and fast', 'Smart but slow')
    left_bottom, right_bottom = ('Cheap and dumb', 'Pricey and dumb') if cost else ('Fast but dumb', 'Slow and dumb')
    crossing = fig.transFigure.inverted().transform(ax.transData.transform((mid_x, mid_y)))[0]
    for xx, yy, text, align in [(.09, .835, left_top, 'left'), (.94, .835, right_top, 'right'),
                                (.09, .105, left_bottom, 'left'), (.94, .105, right_bottom, 'right')]:
        fig.text(xx, yy, text, ha=align, fontsize=12, color='#929292', weight='normal')
    heading_x = min(.69, max(.34, crossing))
    fig.text(heading_x, .835, '↑ Smarter', ha='center', fontsize=17, weight='bold')
    fig.text(heading_x, .105, '↓ Dumber', ha='center', fontsize=17, weight='bold')
    fig.text(.09, .158, '← Cheaper' if cost else '← Faster', color='#328063', fontsize=18, weight='bold')
    fig.text(.94, .158, 'Pricier →' if cost else 'Slower →', color='#b84540', fontsize=18, weight='bold', ha='right')
    fig.text(.515, .158, 'USD per 1,000 decisions · log scale' if cost else 'p50 latency · ms · log scale',
             fontsize=10, color='#888888', ha='center')
    totals = [sum(number(r.get('n')) or 0 for r in all_rows
                  if r['model'] == model and r['task'] != 'MEAN') for model in {r['model'] for r in rows}]
    counts = sorted(set(int(n) for n in totals if n))
    count = str(counts[0]) if len(counts) == 1 else f'{min(counts)}–{max(counts)}' if counts else '?'
    fig.text(.07, .049, f'{count} items per model · 4 tasks: intent routing, tool-or-answer, MMLU-Pro, web clicks',
             color='#888888', fontsize=9)
    fig.text(.07, .031, 'SubQ, Celeris and points marked direct called directly; rest via OpenRouter · 2026-11-30',
             color='#888888', fontsize=9)
    for directory in [ROOT / 'charts']:
        directory.mkdir(parents=True, exist_ok=True)
        for extension in ['png', 'svg']:
            path = directory / f'quality-vs-{kind}.{extension}'
            fig.savefig(path, dpi=300, facecolor='white')
            print(f'{path} ({len(selected)} models, {split})')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=['dev', 'test'])
    parser.add_argument('--handle', default='')
    args = parser.parse_args()
    split = args.split or ('test' if sum(r['task'] == 'MEAN' for r in read_rows('test')) >= 10 else 'dev')
    all_rows = read_rows(split)
    rows = [r for r in all_rows if r['task'] == 'MEAN' and r['model'] != 'subq/subq-snap-1.1'
            and '~' not in r['model'] and number(r.get('valid_accuracy')) is not None]
    if not rows:
        parser.error(f'No MEAN rows with valid_accuracy in results/summary-{split}.csv')
    for kind in ['cost', 'latency']:
        draw(rows, all_rows, split, kind, args.handle)


if __name__ == '__main__':
    main()
