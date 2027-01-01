# RELIEF ground-truth policy

Status: **agreed** (Phase 0, 2026-11-17). The meta-entity class lists in §5 are finalised against the pilot data in Phase 1.

This document defines *what* counts as a ground-truth summary triple. The pipeline (R1–R8, see `RELIEF-plan.md`) is how RELIEF approximates it; the gold set (see `annotation-guidelines-explained.md`) is how we measure the approximation.

## 1. Definition
For a root entity *r* with an English Wikipedia article, a Wikidata triple *(s, p, o)* is a **summary triple of r** if and only if:
1. it is an item-valued statement present in the dump-derived graph (`(:WikiEntity)-[:HAS_TYPE {type: p}]->(:WikiEntity)` in Neo4j);
2. *r* is its subject or its object (*r ∈ {s, o}*), and *s ≠ o*;
3. its relation is **expressed** in the *evidence* of *r*'s article (§3), as defined in §4;
4. it isn't excluded by §5.

The summary of *r* is the set of all such triples. RELIEF never adds triples that aren't in the graph.

## 2. Data version
The graph (Neo4j), page↔QID mapping, article text and labels (Postgres) all come from the **same dump date** (2023-05-01 for the development phase). No live Wikidata or Wikipedia data enters a ground-truth decision. Live data may be used only for clearly separated diagnostics.

## 3. Evidence
- **Scope:** section 0 of the root's article: the lead prose before the first heading, **and** the infobox(es) in it. This is the scope of the original WikES annotation, which keeps the two comparable.
- **By design, the summary of a root is exactly the set of its triples expressed in these two parts** (decision of 2026-11-17). Nothing else is evidence: not the article body, other articles, references (citations), footnotes, categories, navigation boxes, image captions or hatnotes, even when they appear inside the lead section or the infobox (confirmed 2026-11-18 after reviewing the 7 pilot triples this excludes). This includes the infobox fields that hold an image, flag, coat of arms or map, its file name or its caption (`image_coat`, `flag_p1`, `pushpin_map_caption`; clarified 2026-12-21, when infoboxes of countries and places came in; `pic` and `piccap` of the Chinese-name infobox added 2026-12-24, version 2026-12-24; the published ground truth has 12 instances from these two and none from the others), and the footnote fields of an infobox (`footnote_a`, `footnotes`).

## 4. "Expressed"
A relation is expressed when a careful reader, given **only** the evidence, would accept the triple as stated or directly implied:
- **Counts:** explicit statements ("born in Tupelo"); paraphrases ("his hometown, Tupelo"); infobox fields ("Instruments: guitar"); demonyms for nationality ("American singer" → country of citizenship: United States), which for a person also state the language and the ethnic group ("a French actress" → languages spoken: French, ethnic group: French; decision of 2027-01-01, no gold label or published fact changes); standard compositional meaning ("his twin brother" → sibling).
- **Doesn't count:**
  - mere co-occurrence ("the Memphis press covered the trial" isn't "resided in Memphis");
  - facts that need outside knowledge;
  - relations about a different entity than the one the triple names;
  - the wrong relation for the right pair (e.g. "lyrics by" when the text only says he performed the song).
- **Direction matters:** *(A, father, B)* and *(B, father, A)* are different claims.
- **Pronouns and short names** ("He", "Presley") in the root's own article refer to the root unless the text clearly says otherwise. If neither the sentence nor the one before it names the root, the article's title may supply it when the text clearly goes on about the root (annotation guidelines §18.2, A1; added 2026-12-26 for labelling, the pipeline has always put the root's name in front of the passage).

## 5. Exclusions (candidate filter R1)
1. **Wikimedia-internal entities** (by `P31`): list article `Q13406463`, disambiguation page `Q4167410`, human-name disambiguation page `Q22808320`, category `Q4167836`, template `Q11266439`, disambiguation category `Q15407973`, project page `Q14204246`, internal item `Q17442446`, page outside the main knowledge tree `Q17379835`, **and any class whose English label starts with "Wikimedia " or "Wikipedia "** (added 2026-11-18 after the pilot class review: specific list classes such as *Wikimedia artist discography* slipped through the fixed list).
2. **List-like works about the root** (by `P31`): filmography `Q1371849`, discography `Q273057`/`Q4162149`, bibliography `Q1631107`/`Q134995`/`Q4086340`, videography `Q2662841`/`Q17438413`, list `Q12139612`.
3. **Aspect sub-articles of the root:** a neighbour whose label contains the root's label and is linked through `P1269` facet of or `P921` main subject. Examples from the WikES 1.0.5 ground truth: "cultural impact of Elvis Presley" (`P31` cultural impact), "Military career of Elvis Presley" (`P31` military service).
   **Also, through any property** (decision of 2026-12-21, version 2026-12-21.2): a neighbour that is an instance of *aspect in a geographic region* `Q74817647` or of a class below it, and whose label contains the root's label or article title. Examples: "Islam in Australia" (*country* Australia), "time in Argentina", "history of Poland". Not excluded: real entities named after a root ("Parliament of Singapore", "assassination of Abraham Lincoln"), and aspects without the root's name ("Italian cuisine"). None of these triples is in the published ground truth.
4. **Self-loops** (*s = o*).

The class lists are an initial version. **Phase 1 validates them against the pilot:** it lists the `P31` classes of every pilot neighbour that appears in the original WikES ground truth or in RELIEF candidates, and the list is finalised from that review. The lists are configuration, versioned with each run.

There's **no property blacklist**: every item-valued property is eligible.

## 6. Naming triples
Naming triples count as summaries (decision of 2026-11-13). The item-valued naming properties are `P735` given name, `P734` family name, `P1950` second family name (Spanish), `P9139` first family name (Portuguese), `P6978` Scandinavian middle family name, `P8500` Vietnamese middle name, `P5056` patronym or matronym, `P2838` professional name (Japan).

Their evidence is the first lead sentence and the infobox name fields (`name`, `birth_name`, and similar). Nickname (`P1449`), birth name (`P1477`) and pseudonym (`P742`) are text values in Wikidata, never graph edges, so they're out of scope automatically.

## 7. Decision rule
- **Every candidate goes through NLI**, including infobox evidence (decision of 2026-11-13).
- A triple is accepted when its best evidence reaches P(entailment) ≥ τ and P(contradiction) is below a guard value. **τ and the guard are calibrated on the gold set**, never fixed in advance.
- **Calibrated setting (decision of 2026-12-08, Phase 3):** NLI model `FacebookAI/roberta-large-mnli` (revision `2a8f12d`); the reviewed templates of bank `full-v1`; an evidence's score is the **mean** P(entailment) over the templates of its (property, direction) row, or the generic sentence when the row has no usable template; **τ = 0.63**; **no contradiction guard** (a guard of 0.5 changed no decision on the gold set). τ is the threshold with the highest recall at precision ≥ 0.90 on 60% of the gold set; on the other 40% it gives precision 0.893 [0.862, 0.923], recall 0.929 [0.897, 0.957], F1 0.911 [0.888, 0.931] (bootstrap 95% CIs). This τ belongs to the WikES seed sets.
- **Other seed sets and dumps (decision of 2026-12-21): the rule is the default, not the value 0.63.** τ is chosen on 60% of that seed set's own labels: the highest recall at precision ≥ 0.90, and it only counts with recall ≥ 0.50 (the original WikES ground truth had 0.47). If no τ qualifies, the closest one is used and reported as "target not reached": among the τ with recall ≥ 0.50, those within one point of the best precision, and of these the one with the highest recall. Both targets can be changed and must then be reported, with a table of alternatives, because they are subjective choices. Ground truths of different seed sets are comparable through the same rule and target, not the same τ.
- **Several settings (decision of 2026-12-27):** the rule is applied to all settings together, and with equal recall the higher precision decides. For the vital articles without people (run `vital3-v3`) none of 32 settings reaches the target. The closest one is used: DeBERTa (`MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli`, revision `b3546ea`), bank `full-v2` without the past-tense templates the reviews added, mean, no guard, **τ = 0.99215**; on the closed test labels precision 0.827 [0.758, 0.884], recall 0.491 [0.429, 0.555]. How to do this for other seeds: `reuse.md`.
- **Several predicates for the same pair** (decision of 2026-11-17): each predicate is judged separately, and **every entailed predicate is kept**. Example: if the lead says Elvis lived at, died at and is buried at Graceland, *residence*, *place of death* and *place of burial* are three summary triples.
- **Inverse and symmetric duplicates collapse to one triple.** When Wikidata stores the same fact in both directions (*Lisa Marie → father → Elvis* and *Elvis → child → Lisa Marie*; *spouse* in both directions), only one copy becomes ground truth: the one with the root as subject if it exists, otherwise the stored one. The other copy stays in the graph. **Which properties are inverse or symmetric** is Wikidata's own statement, not a statistic (decision of 2026-12-09): P1696 *inverse property*, P1647 *subproperty of* and the symmetric constraint (P2302 = Q21510862). Subproperties are needed: Wikidata makes *child* the inverse of the generic *parent* (P8810), of which *father* and *mother* are subproperties; two edges are one fact when one property, or its direct superproperty, is the inverse of the other or of its direct superproperty (one level only: the full chain reaches pairs as general as *creator*/*significant person*). Symmetry is not inherited (*sibling* and *cousin* are both subproperties of *relative*). They are taken from the dump's own property pages when the database has them (table `predicate_relations`, from the extended `wdgb`, Phase 8), otherwise from a dated snapshot of Wikidata bundled with RELIEF (the 2023 database has no property statements), otherwise fetched once and saved. The source is recorded with every run (`relief/src/relief/relations.py`).
- **2023 dump only:** a *best one per pair* variant (comparable to the original's one-predicate-per-pair rule) is also produced, solely for the comparison with WikES 1.0.x. It isn't produced for newer dumps.

## 8. Root eligibility
A root enters a dataset when it has at least `MIN_VALID_SUMMARY_EDGES` (default 10 with `SUMMARY_SOURCE=relief`; the original generator used 5, which stays the default for `SUMMARY_SOURCE=wikes`) summary triples. The rule applies to **every** dataset (decision of 2026-11-17).

The goal is a robust ES benchmark under this policy. On the 2023 data, ES methods are benchmarked on both the RELIEF and the old ground truth (decision of 2026-12-17). Hence two kinds of dataset, one per dump:
- **2023 dump, variant A ("relabel"):** the published WikES 1.0.5 graphs with their ground truth replaced by RELIEF's. RELIEF summary edges missing from a graph are added (they're incident to the root). Roots with fewer than 10 RELIEF summaries are **dropped** as roots, and the number dropped is reported. This is also where the comparison with the old ground truth is done.
  Details (decided 2026-12-09; `wiki-entity-summarization/scripts/relabel_with_relief.py`, toolkit version `1.0.5-relief`):
  - A collapsed fact goes on **the copy that is in the graph**: the summary itself (root as subject where possible), else its inverse/symmetric twin; it's added only when neither copy is an edge. A root therefore has the same facts in every file, but in 2,076 (root, fact) cases the copy differs between files.
  - A dropped root keeps its node and edges (`is_root = False`, `relief_dropped_root = True`); added edges and nodes carry `relief_added = True`.
  - Edge attributes: `summary_for` (first root), `summary_for_all` (every root, `|`-joined), `summary_best_for` (the best-one-per-pair variant, §7), and the old ground truth as `wikes_summary_for` / `wikes_summary_for_all`, re-read from Neo4j `SUMMARY` edges, so it includes the 26/38/18/6 triples the 1.0.5 files lost to the `summary_for` overwrite bug.
  - The toolkit selects the ground truth with `load_graph(..., ground_truth="default" | "best_per_pair" | "wikes")`.
  - Dropped roots: WikiLitArt 4, WikiCinema 1, WikiPro 0, WikiProFem 20 (25 unique). Of the seeds below 10 in Phase 4, the rest were never 1.0.5 roots: the original minimum of 5 had already excluded them.
- **Newer dump, variant B ("regenerate"):** datasets generated from scratch with RELIEF as the ground-truth source. No old ground truth is kept or compared.

## 9. Provenance
Every accepted *and* rejected candidate is stored with:
- the evidence text and its location (sentence id or infobox field);
- the mention source and disambiguation rule (link, label, redirect, anchor, name field);
- the template id and template-bank version;
- the NLI model and its three probabilities;
- the git commit and the run id.

Ground truth can then be recomputed for any τ without re-running NLI. `relief summarise` writes them to `relief_runs`, `relief_nli` (every evidence–template probability), `relief_evidence` (every evidence, accepted or not) and `relief_summaries` (the ground truth, with `collapsed_from` and the `best_per_pair` flag), and the ground truth also to `<run>/summaries/summaries.tsv`. NLI runs in float32 (decision of 2026-12-09), so the same run gives the same scores on any GPU. Extraction is repeatable since 2026-12-21; what a rebuild of the published ground truth with newer code would change is in `rebuilding-the-ground-truth.md`.
