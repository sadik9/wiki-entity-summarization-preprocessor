# Phase 3 evaluation: NLI setting and τ on the gold set

The evaluation that chose RELIEF's decision setting (ground-truth policy §7). All three rounds use the gold set of this
folder (1,029 items, `gold_labels.csv`) and the same stratified split (`split.csv`: 618 dev / 411 test, seed 2026),
scored on the pilot run `pilot-r1r4-v5` (3,048 instances, 13,012 premise–template pairs). τ is chosen on dev as the
threshold with the highest recall at precision ≥ 0.90; precision, recall and F1 are reported on test, weighted by
stratum (N/n), with bootstrap 95% CIs (1,000 resamples; paired for the differences).

    relief evaluate --gold-dir relief/pilot/gold-pilot-r1r4-v4 --instances <run>/instances.jsonl \
        --scores <run>/scores/deberta/pairs.jsonl --scores <run>/scores/roberta/pairs.jsonl --out <folder>

| Folder | Bank | Scores (`scores/*.json` = their manifests) | Evaluate code |
|---|---|---|---|
| `round1/` | `full-v1` after the first review (2026-12-08) | `9cbe92a`, float16, sol RTX 4090 | `beadf51`: "reviewed_present" drops **every** past-tense reviewed template (126) |
| `round2/` | `full-v1` after the top-up review of the 189 removed templates (`c2ea1ac`) | `c2ea1ac`, float16, sol; laptop RTX 4060 (`2944c49`) | `3fc8e52`: drops only the past-tense templates **the review added** (85) |
| `round2-float32/` | as round 2 | `cdb6eee`, **float32**, sol and laptop | as round 2 |

Files per round: `settings.csv` (every model × template set × aggregation × guard: τ, dev and test P/R/F1, test CIs),
`comparisons.csv` (paired test differences with CIs), `summary.json`, `past_tense_templates.txt` (the templates the
tense comparison removes); `round1/removed.txt` (the 189 generated templates the first review removed, which led to the
top-up review). The score files themselves (`pairs.jsonl`, ~10 MB each) stay in the run folder on sol
(`~/wikies/relief-runs/pilot-r1r4-v5/scores/{roberta,deberta}` = float32, `*-float16` = round 2).

## Results

Test part, no contradiction guard (P / R / F1):

| Setting | Round 1 | Round 2 (float16) | Round 2 (float32) |
|---|---|---|---|
| DeBERTa, reviewed, max | τ 0.979: 0.882 / 0.891 / 0.887 | τ 0.979: 0.887 / 0.936 / 0.911 | τ 0.979: 0.887 / 0.936 / 0.911 |
| DeBERTa, generated, max | τ 0.979: 0.897 / 0.914 / 0.905 | same | same |
| **RoBERTa, reviewed, mean** | τ 0.624: 0.892 / 0.925 / 0.908 | τ 0.630: 0.893 / 0.929 / 0.911 | **τ 0.63: 0.893 / 0.929 / 0.911** |
| RoBERTa, generated, mean | τ 0.625: 0.897 / 0.935 / 0.916 | same | same |

Paired differences (test; a CI excluding 0 is a real difference):

| Comparison | Round 1 | Round 2 |
|---|---|---|
| Reviewed − generated templates (DeBERTa, max) | F1 −1.9 [−3.4, −0.3] | recall +2.3 [+0.7, +4.0], F1 +0.6 (n.s.) |
| Past-tense templates (DeBERTa, max) | recall +1.7 [+0.4, +3.5] | recall +1.1 [0, +2.5], precision −1.1, F1 ±0 |
| Generated templates − generic sentence (RoBERTa) | recall +15.0 [+10.7, +19.1] | same |
| max − mean (DeBERTa) | recall +10.5 | recall +14.8 [+10.7, +19.3] |
| DeBERTa − RoBERTa (best settings) | F1 −2.2 (n.s.) | F1 +0.1 (n.s.) |
| Contradiction guard 0.5 | — | no gain |

- **Round 1 → 2:** the review had removed narrower templates that imply the property (e.g. P735 "has the first name",
  which catches first names that "has the given name" misses: DeBERTa 0.99 vs 0.003 on Houdini). The guideline rule
  was corrected ("narrower is fine, it must imply the property"; `docs/template-review-guidelines.md` §5, §8.1) and
  the user re-decided the 189 removed templates by that rule, without gold scores (144 kept, 45 dropped).
- **Chosen setting (user, 2026-12-08):** RoBERTa (`FacebookAI/roberta-large-mnli` @ `2a8f12d`), reviewed templates,
  mean, **τ = 0.63**, no guard. Equal to DeBERTa in F1 but with a robust τ: within ±0.01 of τ lie 29 of 3,043 pilot
  instances (DeBERTa: 165; ±0.02: 62 vs 1,233). Rounding the dev-chosen 0.62988 to 0.63 flips one dev item (G0855);
  dev precision stays 0.9007, test unchanged. In float32 dev picks 0.63 exactly.

## Laptop vs sol, and throughput

Same image code, same bank and instances (identical premises and hypotheses):

| Precision | Largest per-instance score difference | Decisions that differ (RoBERTa τ 0.63 / DeBERTa τ 0.979) |
|---|---|---|
| float16 | 0.0019 (RoBERTa), 0.013 (DeBERTa) | 2 / 1 of 3,043 (all within 0.002 of τ) |
| **float32** (default since `cdb6eee`, user 2026-12-09) | 0.00001 | **0 / 0** |

| Pairs per second (NLI only, batch 64) | sol RTX 4090 | laptop RTX 4060 |
|---|---|---|
| RoBERTa float16 / float32 | 1,357 / 448 | 147 / 42 |
| DeBERTa float16 / float32 | 791 / 318 | 99 / 33 |

The pilot has 260 pairs per root, so RoBERTa float32 takes 0.6 s per root on sol (Phase 4: 335,745 pairs for the
1,457 seeds in 721 s). Applying the setting with `relief summarise` to the laptop's and sol's float32 scores gives an
identical `summaries.tsv` (1,467 summaries for the 50 pilot roots).

## Repeating this evaluation with the current code (since 2026-12-21)
`relief evaluate` now has a minimum recall of 0.50 by default. With `--min-recall 0 --final` all 32 settings of `round2-float32` come out exactly as here.
With the default, the four DeBERTa settings with generic templates are listed as "not reached" with another τ, because they reached precision 0.90
only with recall 0.13. The chosen setting (RoBERTa, reviewed, mean, τ = 0.63) is the same either way.
