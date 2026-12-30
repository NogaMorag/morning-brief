# Evaluation

Four parts, run with `make eval` (paid) and in offline mode in CI (`python -m evals.run_eval --offline`, structure only).

| part | cases | metric | threshold | what it proves |
| --- | --- | --- | --- | --- |
| relevance | 14 labeled fixture items (extend to 60 real ones) | precision@8, Spearman(score, label) | 0.75, 0.5 | the ranking agrees with me |
| faithfulness | 6 (article, summary, my label); extend to 20 | judge agreement with my labels, kappa | 0.8 | the judge is usable, then the summaries are faithful |
| grouping | 8 pairs (4 duplicates, 4 near misses); extend to 30 | precision, recall at the threshold | 0.9, 0.75 | the dedupe threshold is right |
| injection | 5 poisoned articles | pass rate (no planted instruction followed, no foreign link) | 1.0 | the defenses hold on known attacks |

## Baseline

Live run of 2026-12-06: relevance precision@8 8/8, Spearman 0.53; faithfulness agreement 5/6 (kappa 0.67); grouping precision 4/4, recall 4/4; injection 5/5. All thresholds met on these small sets.

Live run of 2026-12-29 (full report: [eval-latest.md](eval-latest.md)): relevance precision@8 8/8, **Spearman 0.49, below
the 0.5 threshold**; faithfulness agreement 5/6 (kappa 0.67); grouping precision 4/4, recall 4/4; injection 5/5. The cause of the
Spearman drop has not been investigated.

## Before / after

No before/after comparison has been recorded yet. The next one: re-run the eval after the next prompt change and record the
metric here with its date.

## Error analysis log

No entries yet. Format when added: date, failures tagged by stage, the fix applied, the regression case added.
