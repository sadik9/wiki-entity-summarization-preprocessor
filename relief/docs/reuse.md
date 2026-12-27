# Your own RELIEF ground truth: a guide

You have a list of Wikipedia articles and want to know which of their Wikidata facts the articles state. This guide takes you from the list of titles to a finished ground truth.
All commands and figures were tried on one new seed set: 887 Wikipedia "vital articles" that aren't about people (countries, sciences, religions, diseases, …), on the 2023-05-01 data. They are the example throughout.

**Words used here:** a *root* is an article's entity. An *instance* is one fact together with one passage that may state it. A *template* is a sentence such as "{subject} is part of {object}." that the language model checks against the passage. *τ* is the score from which an instance is accepted.

## 1. How far do you want to go?

| | What you do | What we got on the vital articles (test part: precision / recall) | Work |
|---|---|---|---|
| **A** Use it as it is | §4 and §8, with bank `full-v2` and τ 0.63 | 0.70 / 0.68 | no manual work |
| **B** Review templates | also §5 | 0.70 / 0.72 | 215 template rows |
| **C** Label and choose your own τ | also §6 and §7 | 0.83 / 0.49 | also labelling rules and about 1,000 labels |

- **For articles about people** like our first seeds (actors, writers, athletes), A gave 0.89 / 0.93 on our test labels.
- **For other articles, expect less.** We aimed for precision 0.90 with a recall of at least 0.50 and didn't reach it.
- **With A and B you can't see how good the result is.** The run finishes without any warning. Only your own labels tell you (C).
- **In way A you go on even if the templates aren't all reviewed** (§5). RELIEF then uses generated sentences that nobody has checked. Report the coverage.
- Our A used the older bank `full-v1`. `full-v2` includes our review, so you need fewer new rows: in a test with 10 other articles, 83% of the instances were covered and 14 rows were missing.

## 2. What you need

| | |
|---|---|
| Databases | Wikidata graph (Neo4j) and Wikipedia pages (Postgres) from the same date. Ready-made for 2023-05-01: releases [PostgreSQL-1.0.0](https://github.com/msorkhpar/wiki-entity-summarization-preprocessor/releases/tag/PostgreSQL-1.0.0) and [Neo4j-1.0.0](https://github.com/msorkhpar/wiki-entity-summarization-preprocessor/releases/tag/Neo4j-1.0.0). For another date build them with this repository's `README.md` |
| Disk | about 90 GB for both databases, a few GB for the language models and runs |
| GPU | one NVIDIA GPU; 8 GB are enough, but slower (about 40 instance–template pairs per second on an RTX 4060, 300 to 490 on an RTX 4090; the 323 vital articles need about 100,000 pairs per model) |
| Software | Docker with the NVIDIA runtime |

**Once per database** (run from the repository's main folder):

```bash
bash config-files-generator.sh                 # settings (.env) and data folders
bash relief/docker-build.sh                    # the image
docker compose run --rm relief check           # GPU, Postgres and Neo4j must say OK
docker compose run --rm relief titles build    # first: everything else needs it
docker compose run --rm relief anchors build   # link texts of all articles; about 8 minutes with 40 threads
docker compose run --rm relief properties build   # about 9 minutes; needed for review sheets
```

Skip the three `build` commands if somebody has run them on this database already: they delete and rebuild their tables. Without `titles` nothing works, but **without `anchors` the extraction runs and silently finds less**. So check after `extract` (§4) that `manifest.json` in your run's folder says `"anchors_used": true`.

## 3. Where files go

- Everything runs in Docker, from the repository's main folder. **Paste the block below into every new terminal;** it defines `relief` and `RUNS`, which all later commands use.
- The container sees your runs folder (`RELIEF_RUNS_PATH` in `.env`) as **`/runs`**, and nothing else of your disk. Put your own files there and name them `/runs/…`.
- **Folders made by the container belong to root.** You can read them but not write into them. So make your own folder for files you edit, as below.

```bash
relief() { docker compose run --rm relief "$@" < /dev/null; }
RUNS=$(grep ^RELIEF_RUNS_PATH .env | cut -d= -f2); RUNS=${RUNS:-./relief-runs}
```

Once, for your own files and the template banks:

```bash
mkdir -p "$RUNS/my-files" "$RUNS/bank"
cp -rn relief/template-bank/full-v1 relief/template-bank/full-v2 "$RUNS/bank/"      # -n: never overwrites a bank that's there
```

In the examples the run is called `demo`. Choose your own name; a run is a folder in `/runs`.

## 4. Level 1: do the articles have enough facts?

**The list:** a CSV file with the columns `title` and `category`, saved as `my-files/titles.csv`. The category is free and only used to show results by topic.

```csv
title,category
Copenhagen,Geography
Chess,Everyday life
```

```bash
relief seeds from-titles --titles /runs/my-files/titles.csv --seed-set Demo --out /runs/my-files/seeds.csv
relief extract --seeds /runs/my-files/seeds.csv --run-id demo
relief score --run-id demo --bank /runs/bank/full-v2                       # GPU
relief seeds check --run-id demo --bank /runs/bank/full-v2 --reference "" --write-run demo-usable
```

- **`from-titles`** needs exact article titles, such as `Mercury (planet)`. A page like `Mercury`, which only lists meanings, counts as found and gives no facts. Titles it can't find are listed. Correct them, or give the Wikidata id in a column `qid`. While titles are missing, the command ends with exit code 1, but the file is written.
- **`extract`** skips roots with more than 1,000,000 edges (`--max-edges`) and lists them. At this size a root takes about 2 minutes and 2.5 GB of memory. We lost 11 of 887, such as "human" and "United States".
- **`seeds check`** counts the facts each root would get if every candidate were accepted. A root below 10 can't enter a dataset later, whatever you do, so `--write-run` copies only the others into `demo-usable`. We kept 323 of 876. Articles with an infobox do much better (57% kept, against 7% of the others, in a trial run).
  Which roots were dropped, and why, is in `/runs/demo/seed_check_roots.csv`. `--reference ""` switches off a comparison with one of our own runs, which you don't have.
- **Go on if** enough roots are left for your purpose. A usable root has about 60 instances on average. From here on, use `demo-usable`.
- Where the output says *original*, it means the ground truth of the first WikES version, for comparison.

## 5. Level 2: are the templates reviewed?

`seeds check` prints `reviewed_coverage` for the usable roots (`usable_roots` in `/runs/demo/seed_check.json`): the share of instances whose template row was reviewed by a person. **Target: at least 0.99.** `rows_to_review` says how many rows are missing.

If it's lower and you chose way A, go on with §8. Otherwise review the missing rows in a **new version** of the bank:

```bash
relief templates new-version --from /runs/bank/full-v2 --to /runs/bank/demo-v1
relief templates review-sheet --bank /runs/bank/demo-v1 --usage-run demo-usable --scores /runs/demo-usable/scores/roberta_full-v2/pairs.jsonl
cp -n "$RUNS/bank/demo-v1/review_sheet.csv" "$RUNS/my-files/"              # edit this copy; -n never overwrites it
relief templates apply-review --bank /runs/bank/demo-v1 --usage-run demo-usable --sheet /runs/my-files/review_sheet.csv
relief score --run-id demo-usable --bank /runs/bank/demo-v1
```

- **How to judge a row:** [`template-review-guidelines.md`](template-review-guidelines.md), §4 to §6. In short: every sentence must state exactly this relation and never be true without it. RELIEF takes the mean over all sentences of a row, so one bad sentence spoils a row.
- **Save as "CSV UTF-8"**, with a decision (`ok`, `fix` or `generic`) in every row. If something is wrong, `apply-review` lists it and changes nothing.
- **`acceptance.csv`** in the bank's folder shows how much each row accepts. Whoever labels in §6 shouldn't open it.
- **Don't expect too much:** our 215 rows left precision as it was and raised recall by about 2 points (on all labels), which may be chance. Reviewing alone didn't make τ 0.63 fit.

If coverage is at 0.99 already, keep using `full-v2` and skip this section.

## 6. Level 3: labels

Without labels you don't know how good the ground truth is. You need **about 600 to 1,000 labelled instances** and two people.

```bash
relief gold sample --run-id demo-usable                                    # 30 for practice, 300 for both, 700 split
mkdir "$RUNS/my-gold" && cp "$RUNS"/demo-usable/gold/* "$RUNS/my-gold/"    # label these copies; stops if the folder exists already
```

1. **Rules first.** Read [`annotation-guidelines-explained.md`](annotation-guidelines-explained.md); §18 has the rules for articles that aren't about people. Collect the cases it doesn't answer and settle them **before** labelling and before looking at any RELIEF result. We needed 57 extra rules.
2. **`calibration.csv`:** both label the 30 rows, compare, and correct the rules.
3. **The first 300 rows of `annotator_A.csv` and `annotator_B.csv`,** which are the same in both: each labels alone. Leave `key.csv` closed: it shows which facts the first WikES version had. Then check the agreement:
   ```bash
   relief gold report --gold-dir /runs/my-gold --agreement-only
   ```
   **Target:** `kappa` at least 0.80 and `unsure_share` at most 0.05 (`passes: true`). If it fails, settle the rules and label 150 fresh rows: `relief gold second-round --gold-dir /runs/my-gold`.
4. **Differences** go into `adjudication.csv` in the same folder, with the columns `item_id,final_label,final_reason`. The two sheets stay as they were labelled.
5. **The remaining rows,** then the final labels:
   ```bash
   relief gold report --gold-dir /runs/my-gold --run-id demo-usable         # writes gold_labels.csv
   ```

If you use an AI assistant for the labels, check every row yourselves and say so: then κ isn't the agreement of two people working on their own.

## 7. Level 4: choose the setting and τ

**The rule:** the highest recall at precision ≥ 0.90, and it only counts with recall ≥ 0.50. If no τ reaches that, the highest recall among those within one point of the best precision. With equal recall the higher precision decides. It's applied to all settings together: 2 language models × 4 template sets × mean or maximum × with or without a check for contradictions.

**Don't simply take over our τ.** 0.63 belongs to articles about people. On the vital articles it failed, and the rule gave another model and τ 0.99215.

```bash
# scores for all settings (`BANK` = full-v2 or your own version); this replaces earlier scores of the same model and bank
relief score --run-id demo-usable --bank /runs/bank/BANK --baseline-bank /runs/bank/full-v1/before-review --model roberta
relief score --run-id demo-usable --bank /runs/bank/BANK --baseline-bank /runs/bank/full-v1/before-review --model deberta

# choose on 60% of the labels (dev part); the other 40% stay closed
relief evaluate --gold-dir /runs/my-gold --instances /runs/demo-usable/instances.jsonl --seeds /runs/my-files/seeds.csv --stability --out /runs/my-gold/choice \
  --scores /runs/demo-usable/scores/roberta_BANK/pairs.jsonl --scores /runs/demo-usable/scores/deberta_BANK/pairs.jsonl
```

- **`choice/summary.json`, `winner`**, is the setting to use, written `model/bank/templates/mean or max/guard`, with its τ. `reached: false` means that the target was missed: say so when you publish.
- **If the winner ends in `0.5`** (the check for contradictions), take the best setting that ends in `none`: `summarise` has no such check. With us it never made a difference worth having.
- **Look at the errors** in `choice/dev_errors.csv`, and compare the winner with other settings: `relief compare` (options in [`../README.md`](../README.md)).

**When everything is decided, open the other 40%, once:** the same `evaluate` command with `--final` and another `--out`. These are the figures to publish. Don't change anything afterwards.

### Other targets
0.90 and 0.50 are our choice: a ground truth should come with a limit on its wrong facts. Yours may differ (`--precision-target`, `--min-recall`).
- `choice/choices.csv` shows what other targets give for the setting named with `--setting`, `floors.csv` the best precision of every setting if a certain recall must be kept.
- **The highest F1** is another common choice. It treats a wrong fact and a missing one as equally bad. On the vital articles it would have more than doubled the ground truth, with 32% wrong instances instead of 17%.
- Publish the targets with the figures. Ground truths can be compared through the same rule and target, not through the same τ.

## 8. Level 5: the ground truth

```bash
# our result for the vital articles; put in your own setting
relief summarise --run-id demo-usable --bank /runs/bank/BANK --model deberta --templates reviewed_present --aggregation mean --tau 0.99215
relief stats --run-id demo-usable --seeds /runs/my-files/seeds.csv
```

- **`/runs/demo-usable/summaries/summaries.tsv`** is the ground truth: one fact per line with Wikidata ids, its best passage and score. When Wikidata has a fact in both directions (*child* and *father*), it's listed once and `collapsed_from` names the other one. In a few cases a closely related property is merged as well, such as *highest point* into *part of*. `best_per_pair` marks the best fact for each pair of entities, and nothing in this guide needs it.
- The facts also go into the database (`relief_summaries`, by run id). Running `summarise` again replaces them.
- **To try something out,** add `--variant NAME`: it writes only to `summaries/NAME/` and not to the database. Then give `stats` the same `--variant NAME`.
- **For way A** use `--bank /runs/bank/full-v2 --tau 0.63`, without `--model`, `--templates` and `--aggregation`.
- **`stats`** counts the roots with at least 10 facts (lines of `summaries.tsv`), by topic and infobox. **A root below 10 should not enter a dataset;** report how many are left. We had 128 of 323 (40%).
- **`warnings`** in its output names relations of which nearly nothing or nearly everything is accepted. Both deserve a look: the first are often lost because of one sentence, the second pass unchecked. Only relations with at least 100 instances are named; for a small set look at `summaries/acceptance.csv` yourself.

**To read the facts with names,** export them from the database (a `--variant` isn't in there), and read about 50 of them with their passages before you use the ground truth:

```bash
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" --csv' > "$RUNS/my-files/facts.csv" <<'SQL'
SELECT r.label AS article, s.label AS subject, p.property_label AS property, o.label AS object, f.score, f.evidence
FROM relief_summaries f JOIN subjects r ON r.name = f.root JOIN subjects s ON s.name = f.s
     JOIN predicates p ON p.property_id = f.p JOIN subjects o ON o.name = f.o
WHERE f.run_id = 'demo-usable' ORDER BY 1, 3, 4;
SQL
```

## 9. The five levels at a glance

| Level | Measured | Target | If you miss it | Vital articles |
|---|---|---|---|---|
| 1 Facts | facts a root could get | 10 per root | leave the root out now | 323 of 876 roots |
| 2 Templates | share of instances with reviewed templates | 0.99 | review the missing rows in a new bank version | 0.28 with `full-v1`, 0.99 after the review |
| 3 Labels | agreement of two people | κ 0.80, at most 5% unsure | settle the rules, label 150 fresh rows | κ 0.91, none unsure |
| 4 Setting and τ | precision and recall on your labels | 0.90 with recall 0.50 | take the closest τ and say that the target was missed | missed: 0.83 / 0.49 |
| 5 Ground truth | facts per root | 10 per root | leave the root out, report the share | 128 of 323 roots |

**Computing time for the 876 articles** on a server with an RTX 4090: 43 minutes for way A (40 of them for `extract`), 3 minutes more for the scores after a review, 8 minutes for all settings.

**What to publish with your ground truth:** the seeds and how many were left out, the date of the data, the bank, `reviewed_coverage` from `seed_check.json`, κ and how the labels were made, the setting and τ, whether the target was reached, precision and recall on the closed 40% with intervals, and the share of roots with at least 10 facts. The setting, versions and commit are in `summaries/manifest.json` of your run. (The coverage named there belongs to the articles the bank was last reviewed for, not to yours.)

## 10. What we haven't tested

- **Another date of the data.** The bank covers the properties of 2023-05-01. `seeds check` lists `properties_missing_in_bank`; for these RELIEF uses a simple sentence made from the property's name. New templates can be generated (`relief templates generate`), which needs a GPU with much more memory.
- **Roots with more than 1,000,000 edges.**
- **Other languages** than English, and articles about people that aren't like our first seeds.
- **Fewer than about 1,000 labels.** `relief gold label-count` estimates from finished labels how many would have been enough. It uses all labels, so run it only after `--final`.

More on the commands: [`../README.md`](../README.md). What counts as a fact and why: [`ground-truth-policy.md`](ground-truth-policy.md).
