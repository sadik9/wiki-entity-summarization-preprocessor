# RELIEF template bank: review guidelines

Status: **in use** (Phase 2, bank `full-v1`). The template bank turns a Wikidata statement into an NLI hypothesis
(R5). Generated templates pass automatic checks (format, direction, paraphrase agreement); this review is the human check
on top (RELIEF-plan §4: reviewed templates must cover >= 99% of candidate instances).

## Files
| File | Rows | Contents |
|---|---|---|
| `template-bank/<bank>/review_sheet.csv` | one per (property, direction), most used first, until 99% of the usage run's instances | templates for R5 hypotheses |
| `template-bank/<bank>/phrasings_review.csv` | one per (infobox template, field), most used first | reworded infobox premises (Plan A) |

Fill in only `decision` and, where needed, `corrected_templates` / `corrected_phrasing` and `note`. Leave a row's
decision empty if you have not reviewed it.

## The question for every row
Does the sentence state **exactly this fact, in this direction, and nothing more**? Check it against the `examples`.

- `forward` rows: the sentence starts with `{subject}`; `inverse` rows: with `{object}` (the root comes first in R5).
- Too specific is wrong: *notable work* is not "created" (it can be a role), a *record label* is not a "distributor",
  *participant in* is not "competes in", *cast member* is not "stars in".
- Too loose is wrong: "{subject} is a {object}." for *occupation* also fits any class membership.

## Decisions
| Sheet | `ok` | `fix` | third option |
|---|---|---|---|
| templates | the usable templates are right | write the templates to use in `corrected_templates`, separated by ` \| `; `{subject}` and `{object}` once each, one sentence ending with a period | `generic`: use only the generic sentence (column `generic`) |
| phrasings | the phrasing is right | write it in `corrected_phrasing`: starts with `{root}`, contains `{value}` once, one sentence | `literal`: keep the literal premise "{root}'s {field}: {value}." |

Example (template sheet): P800 *notable work*, forward, usable "{subject} is known for the notable work {object}. |
{subject} created the notable work {object}." → `fix`, corrected_templates
"{subject} is known for the notable work {object}.", note "created ≠ notable work".

Example (phrasings sheet): `infobox person | children`, phrasing "{root} has {value} children." with values such as
"Harilal; Manilal" and "4, including Ruthanna" → `literal` (the field holds names and counts).

## Afterwards
`relief templates apply-review --bank /runs/bank/<bank> --usage-run <run>` reads both sheets (copied into the bank's run
folder) into `bank.tsv` / `phrasings.tsv`. Rows with an unknown decision or a corrected entry that fails the format check
are listed with their line number, and nothing is written until all are valid. The reviewed coverage is recorded in the
bank's `manifest.json`.
