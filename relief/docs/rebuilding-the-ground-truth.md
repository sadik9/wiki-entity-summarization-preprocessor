# Rebuilding the published ground truth with newer code

**In one sentence:** the published RELIEF ground truth (run `seeds-v1`, dataset version `1.0.5-relief`) was made with commit `a5e7382` and stays as it is; rebuilding it with today's code would remove **642 of 39,154 facts (1.6%, measured)**, 641 of them because they rest on the article body of 17 seeds, and change 3 others.

This page lists every change to the extraction since then and what it does to the published seeds, on the 2023-05-01 data. The first four were measured on 2026-12-21, the last two on 2026-12-24, by running the 22 affected seeds with the code before and after the fix.

| Change | Commit | Effect on the 1,457 published seeds |
|---|---|---|
| Infobox image, flag, map and caption fields are no evidence | `b7d6947` | none: all 80,921 instances byte-identical |
| Infobox footnote fields (`footnote_a`) are no evidence | `fe8cf8d` | none (same check) |
| Sub-articles about a region ("Islam in Australia") are excluded through any property, policy §5.3 | `fe8cf8d` | none (same check) |
| **Equally frequent link texts are chosen in alphabetical order** | `e74cc67` | **63 instances in 47 roots, 3 facts** |
| **The lead ends at the first heading, also after an unclosed italic mark** | `cc4085a` | **17 seeds, 641 facts gone, none new** |
| Picture fields of the Chinese-name infobox (`pic`, `piccap`) are no evidence | `cc4085a` | 12 instances in 5 seeds, 1 fact gone |

The first three matter for new seed sets with countries and places; the published seeds have no such cases.

## The fifth change: whole articles read as their lead
Only the lead and the infobox are evidence (policy §3). The lead ends at the first heading. In a few articles the lead contains an italic mark (`''`) that is never closed; the parser then put the rest of the article, headings included, into the italics, so RELIEF read the whole body as the lead.

**Found** on 2026-12-24, when a reviewer noticed that an example from "Buddhism" came from sentence 225 of its "lead". All 3,343 pages used so far were then checked: 17 published seeds, one more page of `usage-v1`, and "Buddhism" among the new seeds. No lead was cut too early, and none of the 50 pilot roots is affected, so the first gold set and the threshold 0.63 stay valid.

**The seeds:** Berthe Morisot, Liza Minnelli, Josephine Baker, Olivia Newton-John, Franck Ribéry, Djibril Cissé, Sheryl Crow, David Lynch, Lea Michele, Cassandra Clare, Tarja Halonen, Johnny Depp, William Faulkner, Patti Smith, Liam Neeson, 50 Cent, Kate Bush.

**The effect, measured:** 641 of these seeds' 1,131 facts go, none for Tarja Halonen, and no fact is new. Cassandra Clare keeps 7 of 30 facts and falls below the minimum of 10. The facts aren't wrong as such; the text that states them is outside the agreed scope. Together with the picture fields, all 1,457 seeds would have 38,512 facts instead of 39,154 (26.45 per root instead of 26.89), and 85.6% of the original ground truth instead of 87.1%.

**In the dataset files** (`1.0.5-relief`, share of the facts that would go; full file / test file): WikiLitArt 1.5% / 2.1%, WikiCinema 1.6% / 0, WikiPro 0.4% / 0, WikiProFem 3.2% / 11.4% (4 of its 68 test roots: Olivia Newton-John, Kate Bush, Berthe Morisot, Cassandra Clare).

**The original WikES ground truth has the same error.** Its annotator (`extract_raw_abstract` in `commons/utils.py`) takes the first section from the same parser. Of the original facts of the 17 seeds, 95% have evidence in the text up to the wrong cut and only 40% in the true lead; for all other seeds it is 97.8%. That code is unchanged.

**Decision (2026-12-24):** the published files stay, and the benchmark is also reported without the 17 seeds, for both ground truths.

**The fix:** the first heading is looked for with italic and bold marks switched off, and only the text before it is parsed (`text.section0`). On the 3,343 pages this changes exactly the 19 affected ones.

## The fourth change: why extraction wasn't exactly repeatable
To find an entity in a text without a link, RELIEF looks for the words that other articles use as link text for it. Per neighbour it reads the 200 most frequent link texts and uses the first 50 of them. When several texts were equally frequent at the cut, the code didn't say which to keep, so the order in which the database returned them decided. That order can differ between runs.

**How it showed.** On the 887 new seeds of Phase 7, two runs with the same code and data gave 26,719 and 26,713 instances. 127 roots, all with at least 4,471 edges, got slightly different word lists; in 8 of them (Russia, Israel, Africa and others) 1 to 5 instances differed.

**The fix.** Equally frequent texts are taken in alphabetical order (by Unicode code point), in `KnowledgeBase.anchors_for` and `build_alias_index`. The 127 roots were then extracted twice: no difference.

**The published seeds were stable in practice.** Repeated with the old rule on 2026-12-21, they gave byte-identical instances to the run of 2026-12-09, though one root had a different number of names. The old code just didn't guarantee it.

## What a rebuild would change
This table and the three facts below are about the fourth change only (order of the link texts), as measured on 2026-12-21.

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
- **Comparisons** between the published seeds and newer seed sets (or the 2026 dump) must take the 17 seeds with body text into account; without them, at most 4 facts differ.
