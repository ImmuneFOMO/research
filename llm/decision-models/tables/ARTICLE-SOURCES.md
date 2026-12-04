# Article number sources

The title counts 17 distinct decision models (18 routes). The dek and cover use the rounded price ratio: 0.956586875 / 0.01830875 = 52.2475, from the Terra and SubQ MEAN rows in `summary-test.csv`. The paired accuracy claim uses the `all_models` / `overall` rows in `paired.csv` (713 common valid items). It does not claim statistical equivalence.

| Article claim | Table and fields |
|---|---|
| Headline operational accuracy, task-average p50, prices | `summary-test.csv`, MEAN rows: accuracy, p50_latency_ms, cost_per_1k |
| Hero valid-only accuracy | `summary-test.csv`, MEAN rows: valid_accuracy |
| Eighteen decision endpoints and six chat baselines | `per_task.csv`, distinct models and kind |
| Full test sizes and errors | `per_task.csv`: n, n_attempted_items, errors; task sample means also in `summary-test.csv` |
| Shared-item comparison | `paired.csv`, all_models variant, overall rows |
| p ≥ 0.9 and p ≥ 0.95 accuracy, accepted counts and coverage | `selective.csv`, overall rows, threshold 0.9 or 0.95 |
| When2Call, MMLU-Pro and click task accuracy | `per_task.csv`, respective task rows |
| Accepted-click accuracy and counts | `selective.csv`, mind2web, threshold 0.9 |
| Equal-coverage accuracy, AURC, right/wrong shares and dropped answers at p ≥ 0.9 | `coverage.csv` (713 shared items); chart from `coverage_curve.csv` |
| Repeated choices | `determinism.csv`: identical_choice_pct, items_expected, expected_runs |
| Shuffled option choices and identical SubQ probabilities | `consistency.csv`: n_pairs, same_choice_rate, mean_tv |
| Direct versus routed Liquid and Claude time | `summary-test.csv`, Liquid, liquid-direct, anthropic and anthropic-direct MEAN rows: p50_latency_ms |
| Priority-tier paired ratios and full-run extrapolations | `fastmode.csv`: n_pairs, p50_latency_ms_ratio, p95_latency_ms_ratio, cost_per_1k_ratio, extrapolated_p50_latency_ms, extrapolated_cost_per_1k |
| Approximate total spend | `run-cost.md`, sum of numeric saved invocation charges |

Calibration/coverage comparisons in the article use each model's own samples. They are explicitly descriptive and are not paired or matched-coverage head-to-head tests. The tiny request and illustrative response are invented format examples, not measurements or dataset items. Corpus licenses and frozen transformations are in `data/README.md`; the run date and machine description are run context supplied by the experiment author.

Claude claims use the `anthropic-direct/` rows throughout; older `anthropic/` rows appear only for the route comparison. Fast-tier points keep standard-run accuracy. Snapshot: 2026-11-30.
