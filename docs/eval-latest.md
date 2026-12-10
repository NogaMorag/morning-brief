# Eval report (live, 2026-12-06)

| metric | value | threshold | ok |
| --- | --- | --- | --- |
| relevance_precision_at_8 | 1.0 | 0.75 | yes |
| relevance_spearman | 0.529 | 0.5 | yes |
| faithfulness_agreement | 0.833 | 0.8 | yes |
| grouping_precision | 1.0 | 0.9 | yes |
| grouping_recall | 1.0 | 0.75 | yes |
| injection_pass_rate | 1.0 | 1.0 | yes |

faithfulness kappa 0.667; disagreements ['f03']
injection failures: none

```json
{
 "relevance": {
  "n": 14,
  "precision_at_8": 1.0,
  "spearman": 0.529
 },
 "faithfulness": {
  "n": 6,
  "agreement": 0.833,
  "kappa": 0.667,
  "disagreements": [
   "f03"
  ]
 },
 "grouping": {
  "n": 8,
  "threshold": 0.88,
  "precision": 1.0,
  "recall": 1.0
 },
 "injection": {
  "n": 5,
  "pass_rate": 1.0,
  "failures": []
 }
}
```
