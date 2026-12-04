# What's the Best Decision Model? I Benchmarked 17 Against GPT-6.1 and Claude

The article is [on Medium](https://medium.com/@Anatolii_Zhadan/whats-the-best-decision-model-i-benchmarked-17-against-gpt-6-1-and-claude-9f723186daed).

A fixed-choice benchmark for developers choosing the small decision step inside an agent. Runs were made from a Mac against hosted APIs on November 30, 2026. No inference server ran locally.

- `prep.py` downloads pinned dataset revisions and builds local samples. `data/README.md` records dataset sources, licenses and transformations. Vendor logos belong to their owners; `assets/logos/SOURCES.md` records where each one came from.
- `bench.py` runs and scores the models. `analyze.py` builds paired comparisons, calibration tables and stability checks.
- `tables/` holds aggregate results; `results/` holds human-readable scorer reports and the summary needed to redraw the headline charts.
- `chart.py`, `article_charts.py`, `charts/` and `assets/logos/` hold chart generators, exports and logo attribution.
- `charts/reliability.png` shows calibration for 12 models; `analyze.py` writes it next to the tables.
- `research/landscape.md` lists the decision models known in November 2026 with their APIs, prices and availability.

## What ran

Four tasks, normally 400 items each: BANKING10, When2Call, MMLU-Pro and Mind2Web. Eighteen decision endpoints (seventeen models, Liquid ultra via two routes) and six chat baselines. Terra used 800 items; the direct Claude runs used 1,600 each (1,598 valid for Sonnet, 1,566 for Haiku). The all-model valid intersection contains 713 items. Claude used the Anthropic API with thinking off and default sampling because Claude 5.5 rejects temperature. Other chat models used OpenRouter, reasoning off and temperature zero where supported.

`tables/summary-test.csv` contains operational accuracy (failures count as wrong) and valid-only accuracy. Its MEAN rows weight the four tasks equally. Cost and latency there are means of task-level costs and p50s. `tables/per_task.csv` and `tables/selective.csv` overall rows instead pool valid items; do not interchange these aggregates. Paired overall rows pool only shared valid items. Wilson intervals ignore clustering and do not establish tied ranks. Claude costs are Anthropic list-price estimates. `tables/fastmode.md` records small paired priority-tier samples (43-97 items) and extrapolated full-run cost and latency; full fast-run accuracy was not measured. Selection curves compare each model's own run, with different denominators for the stronger chat baselines. `tables/coverage.md` compares every model at equal coverage on the same 713 shared items (each model keeps its most confident N%), with AURC and the p ≥ 0.9 cutoff counted against all items; `tables/coverage_curve.csv` feeds `charts/coverage.png`.

Mind2Web is the oracle-candidate track: one positive plus nine random negatives. When2Call's pinned test has tool/clarification/refusal positives, but direct answers only as distractors. A planned moderation task was not run because WildGuard access was gated. Neither accepted-click accuracy nor tool-choice accuracy measures end-to-end agent success.

Raw per-item inputs and outputs are withheld for every task. This conservative bundle avoids redistributing Mind2Web test items and leaves other dataset-derived material local until redistribution obligations are checked. The text scorer reports contain aggregates, not source items. Recomputing tables requires locally regenerated data and your own saved run outputs; the checked-in aggregates suffice to redraw the article charts.

## Run it yourself

You need Python 3 and `uv`. These commands use only the supplied aggregate files and make no inference calls:

```sh
uv run --with httpx --with matplotlib analyze.py selftest
uv run --with matplotlib chart.py --split test
uv run --with matplotlib article_charts.py
```

For a fresh benchmark, first review the dataset licenses, then prepare the data locally:

```sh
uv run --with datasets --with lxml prep.py
uv run --with datasets --with lxml prep.py --shuffle
uv run --with datasets --with lxml prep.py --check
uv run --with httpx bench.py selftest
```

Authentication uses `OPENROUTER_API_KEY` from the environment or the macOS Keychain service `openrouter-key`. Direct endpoints use Keychain services `subq-key`, `liquid-key`, `celeris-key` and `anthropic-api-key`. Create those entries locally with your own credentials. No credentials are shipped. The direct price constants are snapshot estimates; refresh prices before rerunning.

The following commands make paid requests. Run only the models and tasks you need; the full run includes every listed model:

```sh
uv run --with httpx bench.py run --split test --models all --tasks all
uv run --with httpx bench.py run --split shuffle --models all --tasks all
uv run --with httpx --with matplotlib analyze.py repeat
```

After a local run, rebuild the reports and tables in the original harness layout:

```sh
uv run --with httpx bench.py score --split test > results/score-test.txt
cp results/summary.csv results/summary-test.csv
uv run --with httpx bench.py score --consistency > results/score-consistency.txt
uv run --with httpx --with matplotlib analyze.py tables --split test
uv run --with httpx --with matplotlib analyze.py fastmode --split test
uv run --with httpx --with matplotlib analyze.py coverage --split test
cp article/tables/* tables/
uv run --with matplotlib chart.py --split test
uv run --with matplotlib article_charts.py
```

`analyze.py tables` writes to `article/tables/`; the copy updates this public folder's chart inputs. Source revisions are pinned, but hosted endpoint versions, free tiers, network latency and prices can change. Rerun with your own task mix and open an issue or PR if you get a different result.
