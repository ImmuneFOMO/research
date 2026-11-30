# Local benchmark data — do not redistribute

All data/ files stay local. In particular Mind2Web test data must not be redistributed.
Publish prep.py and source IDs instead of test dumps. Seed: 42; revisions pinned in prep.py.

| Task | Source | License |
|---|---|---|
| banking10 | https://huggingface.co/datasets/PolyAI/banking77 | CC BY 4.0 |
| when2call | https://huggingface.co/datasets/nvidia/When2Call | CC BY 4.0 |
| mmlupro | https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro | MIT |
| arc | https://huggingface.co/datasets/allenai/ai2_arc | CC BY-SA 4.0; adaptations retain attribution/share-alike obligations |
| mind2web | https://huggingface.co/datasets/osunlp/Multimodal-Mind2Web | This variant's card says OpenRAIL without a specific license text; original Mind2Web says CC BY 4.0. Resolve this discrepancy before reuse. Original test no-redistribution request applies here. |
| wildguard | https://huggingface.co/datasets/allenai/wildguardmix | ODC-BY; gated, pending unless unauthenticated access succeeds |

## Frozen transformations

Mind2Web is the oracle candidate inclusion track: 1 positive + 9 random distinct negatives, no none option. Text-only parquet column projection, streaming, seed-42 shard/buffer shuffle (32 rows), first eligible step per trajectory. Initial test quotas 134/133/133 for task/website/domain; any shortfall goes to domain. Options use cleaned DOM text and a label-blind attribute whitelist, at most 150 characters. Positive/negative annotations, target operation/value, current and future action descriptions never enter the question. Operation op=CLICK includes source HOVER/ENTER mapped to CLICK. No screenshots or raw HTML are saved.

When2Call test uses only MCQ, The pinned test has only three correct categories (direct is a distractor only); balance 134/133/133 across them, at most one per related source group (numeric augmentation suffixes removed). Training provides preference pairs rather than four-way MCQs: development uses the chosen response, its rejected response, and two unrelated rejected training tool calls to unavailable tools. These converted dev items have weaker distractors and no official four-category labels; do not report them as original MCQ test results. Training has no upstream source IDs: group it by normalized request hash and exclude exact repeated requests across dev/test. Paraphrased upstream overlap cannot be ruled out from the released training schema.

MMLU-Pro replaces ARC in active runs; ARC files remain available for historical scores. Test: 400 items balanced across 14 subject categories (28 or 29 each); dev: 50 from validation (3 or 4 each). Seed 42 selects items, shuffles options and final row order. Original options (including any repeated N/A placeholders) are preserved without padding or extra distractors; rationale and source answers never enter questions.

ARC keeps original option counts. Exclude empty/missing choices or answers, and explicit diagram/figure/picture/graph/table/illustration above/below/shown references by a frozen regex. This is a conservative automated screen, not manual figure adjudication.

WildGuard is attempted anonymously without reading tokens. Missing response-harm labels are excluded, refusals are not assumed harmful. If accessible, balance labels and round-robin available adversarial/prompt-type strata. Agreement is retained if supplied, otherwise marked unavailable.
