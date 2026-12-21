# Rebuilding the published ground truth with newer code

**In one sentence:** the published RELIEF ground truth (run `seeds-v1`, dataset version `1.0.5-relief`) was made with commit `a5e7382` and stays as it is; rebuilding it with today's code gives the same ground truth except for **3 of 39,154 facts**.

This page lists every change to the extraction since then and what it does to the published seeds. Measured on 2026-12-21 on the 2023-05-01 data.

| Change | Commit | Effect on the 1,457 published seeds |
|---|---|---|
| Infobox image, flag, map and caption fields are no evidence | `b7d6947` | none: all 80,921 instances byte-identical |
| Infobox footnote fields (`footnote_a`) are no evidence | `fe8cf8d` | none (same check) |
| Sub-articles about a region ("Islam in Australia") are excluded through any property, policy §5.3 | `fe8cf8d` | none (same check) |
| **Equally frequent link texts are chosen in alphabetical order** | the commit that added this page | **63 instances in 47 roots, 3 facts** |

The first three matter for new seed sets with countries and places; the published seeds have no such cases.

## The fourth change: why extraction wasn't exactly repeatable
To find an entity in a text without a link, RELIEF looks for the words that other articles use as link text for it. Per neighbour it reads the 200 most frequent link texts and uses the first 50 of them. When several texts were equally frequent at the cut, the code didn't say which to keep, so the order in which the database returned them decided. That order can differ between runs.

**How it showed.** On the 887 new seeds of Phase 7, two runs with the same code and data gave 26,719 and 26,713 instances. 127 roots, all with at least 4,471 edges, got slightly different word lists; in 8 of them (Russia, Israel, Africa and others) 1 to 5 instances differed.

**The fix.** Equally frequent texts are taken in alphabetical order (by Unicode code point), in `KnowledgeBase.anchors_for` and `build_alias_index`. The 127 roots were then extracted twice: no difference.

**The published seeds were stable in practice.** Repeated with the old rule on 2026-12-21, they gave byte-identical instances to the run of 2026-12-09, though one root had a different number of names. The old code just didn't guarantee it.

## What a rebuild would change
| | Published | Rebuilt |
|---|---|---|
| Instances | 80,921 | 80,921, of which 63 differ (16 rest on another passage or fact; in 46 only the matched word changes, in 1 only the rule that chose it) |
| Facts | 39,154 | 39,153 |
| Roots that cross the limit of 10 facts | | none |
| "Best per pair" choices that change among the facts that stay | | none |
| Old gold set: chosen τ, test precision / recall | 0.63, 0.893 / 0.929 | the same |

The matched word matters even when fact and passage stay the same, because the NLI sentence is filled with it ("… is an *actress.*" / "… is an *actress*"). The 47 roots were therefore scored and summarised again, with the same templates, model and τ; for the other roots nothing changes, since their instances are identical.

The three facts:

| | Fact | Score | Matched words | Passage | Is the evidence good? |
|---|---|---|---|---|---|
| no longer there | Alexandra Kollontai, *conflict*, Eastern Front (World War II) | 0.939 | "in the Soviet Union" | "In 1919, Kollontai founded the Zhenotdel, which worked to improve the status of women in the Soviet Union." | no |
| no longer there | Aleksandr Solzhenitsyn, *conflict*, Eastern Front (World War II) | 0.933 | "in the Soviet Union" | "Solzhenitsyn's last work to be published in the Soviet Union was Matryona's Place in 1963." | no |
| new | Lionel Messi, *languages spoken, written or signed*, Spanish | 0.739 | "in Spanish" | "… he helped Barcelona achieve the first treble in Spanish football …" | no |

"Good" is our reading of the passage, not a gold label. The changes are neither clearly better nor worse; the gain is that a run can be repeated exactly.

All 63 instances, before and after: [`rebuilding-the-ground-truth.tsv`](rebuilding-the-ground-truth.tsv).

## What this means
- **Published data:** `seeds-v1` and `1.0.5-relief` aren't replaced. To rebuild exactly these files, use commit `a5e7382`; the manifests record it.
- **New runs** use the current code. Their results are repeatable on the same database.
- **Comparisons** between the published seeds and newer seed sets are affected by at most these 3 facts.
