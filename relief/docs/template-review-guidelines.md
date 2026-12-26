# RELIEF template bank: review guidelines

Status: **in use** (Phase 2, bank `full-v1`, sheet `template-bank/full-v1/review_sheet.csv`).
Revised 2026-12-08 after Phase 3 round 1: a template may be **narrower** than the property, as long as it implies it
(§5, test 3). The earlier rule "too specific is wrong" removed useful templates such as "has the first name".
Written for a reviewer who has never seen RELIEF. Read sections 1–3 once; afterwards sections 5–7 are enough.

**In one minute.** Each row of the sheet is one Wikidata property in one direction, with a few English sentences
("templates") that a machine wrote to express it. For every row, check that each sentence states **this fact, in this
direction, and is never true for a pair that does not have it**. A sentence may cover only some cases (a first name is
one kind of given name) when the other templates cover the rest. Then write `ok`, `fix` (and the corrected sentences)
or `generic` in the `decision` column. Do not change any other column. 200 rows; stop whenever you like, unfinished
rows simply stay unreviewed.

---

## 1. Background: what a template is and why it needs a human

RELIEF decides which facts from Wikidata are expressed in an entity's Wikipedia article (its lead section and
infobox). A fact is a **triple**: *subject — property → object*, for example *Elvis Presley — spouse → Priscilla
Presley*. The article's own entity is called the **root**.

For every candidate fact, RELIEF has a passage from the article (the **evidence**) and asks a language model trained for
**natural language inference (NLI)**: *does the evidence entail this sentence?* The sentence is the fact, written out in
English with a **template**:

| Part | Example |
|---|---|
| triple | Elvis Presley — spouse → Priscilla Presley |
| template for *spouse* | `{subject} is married to {object}.` |
| sentence to check (the NLI **hypothesis**) | "Elvis Presley is married to Priscilla Presley." |
| evidence (the NLI **premise**) | prose: "Elvis Presley: … In 1967, Presley married Priscilla Beaulieu …"<br>infobox (kept literal): "Elvis Presley's spouse: Priscilla Beaulieu." |
| NLI answer | entailment probability, e.g. 0.97 → the fact is expressed |

`{subject}` and `{object}` are **placeholders**: RELIEF replaces them with the names of the two entities. A bad template
makes every check of that property wrong. A template that reads the fact backwards, or says more than the property
means, produces wrong answers on thousands of articles, so a person checks the most used ones once.

The **template bank** holds templates for all 1,499 properties that occur between entities in the WikES graph, in both
directions. Infobox evidence needs no review: it stays literal ("{root}'s {field}: {value}.", decision 2026-12-04);
only the field names are made readable by a fixed table (`birth_place` → "birth place", `clubs2` → "clubs",
`majorwins` → "major wins").

## 2. Where the templates come from

1. **Generated.** A language model (Qwen3.8-27B, run locally on the `sol` server, deterministic settings) received, for
   each property, its Wikidata label, description, aliases and five real example triples, and wrote three sentences per
   direction. 1,499 properties → 8,994 templates.
2. **Checked automatically.** Every template went through three checks; 7,185 passed all of them:

| Check | Done by | What it tests | Fails when |
|---|---|---|---|
| **format** | simple rules (Python) | the template is a well-formed sentence for its direction | see the table of reasons in §4.8 |
| **direction** | the NLI model | the template reads the property the right way round. Premise: the generic sentence of a real example ("Elvis Presley's place of birth is Tupelo."); hypothesis: the template filled with the same example ("Elvis Presley was born in Tupelo."), and once more with subject and object swapped ("Tupelo was born in Elvis Presley.") | the template scores below 0.5, or the swapped version scores higher. Symmetric properties skip the swap test: those where at least half of the sampled pairs A→B also have B→A (spouse 0.98, sibling 0.99) |
| **agreement** | the NLI model | the template behaves like its sibling templates on real evidence: up to 20 real passages per property and direction, each judged yes/no (yes = probability ≥ 0.5) | it disagrees with the majority of its siblings on more than 30% of the passages (only tested with ≥ 5 passages and ≥ 2 siblings) |

3. **Generic fallback.** Every property also gets one sentence built mechanically from its label (§4.9). It is used
   wherever no template passes.

**Why a human is still needed.** The checks catch broken sentences, backwards readings and outliers. They do **not**
reliably catch sentences that are *too loose* ("is the parent of" for *father*) or *say something else* ("is
distributed by" for *record label*), and the NLI model hardly notices which entity comes first. Judging what a property means is
the reviewer's job.

## 3. Which rows are in the sheet, and in which order

The sheet does not list all 1,499 properties. It lists the ones that matter most, measured on a **usage run**: RELIEF's
candidate extraction (steps R1–R4) on **2,457 articles**, the 1,457 seed entities of the four WikES datasets plus 1,000
random articles. That run produced **87,619 candidate instances**. An *instance* is one candidate fact together with one
piece of evidence in which the other entity is mentioned (one sentence, or one infobox field). Every instance will
need a template.

Each row is one **(property, direction)**, sorted by how many of those instances it accounts for. The sheet stops when
the rows together cover 99% of all instances: **200 rows** (170 properties). The remaining 1% is spread over 262 more
rows; those keep their automatically checked templates and are reported as unreviewed.

## 4. The columns, one by one

You only write in `decision`, `corrected_templates` and `note` (§4.11–4.13). Everything else is information.
Row numbers in this guide are the row numbers Excel shows: row 1 is the header, so the 200 entries are rows 2–201.

### 4.1 `property_id`
The Wikidata identifier, e.g. `P26`. `https://www.wikidata.org/wiki/Property:P26` shows the property's page with its
full definition and usage notes, which helps with unclear cases.

### 4.2 `label`
The property's English name on Wikidata, e.g. *spouse*, *member of sports team*, *notable work*.

### 4.3 `description`
Wikidata's one-line definition, the most precise statement of what the property means. Read it when the label is
ambiguous. Example, P54 *member of sports team*: "sports teams or clubs that the subject represents **or represented**"
(past included).

### 4.4 `direction`: is the article about the subject or the object?
| Value | The root (the article's entity) is the … | Templates must start with | Example (P161 *cast member*: film — cast member → actor) |
|---|---|---|---|
| `forward` | **subject** of the triple | `{subject}` | the article is about the **film**: "{subject} features {object} in its cast." |
| `inverse` | **object** of the triple | `{object}` | the article is about the **actor**: "{object} appears in {subject}." |

The sentence starts with the root because the evidence is about the root. The same property can therefore appear
twice, once per direction (P26 *spouse* is in rows 14 and 15). The two rows are reviewed separately.

### 4.5 `instances`
How many of the 87,619 candidate instances of the usage run (§3) belong to this property and direction. It measures how
often RELIEF will use this row's templates. Row 2, P161 *cast member* inverse: **7,047** instances, i.e. actors'
articles mentioning films they appeared in.

### 4.6 `cumulative_share`
The running total of `instances`, from the top of the sheet down to this row, as a share of all 87,619 instances. It is
**not** a share of the database and **not** a share of properties.

| Row | instances | cumulative_share | Meaning |
|---|---|---|---|
| 2: P161 cast member, inverse | 7,047 | 0.0804 | 7,047 / 87,619: this row alone covers 8.04% of all instances |
| 3: P106 occupation, forward | 6,437 | 0.1539 | (7,047 + 6,437) / 87,619: rows 2–3 together cover 15.39% |
| 201: the last row | | 0.9901 | the whole sheet covers 99.01% |

Use it to see how far you have come: after the row with 0.80, four fifths of all future checks use reviewed templates.

Why instances and not the number of edges in the graph? A template only matters when RELIEF uses it. P684 *ortholog*
has 4.3 million edges in the graph but almost never appears in article text, so it has no row here.

### 4.7 `usable_templates`
The machine-written templates (§2.1) for this row's direction that **passed all three automatic checks**, separated by
` | `. These are what RELIEF uses for the row unless you change them. Empty in 6 rows: then only the generic sentence
is used (see §6, P607).

### 4.8 `rejected_templates`
Templates that the same model wrote for this direction but an automatic check rejected. Nobody rejected them by hand.
The reason is in brackets:

| Reason | Meaning | Example from the sheet |
|---|---|---|
| `[wrong_start]` | starts with the wrong placeholder for the row's direction. Often a correct sentence filed under the other direction | P161 inverse: "{subject} includes {object} as an actor." (should start with the actor, `{object}`) |
| `[placeholders]` | `{subject}` or `{object}` is missing or used twice | P1346 *winner*: "{subject} is the winner of the competition." (no `{object}`) |
| `[unknown_placeholder]` | contains another placeholder such as `{year}` | |
| `[no_period]`, `[several_sentences]` | not exactly one sentence ending with a period | |
| `[digits]`, `[too_long]` | contains a number, or more than 16 words | |
| `[duplicate]` | the same sentence as an earlier template | |
| `[nli]` | failed the **direction** or the **agreement** check (§2; the sheet does not say which) | P800 *notable work* forward: "{subject} is the author of {object}." |

A rejected template is not necessarily wrong. P6379 *has works in the collection*: all three templates were rejected
by `[nli]`, probably because the check's premise, the generic sentence, is broken for this label (§4.9). If you think a
rejected template is right, copy it into `corrected_templates` with decision `fix`.

### 4.9 `generic`
The fallback sentence, built mechanically from the label:

| Label type | Form | Example |
|---|---|---|
| noun | `{subject}'s <label> is {object}.` | P26 spouse: "{subject}'s spouse is {object}." |
| ends with a preposition (of, in, by, for, …) | `{subject} is <label> {object}.` | P1344 participant in: "{subject} is participant in {object}." |

It is used when a row has no usable template, for every property outside the bank (e.g. a new property in a later
Wikidata dump), and as the comparison baseline in Phase 3 (gold-set test: generic only vs. generated vs. reviewed
templates). RELIEF therefore never stops for lack of a template. It always starts with `{subject}`, also in inverse
rows, and reads clumsily for some labels: P6379 gives "{subject}'s has works in the collection is {object}.", which is
not English. In such rows prefer `fix`.

### 4.10 `examples`
Up to three real triples of this property, written **subject -> object**, separated by `; `. They are random edges of
the property from the whole Wikidata graph, with their English Wikidata labels, the same kind of labels as
`subject_label` and `object_label` in the gold-set annotation files. They are **not** annotation items and not taken
from the usage run. They show what kinds of things the subject and the object are. The examples belong to the
property, so both directions of a property show the same ones.

**Always subject -> object, also in inverse rows.** P161 inverse, example `Neviditelní -> Jiří Bartoška`: subject =
the film *Neviditelní*, object = the actor *Jiří Bartoška*. The template "{object} appears in {subject}." reads
"Jiří Bartoška appears in Neviditelní."

### 4.11 `decision`: your verdict (§5)
`ok`, `fix` or `generic`; empty = not reviewed yet.

### 4.12 `corrected_templates`: only with `fix`
The complete set of templates to use for this row, separated by ` | ` (space, vertical bar, space). It **replaces**
the usable templates entirely, so copy the good ones you want to keep. Rules (checked when the sheet is imported; a
violation is reported with its line number):
- `{subject}` and `{object}` exactly once each, spelled exactly like that, with curly braces;
- starts with `{subject}` in `forward` rows and with `{object}` in `inverse` rows;
- one sentence, ending with a period; no digits; at most 16 words.

### 4.13 `note`
Free text: why you decided as you did, doubts, anything to discuss. Optional, but useful for `fix` and `generic`.

## 5. How to review one row

1. **Understand the property.** Read `label` and `description` (and the Wikidata page if unclear), and look at the
   `examples`.
2. **Find the root.** `forward`: the root is the subject; `inverse`: the root is the object (§4.4).
3. **Test each usable template.** Fill it in with each example and read the sentence aloud. Ask:
   - **Right direction?** The sentence must say the property from the subject's side. P19 *place of birth*,
     `Antonio Marchesi -> Rome`: "Antonio Marchesi was born in Rome." ✔; "Rome was born in Antonio Marchesi." ✘.
   - **Never true without the fact?** (the main test) Could the sentence be true for a pair that does **not** have
     this property? Then drop it. P17 *country*: "{subject} belongs to {object}." also fits ownership or membership ✘.
     P264 *record label*: "{subject} is distributed by {object}." (a distributor is not a label) ✘. P22
     *father*: "{object} is the parent of {subject}." (a mother is a parent too) ✘. Judge the sentence **with the
     object filled in**: the object of P106 *occupation* is always an occupation, so "{subject} is a {object}."
     ("Elvis Presley is a singer.") does state the occupation ✔.
   - **Narrower is fine.** A sentence may cover only some cases of the property, as long as it **implies** it:
     P735 *given name*: "{subject} has the first name {object}." misses middle names, but every first name is a given
     name ✔. P1344 *participant in*: "{subject} competes in {object}." misses exhibitions, but competing is taking part ✔.
     The templates of a row work together: in the setting in use, a fact's score is the **mean** over all templates of
     the row. (Under the other tested setting, "max", one entailed template is enough.) So a narrow template may stay if
     it fits most of the pairs in the row; one that fits only a few lowers the score of all the others. (Phase 3 measured
     it for "max": for first names, the NLI model
     accepted "has the first name" at 0.99 where it gave "has the given name" 0.003.)
   - **Covered together?** Look at the examples: does at least one template fit each kind (people and teams,
     competitions and exhibitions)? If not, add a broader template.
4. **Apply the past-tense rule (§5.1).**
5. **Decide** (§5.2) and, for `fix`, write the corrected set.

Do **not** judge grammar details that do not change the meaning: "works as a {object}" becomes "works as a actor" for
*actor*; NLI models ignore such slips. Do not judge whether the examples are true in reality.

### 5.1 The past-tense rule
Past facts count as expressed (annotation guidelines §10): a former spouse or a past club is a true triple, and
Wikipedia mostly writes about people in the past tense ("He played for Napoli from 1984 to 1991."). NLI models can be
strict about tense: present-tense templates alone may miss such evidence.

**For relations that can end, keep or add at least one past-tense template.** Test: *could this fact be over by now?*
Typical cases: spouse, unmarried partner, member of sports team, employer, member of (an organisation), member of
political party, position held, record label, residence, occupation, country of citizenship.

P54 *member of sports team*, forward → `fix`:
`{subject} plays for {object}. | {subject} played for {object}. | {subject} is a member of {object}.`

Facts that cannot end (place of birth, father, author of a book) need nothing extra. Whether the past-tense templates
help is measured in Phase 3 on the gold set.

### 5.2 The three decisions
| decision | When | What else to write |
|---|---|---|
| `ok` | every usable template passes the tests of §5 and the past-tense rule is met | nothing |
| `fix` | at least one usable template is wrong, a past-tense template is missing, there are no usable templates and you can write good ones, or a rejected template is actually right | `corrected_templates`: the full set to use (§4.12) |
| `generic` | no wording is better than the generic sentence, and the generic sentence is correct English | nothing |

When in doubt between `ok` and `fix`, choose `fix` and keep only the templates you are sure of. Two good templates are
better than three with one doubtful.

## 6. Worked examples (real rows of `full-v1`)
The decisions below are illustrations of the rules, not instructions; the reviewer decides.
They date from before the mean rule was written down (§5): some keep a narrow template that fits only a few pairs.

| Row | Property, direction | Usable templates | Possible decision |
|---|---|---|---|
| 2 | P161 cast member, inverse | {object} appears in {subject}. \| {object} is part of the cast of {subject}. | `ok`: both say that the actor was in the cast; casting is not something that ends |
| 3 | P106 occupation, forward | {subject} is a {object}. \| {subject} works as a {object}. \| {subject} has the occupation of {object}. | `fix`: keep all three and add `{subject} worked as a {object}.` (occupations can end → past tense; "is a" is fine because the object is always an occupation) |
| 7 | P54 member of sports team, forward | {subject} is a member of {object}. \| {subject} plays for {object}. \| {subject} is part of the {object} team. | `fix`: `{subject} plays for {object}. \| {subject} played for {object}. \| {subject} is a member of {object}.` (past tense; "the Taranto Sport team" is clumsy) |
| 10 | P800 notable work, forward | {subject} is known for the work {object}. \| {subject} created the notable work {object}. | `ok`: "created the notable work" is narrower (it misses roles and commissioned works) but implies the property; "is known for the work" covers the rest |
| 15 | P26 spouse, forward | {subject} is married to {object}. \| {subject} and {object} are spouses. \| {subject} has {object} as their spouse. | `fix`: keep all three, add `{subject} was married to {object}.` |
| 17 | P1344 participant in, forward | {subject} is a participant in {object}. \| {subject} takes part in {object}. \| {subject} competes in {object}. | `fix`: `{subject} is a participant in {object}. \| {subject} took part in {object}. \| {subject} competes in {object}.` ("competes" misses exhibitions such as the 2nd example, but competing implies taking part; the other two cover exhibitions) |
| 32 | P264 record label, forward | {subject} is signed to {object}. \| {subject} releases music through {object}. \| {subject} is distributed by {object}. | `fix`: `{subject} is signed to {object}. \| {subject} was signed to {object}.` (a distributor is not a label) |
| 46 | P607 conflict, forward | *(none)*; rejected: {subject} fought in {object}. [nli] \| {subject} participated in {object}. [nli] \| … | `fix`: `{subject} took part in {object}. \| {subject} fought in {object}.` ("fought" misses non-combatants such as the 1st example, Francine Agazarian, an agent; "took part in" covers them) |
| 96 | P6379 has works in the collection, forward | *(none)*; rejected: {subject} has works in the collection of {object}. [nli] \| … | `fix`: `{subject} has works in the collection of {object}.` (the rejection came from the broken generic premise, §4.8) |
| 152 | P1346 winner, forward | *(none)*; all rejected `[placeholders]` | `fix`: `{subject} was won by {object}.` Example `1970 Campeonato Paulista -> São Paulo FC`: the subject is the **competition**, so the sentence must start with it |

## 7. Practical notes
- **Opening:** the file is UTF-8 with a byte-order mark, so Excel shows names like *Jiří Bartoška* correctly. LibreOffice:
  choose UTF-8 and comma as separator.
- **Editing:** write only in `decision`, `corrected_templates`, `note`. Do not delete, insert or reorder columns. Sorting
  or filtering rows is fine.
- **Saving:** keep the name and folder (`template-bank/full-v1/review_sheet.csv`). In Excel use *File → Save As →
  "CSV UTF-8 (Comma delimited)"*. A semicolon-separated file (some regional settings) is also accepted.
- **Partial review:** allowed at any time. Work from the top; the `cumulative_share` of your last row is your coverage.
  The Phase 2 target is all 200 rows (99%).
- **Commit:** the sheet stays uncommitted while you work; it is committed with the review.

## 8. After the review
The sheet is copied into the bank's run folder on `sol` and imported:

    relief templates apply-review --bank /runs/bank/full-v1 --usage-run usage-v1

- Every row with a decision is marked `reviewed` in `bank.tsv`. `fix` replaces the row's generated templates with yours
  (source `reviewed`); `generic` switches the generated ones off.
- If a row has an unknown decision or a corrected template that breaks a rule of §4.12, the import lists it with its line
  number and writes **nothing**. Fix the sheet and import again; importing twice is safe.
  A sheet in another folder is given with `--sheet`; for a top-up review work on a new bank version (`templates new-version`).
- The **reviewed coverage** (the share of the usage run's instances whose row was reviewed) is written to the bank's
  `manifest.json`. Phase 2 is complete at ≥ 99%.

### 8.1 Top-up: templates the review removed (2026-12-08)
Phase 3 round 1 showed that the old rule "too specific is wrong" removed useful templates (§5, tests 2–3). The sheet
`template-bank/full-v1/removed_review.csv` lists every generated template that a `fix` or `generic` decision removed
(189 templates in 126 rows), one per line. Decide each one again with the corrected rule, **without looking at gold-set
scores**:

| Column | Meaning |
|---|---|
| `row`, `property_id`, `label`, `description`, `direction`, `examples` | as in `review_sheet.csv` (§4) |
| `removed_template` | the template in question |
| `templates_now` | the row's templates after your review; a kept template is added to these |
| `original_note` | your note from the review |
| `suggestion`, `suggestion_reason` | Claude's reading under the corrected rule; only a suggestion |
| `decision` | **yours:** `keep` (it implies the property) or `drop` (it can be true without the property, or makes no sense) |
| `note` | optional |

Every line needs a decision. Then:

    relief templates merge-removed --sheet template-bank/full-v1/review_sheet.csv --removed template-bank/full-v1/removed_review.csv

adds the kept templates to `corrected_templates` (a `generic` row becomes `fix`), and the sheet is imported again with
`apply-review` as above.

## 9. Questions and answers
**Does `cumulative_share` say how often a property occurs in the database? Is 0.0804 "8 of 100 properties"?**
No. It is the share of the usage run's 87,619 candidate instances covered by this row and all rows above it (§4.6).
0.0804 means: 8.04% of all instances need this row's templates.

**Were the usable templates written by Qwen3.8-27B?** Yes, and they passed all three automatic checks (§2, §4.7).

**Who rejected the rejected templates, and why?** The same model wrote them; the automatic checks rejected them. The
bracket gives the reason (§4.8). No person was involved.

**What is the generic sentence for?** It is the fallback: built from the label in one of two forms (§4.9), used when no
template passes or a property is not in the bank, so RELIEF never stops for a missing template. In Phase 3 it is also
the baseline when generic-only, generated and reviewed templates are compared on the gold set (precision and recall
over the decision threshold).

**Are the examples the same as `subject_label` / `object_label` in the annotation files?** The same kind of labels
(English Wikidata labels), but other triples: random edges of the property from the whole graph, always written
subject -> object (§4.10).

**What about infobox evidence?** It stays literal ("Elvis Presley's spouse: Priscilla Beaulieu."). There is no second
sheet to review (decision 2026-12-04).
