# Template review for the new seed set (bank `full-v2`)

`review_sheet.csv` has 215 rows, one per property and direction, for the run `vital3-v3` (323 vital articles). How to judge a row: `../../docs/template-review-guidelines.md`, §4 to §6. What the properties mean for the labels: `../../docs/annotation-guidelines-explained.md`, §13, §17 and §18.

## What counts
RELIEF fills **all** templates of a row with the two names, asks the language model for each one whether the passage states it, and takes the **mean**. So every template should
- state exactly this property, in this direction, and never be true without it;
- fit most of the pairs in the row. One that fits only a few lowers the score of all the others.

## What to write
Only in the last three columns. `decision` is one of:

| `decision` | Meaning | `corrected_templates` |
|---|---|---|
| `agree` | take Claude's suggestion (`suggested_templates` if the suggestion is `fix`) | leave empty |
| `ok` | keep `usable_templates` as they are | leave empty |
| `fix` | use your own set instead | the full set, separated by ` \| ` |
| `generic` | use only the generic sentence | leave empty |

- **Your own templates only count with `fix`.** With any other decision the import stops and names the row.
- Don't use `ok` where `usable_templates` is empty (rows 50, 125, 136, 138 and 201); the import stops there too.
- **Every row needs a decision:** with all of them, 99.00% of the instances have reviewed templates, just at the threshold of 99%.
- Start with the 20 rows where `look_closely` says `yes` (filter in Excel): there the suggestion is a judgement call, or no good sentence exists.

## Two reviewers
Go through one sheet together, as for `full-v1`. If each of you fills in a copy first, compare them and put the final decision into this file. Only this file is imported.

## New columns
| Column | Content |
|---|---|
| `new_seed_examples` | up to 3 real pairs from the new articles; more useful than `examples`, which are random pairs from the whole graph |
| `suggestion`, `suggested_templates`, `suggestion_reason` | Claude's suggestion, made without looking at any RELIEF result |
| `look_closely` | `yes` for the 20 rows to check first |

"Already reviewed in full-v1" (4 rows): the templates shown are the ones chosen then.

Please don't open `acceptance.csv` in the bank's folder on the server: it shows what RELIEF accepts, and whoever labels the gold set shouldn't know that.

## When you are done
Save as "CSV UTF-8" under the same name, in this folder, and tell Claude. Claude turns `agree` into the suggestion (`fill_agreed.py`; the import itself doesn't know `agree`), imports the sheet into the bank `full-v2` with `templates apply-review`, and checks that the coverage is at least 0.99. Then the sheet is committed.
