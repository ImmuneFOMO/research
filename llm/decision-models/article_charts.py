#!/usr/bin/env python3
"""Rebuild the two phone-sized article charts from aggregate tables, without API calls."""
import csv
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
MODELS = [('baseten/bison-1', 'Bison'), ('subq/subq-snap-1.2', 'SubQ'),
          ('openai/gpt-6.1-terra', 'Terra'), ('anthropic-direct/claude-sonnet-5.5', 'Sonnet')]
GREEN, GREY = '#23805b', '#747d78'
plt.rcParams.update({'font.size': 17, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.spines.left': False, 'axes.spines.bottom': False,
                     'xtick.color': '#555e59', 'ytick.color': '#303c35', 'savefig.facecolor': 'white'})


def rows(name):
    with (ROOT / 'tables' / name).open() as stream:
        return list(csv.DictReader(stream))


def save(fig, name):
    (ROOT / 'charts').mkdir(exist_ok=True)
    fig.savefig(ROOT / 'charts' / name, dpi=200, facecolor='white')
    plt.close(fig)


def threshold():
    data = {r['model']: r for r in rows('selective.csv')
            if r['task'] == 'overall' and r['threshold'] == '0.9'}
    assert all(m in data for m, _ in MODELS)
    fig, axes = plt.subplots(2, 1, figsize=(7, 8))
    fig.subplots_adjust(left=.24, right=.94, top=.83, bottom=.14, hspace=.6)
    fig.text(.05, .96, 'Accuracy and coverage at p ≥ 0.9', fontsize=24, weight='bold', va='top')
    for ax, field, title in zip(axes, ['accuracy', 'coverage'], ['Accepted accuracy', 'Coverage of valid items']):
        for i, (model, name) in enumerate(MODELS):
            r = data[model]
            value = float(r[field]) * 100
            ax.barh(i, value, color=GREEN if i < 2 else GREY, height=.56)
            ax.text(value - 2, i, f'{Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)}%', color='white', ha='right', va='center', fontsize=16, weight='bold')
        ax.set_yticks(range(4), [n for _, n in MODELS])
        ax.set_xlim(0, 100)
        ax.invert_yaxis()
        ax.set_title(title, loc='left', fontsize=18, pad=12)
        ax.set_xticks([0, 50, 100], ['0%', '50%', '100%'])
        ax.tick_params(length=0)
    fig.text(.05, .035, 'Accepted: Bison 1,102/1,600 · SubQ 1,123/1,600\nTerra 710/800 · Sonnet 460/1,598 · own-run samples · 2026-11-30', fontsize=11, color=GREY)
    save(fig, 'threshold.png')


def tool_choice():
    models = [('baseten/bison-1', 'Bison'), ('subq/subq-snap-1.2', 'SubQ'),
              ('baseten/mammoth-1', 'Mammoth'), ('google/gemini-3.1-flash-lite', 'Flash Lite'),
              ('anthropic-direct/claude-haiku-5.5', 'Haiku'), ('deepseek/deepseek-v4.1-flash', 'DeepSeek')]
    data = {r['model']: r for r in rows('per_task.csv') if r['task'] == 'when2call'}
    fig, ax = plt.subplots(figsize=(7, 6))
    fig.subplots_adjust(left=.26, right=.91, top=.79, bottom=.19)
    fig.text(.05, .96, 'When should an agent\ncall a tool?', fontsize=24, weight='bold', va='top')
    for i, (model, name) in enumerate(models):
        r = data[model]
        value, lo, hi = [float(r[k]) * 100 for k in ['accuracy', 'ci_low', 'ci_high']]
        assert 0 <= lo <= value <= hi <= 100
        ax.barh(i, value, color=GREEN if i < 3 else GREY, height=.58)
        ax.errorbar(value, i, xerr=[[value-lo], [hi-value]], color='#273b30', capsize=4, lw=1.6)
        ax.text(2, i, f'{Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)}%', color='white', va='center', fontsize=16, weight='bold')
    ax.set_yticks(range(len(models)), [n for _, n in models])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 50, 100], ['0%', '50%', '100%'])
    ax.tick_params(length=0)
    fig.text(.05, .075, '400 test items · valid answers · Wilson 95% intervals\nDirect answers are distractors, never correct labels. · 2026-11-30', fontsize=12, color=GREY)
    save(fig, 'tool-choice.png')


if __name__ == '__main__':
    threshold()
    tool_choice()
