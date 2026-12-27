# Template banks

A template bank holds the sentences RELIEF asks the language model about, for every item-valued property of the graph and both directions (1,499 properties, 2,998 rows). It belongs to the graph, not to a seed set, so you can use it for your own articles. How: [`../docs/reuse.md`](../docs/reuse.md).

| Bank | What it is | Rows reviewed by people |
|---|---|---|
| `full-v1/before-review/` | the generated sentences only; needed as `--baseline-bank` when all settings are compared | 0 |
| `full-v1/` | the bank of the published ground truth of the WikES seeds | 200 |
| **`full-v2/`** | `full-v1` plus the review for the vital articles (countries, sciences, religions, …). **Start from this one.** | 411 |

- `full-v2` changed none of the 200 rows reviewed for `full-v1`. For the 1,457 WikES seeds only 31 of 80,921 instances have other sentences.
- **Never change a bank.** `relief templates new-version` makes a copy for your own review.
- `bank.tsv` is what RELIEF reads. `manifest.json` says how the bank was made: model, checks, review, and the bank it's based on. The `review_sheet.csv` files are the sheets we filled in, as examples.
- The first sentences were written by a language model (Qwen3.8-27B) and checked automatically. The reviewed rows were then decided by us, for `full-v2` with suggestions from an AI assistant.
