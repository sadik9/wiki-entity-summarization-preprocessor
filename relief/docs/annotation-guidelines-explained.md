# RELIEF gold set: annotation guidelines, explained for newcomers

**This is the main guideline for labelling** (since 26 December 2026). It explains every step for someone who has never
worked with Wikidata, Wikipedia infoboxes or annotation projects. If anything here seems to disagree with
`ground-truth-policy.md`, the policy decides, and please tell the project lead so this guide can be fixed. The shorter
`annotation-guidelines.md` isn't updated any more.

All examples below use rows that are **not** in your annotation sheets, so that reading this guide doesn't influence your
answers on real items. The example sentences are shortened or made up for illustration; those in §18 are real.

**Contents**
1. What this project is, in two minutes
2. Words you'll meet
3. What you receive and what you hand back
4. Every column of the sheet, explained
5. The one question you answer
6. Reading a triple: the most important skill
7. Step-by-step procedure for one row
8. The three labels
9. The five reasons for `no`
10. Prose evidence: things to watch
11. Infobox evidence: things to watch
12. Name triples (given name, family name, …)
13. Common properties and how to read them
14. Traps that catch most beginners
15. Working with the spreadsheet
16. How the sheets are organised, and what happens after you finish
17. Questions settled before the calibration round
18. Rules for articles that aren't about people
19. One-page checklist

---

## 1. What this project is, in two minutes

**Entity summarization** means picking, out of the many facts known about a person or thing, the few that summarise it.
Researchers test their summarization methods on a **benchmark**: a fixed collection of entities, each with the facts
the method could choose from and a **ground truth**, i.e. the set of facts that count as a correct summary.

The benchmark we work on is **WikES**. Its facts come from **Wikidata** (a large database of facts) and its ground truth
was decided by an automatic program that looked at the entity's **Wikipedia** article. That program had flaws, so we
built a new one called **RELIEF**. RELIEF's rule is simple:

> A fact about an entity belongs to its summary **if and only if the beginning of the entity's Wikipedia article
> (the opening paragraphs and the infobox) states that fact.**

RELIEF decides this automatically, using text matching and a language model. **Your job is to check, by hand, whether
RELIEF and the old program get it right.** Your labels are used for two things:

1. **Measuring quality:** how often RELIEF's decisions agree with a careful human reader.
2. **Setting a threshold (τ, "tau"):** the language model gives each fact a confidence score between 0 and 1. Your labels
   tell us which cut-off score best separates facts that are stated from facts that aren't.

You do **not** see RELIEF's score or decision, and that is deliberate: otherwise you might be influenced by it.

**What you are *not* asked:** whether a fact is *important*, *interesting* or *true*. Only whether the text you are
shown *says* it. This is the most common misunderstanding, so it is repeated in §5 and §14.

---

## 2. Words you'll meet

| Word | Meaning | Example |
|---|---|---|
| **Wikidata** | A free database of facts, run by the same organisation as Wikipedia. Every thing (person, city, film, profession, …) is an *item*. | — |
| **Item / entity** | One thing in Wikidata. Has an English **label** (its name) and a short description. | *Marie Curie*; *Nobel Prize in Physics*; *physicist* |
| **QID** | The ID of an item: "Q" plus a number. Not shown in your sheet, but you may see it if you look an item up. | Marie Curie = Q7186 |
| **Property** | A kind of relation between items, also with an ID ("P" plus a number) and a label. | *place of birth* (P19), *spouse* (P26) |
| **Triple / statement / fact** | One fact in Wikidata: *subject* – *property* – *object*. | Marie Curie – place of birth – Warsaw |
| **Subject** | The item the fact is *about* (the one that "has" the property). | Marie Curie |
| **Object** | The value of the property. | Warsaw |
| **Root** | The entity whose Wikipedia article we are reading. In every row the root is either the subject or the object of the triple. | Marie Curie (we read her article) |
| **Wikipedia article** | The encyclopedia page about the root. | the "Marie Curie" article |
| **Lead (lead section)** | The opening paragraphs of an article, before the first heading. | "Marie Salomea Skłodowska-Curie (7 November 1867 – 4 July 1934) was a Polish and naturalised-French physicist …" |
| **Infobox** | The box at the top right of many articles that lists key facts in *field: value* form. | `Born: Maria Salomea Skłodowska, 7 November 1867, Warsaw` |
| **Evidence** | The piece of text you judge: one lead sentence, or one infobox field with its value. | — |
| **Mention** | The words in the evidence that RELIEF believes refer to the *other* entity of the triple (the one that is not the root). | "Warsaw" |
| **Ground truth** | The set of facts that count as the correct summary of the root. | — |
| **Gold set** | The collection of rows that humans (you) label. The "gold standard" against which the programs are measured. | your sheets |
| **Annotator** | A person who labels the gold set: you. | — |
| **Calibration round** | A small first batch (30 rows) that both annotators label and then discuss, before the main work. | — |
| **Overlap** | Rows given to *both* annotators, to measure how well you agree. You won't know which rows these are. | — |
| **Cohen's κ (kappa)** | A number between −1 and 1 that measures agreement between two annotators, corrected for agreement by chance. 1 = perfect. | — |

---

## 3. What you receive and what you hand back

You receive one CSV file (a spreadsheet saved as plain text):

| File | Who labels it | Rows |
|---|---|---|
| `calibration.csv` | both annotators, first | 30 |
| `annotator_A.csv` | annotator A | 650 |
| `annotator_B.csv` | annotator B | 649 |

The folder also contains `key.csv` and `sample.json`. **Never open them.** They contain the answers' bookkeeping (which
rows are shared, what the old program decided) and would bias your labels.

You hand back **the same file**, with three columns filled in: `label`, `reason` and `note`. Do not change anything
else (see §15).

---

## 4. Every column of the sheet, explained

The sheet has 15 columns. The first 12 are information for you; the last 3 are for your answers.

### `item_id`
A unique, stable ID for the row, such as `G0417`. It's how your answers are matched up with everything else, so
**never edit it**. The numbers have no meaning; rows are in a random order on purpose.

### `root_label`
The name of the entity whose Wikipedia article the evidence comes from. When the evidence says "he", "she", "it",
"they" (for a band) or uses a short form of the name ("Curie"), it means the root unless the text clearly says
otherwise.

### `subject_label`
The English Wikidata name of the triple's **subject**: the item the fact is about. It is either the root or another
entity. Labels are exactly as Wikidata has them, so they may look formal or unusual (e.g. *United States of America*
rather than "the US", or *2005 French Open – men's singles* for one specific tournament).

### `predicate_label`
The name of the Wikidata **property** (also called the predicate): the kind of relation. Examples: *place of birth*,
*employer*, *member of sports team*, *cast member*, *given name*. How to read it is explained in §6 and §13.

### `object_label`
The English Wikidata name of the triple's **object**: the value of the property. Again either the root or another
entity.

**Together, `subject_label` – `predicate_label` – `object_label` is the triple you judge.** The direction matters: the
subject is always first.

### `predicate_description`
Wikidata's own one-line definition of the property. Use it whenever you are unsure what a property means. Some
descriptions contain guidance for Wikidata editors (e.g. "see also P39 for …"); you can ignore those parts. Two useful
examples:

| Property | Description (shortened) | What it tells you |
|---|---|---|
| *occupation* | "occupation of a person; see also field of work, position held" | the person's job or profession, not their topic |
| *field of work* | "specialization of a person or organization; see P106 for the occupation" | the area or topic they work in; a job title that names an area also expresses it ("singer" → *singing*, §17) |

### `evidence_type`
Either `prose` or `infobox`.
- `prose`: the evidence is one sentence from the lead section.
- `infobox`: the evidence is one infobox field and its value, written as `field: value`.

Both kinds count as statements. The difference matters only for how you read them (§10 and §11).

### `evidence`
**The text you judge.** For `prose`, one sentence from the lead, as it was in the Wikipedia version of **1 May 2023**
(not today's version). For `infobox`, one field and its value, with several values separated by `;`, for example
`occupation: Singer; songwriter; actor`.

Formatting such as bold, links, footnotes and citation markers has been removed. References, footnotes and image
captions are never shown, because they are not evidence under our rules.

### `context`
The sentence **before** the evidence sentence, to help you understand it (e.g. who "she" is, or which event "that
year" refers to).
- It is **empty** when the evidence is the first sentence of the article, or an infobox field. That is the case in
  about half the rows; it is normal.
- **The context counts as evidence together with the evidence column.** Read the two as one short passage. If the
  fact is clear only when you read both together, the answer is `yes`.

### `mention`
The exact words in the evidence that RELIEF matched to the triple's **other** entity: the object if the root is the
subject, or the subject if the root is the object. It shows you *where* RELIEF looked. It is a hint, not a verdict:
- A correct-looking mention does **not** mean the triple is stated (the relation can still be wrong).
- Check that the mention really refers to the triple's entity. If it refers to something else with a similar name,
  and the passage doesn't state the fact in other words, the answer is `no` (`wrong_entity`).
- **What you judge is the fact, not the mention.** If the mention points at the wrong words but the passage states
  the triple elsewhere, the answer is `yes` (§17).
- In infobox rows the mention can be very short, such as a year (`2005`). This happens because in the article that year
  is a link to a specific event page (e.g. "2005" linking to the 2005 tournament the person played in).

### `found_by`
**How** RELIEF found the mention. You don't need to judge this column, but it tells you how much to trust the
mention's identity:

| Value | Meaning | How careful to be about *which* entity is meant |
|---|---|---|
| `link` | In the article, these words are a hyperlink to the entity's own Wikipedia page. | Low risk: the article's author pointed to exactly this entity. The relation can still be wrong. |
| `label` | The words are exactly the entity's Wikidata name, but not linked. | Check: the same words could name something else. |
| `title` | The words are exactly the entity's Wikipedia article title, but not linked. | Check, as for `label`. |
| `redirect` | The words are an alternative title that Wikipedia redirects to the entity's page (e.g. "U.S." → United States). | Check, as for `label`. |
| `anchor` | The words are a phrase that other Wikipedia articles often use as link text for this entity (e.g. "actress" is often linked to *actor*). | Check most carefully: the phrase is only *usually* used for this entity. |
| `name` | Special rule for name triples (given name, family name, …): the name part was found in the article's first sentence or in an infobox name field (§12). | Check that the name part belongs to the root's own name. |

### `wikipedia_url`
A link to the root's article, in the form `https://en.wikipedia.org/?curid=<page number>`. Use it **only** to resolve a
genuine doubt about *which* entity is meant. Two warnings:
- It opens **today's** article, which may differ from the 2023 text you are judging. The `evidence` column is what
  counts. To see the 2023 version, use "View history" on the page and open a revision from around 1 May 2023.
- Text elsewhere in the article (later sections, captions, footnotes) is **not** evidence. Finding the fact further down
  the page does not make the answer `yes`.

### `label` (you fill in)
Exactly one of `yes`, `no`, `unsure` (lower case, no spaces). See §8.

### `reason` (you fill in when `label` is `no`)
Exactly one of `wrong_entity`, `not_about_root`, `wrong_direction`, `wrong_relation`, `not_stated`. See §9. Leave it
empty when the label is `yes` or `unsure`.

### `note` (you fill in when useful)
Free text. **Required** when the label is `unsure` (say why). Optional, but welcome, for borderline `yes` or `no`
decisions: a short note helps a lot when the two annotators compare their labels later.

---

## 5. The one question you answer

For every row, answer exactly this:

> **Does the evidence (with its context) express this triple, in this direction, about these entities?**

"Express" means: a careful reader who sees **only** this evidence would accept the triple as **stated or directly
implied**.

| You should **not** ask | Why not |
|---|---|
| "Is this fact important enough for a summary?" | Importance isn't the rule. If the lead states it, it belongs. |
| "Is this fact true?" | We measure what the text says. A wrong fact that the text states is `yes`; a true fact the text doesn't state is `no`. |
| "Do I know this from somewhere else?" | Outside knowledge is not allowed. Judge only the evidence and context. |
| "Is it stated further down in the article?" | Only the lead and the infobox count, and of those only the row's evidence and context. |

---

## 6. Reading a triple: the most important skill

Most beginner mistakes come from reading the triple the wrong way round. Use this rule every time:

> **Read every triple as "*subject*'s *property* is *object*".**
> The property describes the subject; the object is its value. The connection means "has", never "is".

### 6.1 Properties that are nouns: add "'s"
| Triple | Correct reading | Wrong reading |
|---|---|---|
| Marie Curie – spouse – Pierre Curie | "Marie Curie's spouse is Pierre Curie" | — |
| Marie Curie – father – Władysław Skłodowski | "Marie Curie's father is Władysław Skłodowski" | ~~"Marie Curie is the father of …"~~ |
| Irène Joliot-Curie – mother – Marie Curie | "Irène Joliot-Curie's mother is Marie Curie" | ~~"Irène is the mother of Marie"~~ |
| Lionel Messi – employer – … | "Messi's employer is …" | ~~"Messi is the employer of …"~~ |
| Hey Jude – performer – The Beatles | "Hey Jude's performer is The Beatles" | — |
| Casablanca – director – Michael Curtiz | "Casablanca's director is Michael Curtiz" | ~~"Casablanca directed Michael Curtiz"~~ |

### 6.2 Properties that are verb phrases: read them straight
| Triple | Reading |
|---|---|
| Lionel Messi – member of sports team – FC Barcelona | "Messi is/was a member of the sports team FC Barcelona" |
| Marie Curie – educated at – University of Paris | "Marie Curie was educated at the University of Paris" |
| Frida Kahlo – influenced by – Diego Rivera | "Frida Kahlo was influenced by Diego Rivera" |
| Marie Curie – award received – Nobel Prize in Physics | "Marie Curie received the award Nobel Prize in Physics" |
| Lionel Messi – participant in – 2022 FIFA World Cup | "Messi was a participant in the 2022 FIFA World Cup" |

### 6.3 The root can be the object
In about a third of rows the root is the **object**. The reading rule doesn't change:
- Root = Michael Curtiz. Triple: *Casablanca – director – Michael Curtiz*. Read: "Casablanca's director is Michael
  Curtiz". Evidence from Curtiz's article: "He is best known for directing *Casablanca* (1942)." → `yes`.

### 6.4 Inverse statements count
Wikidata often stores a fact from either side (*child* on the parent, *father*/*mother* on the child). If the evidence
states the fact **from the other side**, the triple is still expressed:
- Triple: *Irène Joliot-Curie – mother – Marie Curie*. Evidence (Marie Curie's article): "Her daughter Irène
  Joliot-Curie also won a Nobel Prize." Marie's daughter is Irène, so Irène's mother is Marie → `yes`.

### 6.5 How to tell "inverse" (yes) from "wrong direction" (no)
Ask: *after reading the triple with the rule, is the sentence I get true according to the evidence?*
- *Marie Curie – father – Władysław Skłodowski* with evidence "her father, Władysław, taught mathematics" → "Marie's
  father is Władysław" → true → `yes`.
- *Władysław Skłodowski – father – Marie Curie* with the same evidence → "Władysław's father is Marie" → false, but
  swapping gives a true sentence → `no`, `wrong_direction`.

---

## 7. Step-by-step procedure for one row

1. **Read the triple aloud with the rule** from §6. Check `predicate_description` if the property is unfamiliar.
2. **Read the context, then the evidence**, as one passage. Note who "he/she/it" is (normally the root).
3. **Find the mention** in the evidence. Ask: does it really refer to the triple's other entity? If not, look for the
   entity elsewhere in the passage before deciding: the fact counts wherever in the evidence it is stated.
4. **Ask the one question** (§5): does the passage state or directly imply the triple, in this direction?
   - Yes, directly or as its inverse → `yes`. Done.
5. If not, find the reason, checking in this order:
   1. Does the mention mean a different entity (and nothing else in the passage states the fact)? → `wrong_entity`.
   2. Is the fact stated about someone or something other than the root? → `not_about_root`.
   3. Would swapping subject and object make it true? → `wrong_direction`.
   4. Is the pair related in the text, but by a different relation? → `wrong_relation`.
   5. Otherwise (they just appear near each other) → `not_stated`.
6. **If you truly cannot decide**, use `unsure` and write why in `note`.
7. **Add a note** for any borderline decision.

Typical speed after the first hour: 20–60 seconds per row (a rough estimate). Long or tricky rows take longer; that's
fine.

---

## 8. The three labels

### `yes`: the evidence expresses the triple
Use it when the passage states the fact, in this direction (or as its inverse), about these entities. "Directly
implied" is enough when any careful reader would draw the conclusion without outside knowledge:

| Evidence | Triple | Why `yes` |
|---|---|---|
| "Curie was born in Warsaw." | Marie Curie – place of birth – Warsaw | stated |
| "… a Polish and naturalised-French physicist …" | Marie Curie – country of citizenship – France | "naturalised-French" states French citizenship |
| "… a Polish and naturalised-French physicist …" | Marie Curie – occupation – physicist | stated |
| "She married the physicist Pierre Curie in 1895." | Marie Curie – spouse – Pierre Curie | stated |
| "… his widow, Yoko Ono …" | John Lennon – spouse – Yoko Ono | "widow" implies they were married |
| "He played for Barcelona from 2004 to 2021." | Lionel Messi – member of sports team – FC Barcelona | past facts count (§14) |
| `instruments: Vocals; guitar; piano` | Elvis Presley – instrument – guitar | infobox fields are statements |
| "Elvis Aaron Presley (January 8, 1935 – …)" | Elvis Presley – given name – Aaron | name in the first sentence (§12) |

### `no`: the evidence does not express the triple
Use it when the passage doesn't say the fact: the entities only appear together, a different relation is stated, a
different entity is meant, the direction is wrong, or you'd need outside knowledge. **Every `no` needs exactly one
reason** (§9).

### `unsure`: you genuinely cannot decide
Use it rarely, only for real ambiguity in the *text*:
- "can't tell whether 'Blue Hawaii' here is the film or the album";
- "the sentence is grammatically ambiguous about who was born there";
- "the infobox field name is an abbreviation I can't interpret, even after checking the article".

**Always write the reason in `note`.** `unsure` items are discussed after the round. If they stay unresolved, they are
left out of the threshold calibration but counted and reported.

**Not reasons for `unsure`:** "I don't know if this is true" (truth doesn't matter), "I know this fact from elsewhere"
(outside knowledge doesn't count), "the fact seems unimportant" (importance doesn't matter).

---

## 9. The five reasons for `no`

Give **one** reason per `no`. When several fit, use the **first** that applies in this order:

**`wrong_entity` → `not_about_root` → `wrong_direction` → `wrong_relation` → `not_stated`**

The order exists so that both annotators pick the same reason for the same problem. The reasons are used to understand
*why* the programs fail; your yes/no answer matters most.

### 9.1 `wrong_entity`: the text means a different thing than the triple names
The words fit, but they refer to something else, usually something with the same or a similar name.
- **Test:** replace the mention with the triple's entity, as Wikidata describes it. Does the passage still say the same
  thing?
- Use `wrong_entity` only when the passage states the fact nowhere else. If other words in the passage do state it,
  the answer is `yes`, whatever the mention points at (§17).

| Triple | Evidence | Why |
|---|---|---|
| Hey Jude (song) – performer – The Beatles, root The Beatles | "… a tribute act called *Hey Jude* toured with …" | the tribute act, not the song |
| Lionel Messi – member of sports team – Inter Miami CF | "He scored twice in a friendly against Inter Milan." (mention: "Inter") | "Inter" here is Inter Milan, a different club |
| Lionel Messi – member of sports team – Argentina national football team, root Messi | "He grew up in Rosario, Argentina." | the country, not the football team |

Tip: Wikidata labels of different things can be identical (a film and its title song often share a name). The
**property** usually tells you which one the triple means: *performer* goes with a song or album, *cast member* with a
film, *author* with a book.

### 9.2 `not_about_root`: the relation is stated, but for someone or something else
The text does state this kind of relation between the two, or about one of them, but the subject of the sentence is
not the root.
- **Test:** who is the grammatical subject? Who does the verb belong to?

| Triple | Evidence | Why |
|---|---|---|
| Marie Curie – place of death – Paris | "Her husband Pierre died in Paris in 1906." | Pierre's place of death, not Marie's |
| Lionel Messi – place of birth – Barcelona | "His son was born in Barcelona." | the son's birthplace |
| John Lennon – spouse – Linda McCartney | "McCartney's wife Linda joined the band." | McCartney's spouse |

### 9.3 `wrong_direction`: right pair, right relation, reversed
- **Test:** read the triple with the rule (§6). False as written, true when subject and object are swapped?

| Triple | Evidence | Why |
|---|---|---|
| Marie Curie – mother – Irène Joliot-Curie | "Her daughter Irène …" | Irène's mother is Marie, not the other way round |
| Diego Rivera – influenced by – Frida Kahlo | "Kahlo was strongly influenced by Rivera's murals." | the text has Kahlo influenced by Rivera |
| Michael Curtiz – director – Casablanca | "He directed *Casablanca*." | the stored direction is film → director → person |

Before choosing `wrong_direction`, make sure it isn't an **inverse statement** (§6.4), which is `yes`. The difference:
an inverse statement uses a *different* property word for the same fact (daughter ↔ mother); a wrong direction keeps
the *same* relation but swaps who is who.

### 9.4 `wrong_relation`: the pair is related in the text, but not by this property
The two entities really are connected in the passage, but the property says something different.
- **Test:** would the passage support a *different* property for the same pair?

| Triple | Evidence | Why |
|---|---|---|
| Marie Curie – place of death – Warsaw | "Born in Warsaw, she moved to Paris in 1891." | born there, didn't die there |
| Lionel Messi – award received – Ballon d'Or | "He was nominated for the Ballon d'Or in 2007." | nominated, not received |
| John Lennon – spouse – May Pang | "His partner May Pang …" | partner isn't spouse (Wikidata has a separate *unmarried partner*) |
| Hey Jude – lyrics by – Ringo Starr, root Ringo Starr | "He played drums on *Hey Jude*." | he performed on it, didn't write the lyrics |

### 9.5 `not_stated`: they appear together, but no relation between them is stated
Both entities are in the passage, but the text doesn't connect them, or connects them only by being in the same list
or sentence.
- **Test:** remove everything except the two names and the words between them. Is there a relation left?

| Triple | Evidence | Why |
|---|---|---|
| Marie Curie – educated at – Sorbonne | "She worked in Paris, near the Sorbonne." | being near isn't being educated there |
| Lionel Messi – country of citizenship – Spain | "He scored twice against Spain." | playing against Spain says nothing about citizenship |
| Frida Kahlo – employer – Museum of Modern Art | "Her works are held by the Museum of Modern Art." | owning her works isn't employing her |

### 9.6 Quick comparison of the last two
| If the passage … | Reason |
|---|---|
| connects the pair in some *other* way (born there, nominated for it, partner of, played on it) | `wrong_relation` |
| doesn't connect the pair at all, or only lists them together | `not_stated` |

---

## 10. Prose evidence: things to watch

1. **"He", "she", "it", "they" and short names refer to the root**, unless the text clearly introduces someone else
   (e.g. "Her brother … He …": the second "He" is the brother).
2. **Read context + evidence as one passage.** Often the context tells you who "she" is or which year "that year" is.
3. **Past facts count; tense doesn't matter.** "She was married to …", "he played for … from 1984 to 1991", "she worked
   at … until 2010" all express the fact. Wikidata keeps former spouses, past clubs and earlier employers as ordinary
   facts.
4. **Planned, rumoured, denied or hypothetical facts don't count** (`no`, `not_stated`): "She is set to join Chelsea
   next season", "He was rumoured to be engaged to …", "He never married", "had she accepted the offer …".
5. **Paraphrase counts:** "his hometown, Tupelo" expresses *place of birth: Tupelo* (the policy's own example), "his
   wife" expresses *spouse*. But "grew up in" alone doesn't say "born in".
6. **A place written with its region or country expresses each of them:** "born in Tupelo, Mississippi" expresses
   both *place of birth: Tupelo* and *place of birth: Mississippi* (§17). The same reading applies to the other place
   properties (place of death, place of burial, residence).
7. **Nationality words (demonyms) count for citizenship:** "American singer" → *country of citizenship: United States
   of America*. But "Polish-born" says where someone was born, not their citizenship.
7. **Lists inside a sentence** ("… alongside A, B and C …") usually connect the root to each item in the same way;
   check the verb that governs the list.
8. **Parenthetical asides and alternative names** are part of the sentence: "(née Skłodowska)" states her birth family
   name.

---

## 11. Infobox evidence: things to watch

An infobox row looks like `field: value; value; value`.

1. **Each value is a statement about the root, in the relation the field name gives.** `occupation: Singer; actor`
   states two occupations.
2. **Field names can look technical.** They are the infobox's internal names, sometimes run together or abbreviated
   (e.g. `birthplace`, `yearsactive`, `frenchopenresult`). Read them in plain English ("birth place", "years active",
   "French Open result"). Don't use what the box on the page displays instead, or fields that aren't shown (§18.2, A3).
   Newer sheets have tidier names; the meaning is the same.
3. **The field must fit the property.** `resting_place: Graceland` does not express *place of death* (`no`,
   `wrong_relation`), even though the person may also have died there.
4. **Values with codes:** sports infoboxes use results codes. For a Grand Slam field such as
   `frenchopenresult: W (2005, 2006, …)`, `W` means *won*; other codes such as `F` (final), `SF` (semi-final), `QF`
   (quarter-final) and `4R`/`3R` (rounds) do **not** mean won. Medal tables show the medal (gold, silver, bronze) and
   the event.
5. **Short mentions like a year** usually come from a link in the infobox (e.g. "2005" linking to the 2005 tournament).
   Judge the triple, using the field and the code next to the year.
6. **Gendered and plural forms are the same thing:** "actress" = *actor*. An activity named in a field expresses the
   matching *field of work*: `instrument: Vocals` expresses *field of work: singing* (§17).
7. **Name fields** (`name`, `birth_name`, `native_name`, …) are evidence for name triples (§12).
8. **Image, caption and similar fields are never shown**, because they aren't evidence.

---

## 12. Name triples (given name, family name, …)

Wikidata records a person's name parts as separate items: *given name* (first and middle names), *family name*
(surname), and a few rarer ones (*second family name* in Spanish names, *patronym or matronym*, …). These count as
summary facts.

**Where they may come from:** only the article's **first sentence** and the infobox **name fields** (`name`,
`birth_name`, …). These rows show `found_by` = `name`.

| Evidence | Triple | Label |
|---|---|---|
| "Elvis Aaron Presley (January 8, 1935 – August 16, 1977) was …" | Elvis Presley – given name – Elvis | `yes` |
| same | Elvis Presley – given name – Aaron | `yes` (middle names are given names) |
| same | Elvis Presley – family name – Presley | `yes` |
| "Stefani Joanne Angelina Germanotta, known professionally as Lady Gaga, …" (root Lady Gaga) | Lady Gaga – family name – Germanotta | `yes` |
| "Marie Salomea Skłodowska-Curie (née Skłodowska) …" | Marie Curie – family name – Skłodowska | `yes` |
| `birth_name: Elvis Aaron Presley` | Elvis Presley – given name – Aaron | `yes` |

Watch for:
- **The name part must belong to the root's own name**, not to a parent, spouse or namesake mentioned in the same
  sentence ("… son of Vernon Presley …" doesn't give Elvis the given name *Vernon*: `no`, `not_about_root`).
- **Given vs family:** a family name stored as *given name* (or the other way round) is `no`, `wrong_relation`.
- **Nicknames, stage names and pseudonyms** are not name items in our data, so you won't see them as triples.

---

## 13. Common properties and how to read them

Direction as Wikidata stores it, so you know what the subject and object normally are.

| Property | Usual subject → object | Read as | Counts | Doesn't count |
|---|---|---|---|---|
| place of birth | person → place | "X's place of birth is P" | "born in P" | "grew up in P", "raised in P" |
| place of death | person → place | "X's place of death is P" | "died in/at P" | "buried in P", "lived in P" |
| place of burial | person → place | "X's place of burial is P" | "buried at P", `resting_place: P` | "died at P" |
| residence | person → place | "X's residence is P" | "lived in P", "settled in P" | "visited P", "toured P" |
| country of citizenship | person → country | "X's country of citizenship is C" | "American actor", "became a French citizen" | "born in" a country, "worked in" a country |
| occupation | person → job | "X's occupation is J" | "is a singer", `occupation: singer` | the topic of their work (that's *field of work*) |
| field of work | person → area | "X's field of work is A" | "worked on radioactivity", "a physicist working in nuclear physics", a job title naming the area ("singer" → singing, "country artist" → country music) | an area merely mentioned ("wrote a song about physics") |
| employer | person → organisation | "X's employer is O" | "worked for O", "hosts a show on O" | "appeared on O once", "was interviewed by O" |
| educated at | person → school | "X was educated at S" | "studied at S", "graduated from S" | "taught at S", "lectured at S" |
| member of sports team | player → team | "X was a member of team T" | "played for T", "signed for T" | "played against T", "scored against T" |
| member of | person → group/organisation | "X was a member of G" | "joined G", "a member of G" | "toured with G", "collaborated with G" |
| spouse | person → person | "X's spouse is Y" | "married Y", "his wife Y", "her widower Y" | "partner", "girlfriend", "engaged to" |
| father / mother | child → parent | "X's father is Y" | "son of Y", "Y's daughter X" (inverse) | uncle, step-relations unless said |
| child | parent → child | "X's child is Y" | "her son Y", "Y, his daughter" | grandchildren |
| sibling | person → person | "X's sibling is Y" | "his brother Y", "her twin Y" | half-/step- only if stated as such |
| award received | person/work → award | "X received award A" | "won A", "was awarded A" | "nominated for A", "presented A" |
| nominated for | person/work → award | "X was nominated for A" | "nominated for A", "won A" (a winner was nominated, §17) | "presented A" |
| notable work | person → work | "X's notable work is W" | "best known for W", "his novel W" | a work merely mentioned |
| author | work → person | "W's author is X" | "wrote W", "his novel W" | "adapted W", "read W" |
| director | film → person | "F's director is X" | "directed F" | "starred in F" |
| cast member | film/series → actor | "F's cast member is X" | "starred in F", "appeared in F" | "directed F", "produced F" |
| performer | song/album → artist | "S's performer is X" | "recorded S", "his single S" | "wrote S" (that's *lyrics by*/*composer*) |
| record label | artist/album → label | "X's record label is L" | "signed to L", `label: L` | "produced for L's artists" |
| genre | artist/work → genre | "X's genre is G" | "a country singer", `genre: G` | "toured the country" |
| instrument | person → instrument | "X's instrument is I" | "plays guitar", `instruments: guitar` | "recorded with a pianist" |
| position held | person → office | "X held the position P" | "served as prime minister" | "ran for", "was nominated for" |
| member of political party | person → party | "X was a member of party P" | "a Labour politician", "joined P" | "opposed P", "debated P" |
| winner | competition → person/team | "E's winner is X" | "won E", infobox `W` code | finalist, runner-up |
| participant in | person → event | "X was a participant in E" | "competed at E", "played at E" | "watched E", "hosted E" |
| influenced by | person → person | "X was influenced by Y" | "inspired by Y", "influenced by Y" | "influenced Y" (direction!) |
| sport | person → sport | "X's sport is S" | "a tennis player" | — |
| instance of | anything → class | "X is an instance of C" | only if the text says it: "X is a band" | general knowledge |

For articles that aren't about people, see the tables in §18.3. If a property is in neither, use its
`predicate_description` and the reading rule in §6.

---

## 14. Traps that catch most beginners

| Trap | Correct behaviour |
|---|---|
| Labelling `yes` because the fact is true / you know it | Only what the evidence says counts. |
| Labelling `no` because the fact seems unimportant | Importance is irrelevant. Stated = `yes`. |
| Reading "X – father – Y" as "X is the father of Y" | Read "X's father is Y" (§6). |
| Marking an inverse statement as `wrong_direction` | "Y's daughter X" expresses "X – father/mother – Y" → `yes` (§6.4). |
| Ignoring the context column | Read context + evidence together. |
| Searching the rest of the Wikipedia article for support | Only the shown evidence (and context) counts. |
| Trusting the mention because it is a link | A link proves the entity, not the relation. |
| Treating "nominated" as "received" | Different properties → `no`, `wrong_relation`. |
| Treating "partner" as "spouse" | Only marriage counts for *spouse*. |
| Treating "born in" as "citizen of" | Different properties. |
| Treating `resting_place` as place of death | Different properties. |
| Rejecting past facts ("former club", "ex-wife") | Past facts count. |
| Accepting rumours or plans | Not stated → `no`, `not_stated`. |
| Using `unsure` when you mean "I don't know if it's true" | Truth doesn't matter; decide on the text. |
| Giving two reasons, or none, for a `no` | Exactly one, using the order in §9. |

---

## 15. Working with the spreadsheet

1. **Open:** the files are CSV in UTF-8 (with a marker that makes Excel show accents correctly). Open with Excel,
   LibreOffice Calc or Google Sheets. If accents look broken (e.g. "BuÃ±uel"), use the program's import function and
   choose UTF-8.
2. **Only edit `label`, `reason`, `note`.** Never edit, delete, add or rename other columns or rows. Sorting and
   filtering for your own convenience is fine as long as every row stays intact.
3. **Exact spellings:** `yes`, `no`, `unsure`; `wrong_entity`, `not_about_root`, `wrong_direction`, `wrong_relation`,
   `not_stated`. Lower case, no extra spaces. (Tip: use a drop-down list / data validation in your spreadsheet.)
4. **Save as CSV, UTF-8:** in Excel, "File → Save As → CSV UTF-8 (Comma delimited)". Keep the file name. Don't save as
   `.xlsx` only.
5. **Work in the given order.** The rows are shuffled on purpose so that you don't judge many rows of one person in a
   row and drift.
6. **Take breaks**, e.g. every 50 rows. Tired annotators make more direction mistakes.
7. **Don't discuss rows with the other annotator** during the main round (except in the calibration discussion and
   the adjudication afterwards), and don't open `key.csv` or `sample.json`.

---

## 16. How the sheets are organised, and what happens after you finish

### 16.1 How the rows were chosen
The rows come from 50 Wikipedia articles (the *pilot*), chosen at random from the four WikES categories of people. From
all candidate rows RELIEF produced for them, about 1,000 were sampled so that every kind of case is represented:
prose and infobox evidence, linked and unlinked mentions, pairs with one or several properties, and name triples. In
the sheets, about 58% of rows are prose and 42% infobox; most mentions are links.

| Part | Rows | Labelled by | Purpose |
|---|---|---|---|
| Calibration | 30 | both | practise and agree on rules; not counted in the agreement figure |
| Overlap | 300 (hidden inside A and B) | both | measures agreement (κ); disagreements are resolved |
| A only | 350 | A | gold labels |
| B only | 349 | B | gold labels |

You can't tell which of your rows are overlap rows. That is intended: you should treat every row with the same care.

### 16.2 The calibration round
1. Both annotators label the 30 calibration rows independently.
2. You compare every row and discuss each disagreement, using the guidelines.
3. Any rule you agree on (like the decisions in §17 and §18) is written into this guide, dated, before the main round.
   Both annotators then follow it.
4. If the 30 rows showed systematic differences (one of you consistently stricter about something), a second small
   calibration batch with fresh rows may follow.

### 16.3 After the main round
1. **Agreement:** on the 300 overlap rows we compute Cohen's κ, overall and per kind of row, plus the raw percentage of
   agreement.
2. **Adjudication:** you both look at each overlap row where you disagree and settle on one label. **The policy and
   guidelines decide**, not majority or persuasion. You still don't see RELIEF's scores.
3. **Unresolvable rows** stay `unsure`: left out of the threshold calibration, but counted and reported.

### 16.4 What if we disagree a lot?
Disagreement is information, not failure; but it must be handled before the labels are used:

| What the disagreements look like | Likely cause | What happens |
|---|---|---|
| Scattered, no pattern | slips, tiredness | settle them; nothing else |
| A pattern (e.g. one annotator accepts implied facts the other rejects; one reads direction differently) | a rule is unclear or missing | the rule is clarified in writing, and **both annotators re-check their own single rows of that kind**, not just the overlap |
| Both read the guidelines correctly but still differ | the policy doesn't decide the case | a decision is made and recorded in the policy/guidelines with its date; affected rows are re-checked |

Why re-check single rows: about 700 rows are labelled by only one of you. If one annotator is systematically stricter,
those rows would follow two different standards, and the threshold would be calibrated on a mix of them.

As a guide, κ of 0.8 or more counts as reliable, 0.67–0.8 as acceptable, and below 0.67 means the task as written is
too ambiguous and needs the revision above.

---

## 17. Questions settled before the calibration round

These cases were not decided by the earlier rules. They were settled on 2026-12-05:

| Question | Decision | Example |
|---|---|---|
| **Job title vs field of work:** does naming a job or an activity express a *field of work*, or only an *occupation*? | **Both.** A job title or activity that names an area expresses that *field of work* as well as the *occupation*. | "singer" → *field of work: singing*; "country artist" → *field of work: country music*; `instrument: Vocals` → *field of work: singing* |
| **Place granularity:** does "born in Tupelo, Mississippi" express *place of birth: Mississippi* (the state), or only *Tupelo*? | **Both** are expressed. | *place of birth: Tupelo* → `yes`; *place of birth: Mississippi* → `yes` |
| **The mention points to the wrong words, but the fact is stated elsewhere in the same evidence:** `yes` or `no`? | **`yes`.** What matters is whether the fact is in the evidence, not what the mention points at. | Mention "Mexico" inside "Mexico City" (wrong), but the passage also says "she later lived in Mexico" → *residence: Mexico* is `yes` |
| **Does winning imply nomination?** Does "won the Academy Award for Best Actor" also express *nominated for* it? | **Yes.** A winner was nominated. | "won the Academy Award for Best Actor" → *nominated for: Academy Award for Best Actor* is `yes` |

---

## 18. Rules for articles that aren't about people
Agreed by Andreas and Sadik on 24 December 2026, with additions on 26 December, for the new seed set (countries, rivers, diseases, religions, fields of study and more). They come on top of everything above. The codes in brackets (A1, B3 …) are the questions the rules answer.

- **The examples are real rows from these articles.** None of them is in your sheets.
- **The first gold set keeps its labels.** Three of its items would get another label under these rules (G0237, G0713, G1013).

### 18.1 Which check comes first
For `yes`, all of these must hold. Check them in this order:

| | Check | If it fails |
|---|---|---|
| 1 | **Right entity** (A2) | `wrong_entity`, unless the evidence states the fact about the right entity elsewhere |
| 2 | **Right root and right time** (A1, A5). The title can't turn an earlier state into the root | `not_about_root` or `not_stated` |
| 3 | **Stated as a fact**, not disputed or excluded (A6). Exception: *different from* and *said to be the same as* | `not_stated` |
| 4 | **Right direction** | `wrong_direction` |
| 5 | **The words or the field express this property** (A3, A4, A7, §18.3). An unclear field or a similar name is only a problem if nothing else in the evidence states the relation | `wrong_relation` or `not_stated` |

The reason for `no` is still the first one that fits in the order of §9.

### 18.2 General rules
**The passage never names the root (A1).** If neither sentence names the root, the title may supply it when the text clearly goes on about it ("the crown" in *Spanish Empire*, "signs and symptoms" in *Common cold*) and hasn't moved to another subject. The title supplies only the root: the relation itself must still be stated or directly implied.

**Is the matched word the entity? (A2)**
- **Yes**, if it refers to the same entity in context: also as a pronoun, a description or a phrase that points back ("the colony"). For a class, its members in the plural count ("32 provinces").
- **No**, if it means a namesake, another entity ("Jain monks" isn't *Jain monasticism*) or only a part of a concrete thing ("Horizon Deep" isn't *Tonga Trench*). Test: replace the word with the entity's meaning in Wikidata. Does the passage still say the same?
- **`found_by` only tells you how closely to check.** `link`: strong evidence, but Wikipedia sometimes links a part or a general word to another article. `label`, `title`, `redirect`: check for other meanings. `anchor`: check most closely, because general phrases like "the territory" often match the wrong entity.

**What an infobox field means (A3)**
- **Read the field name in plain English**, with abbreviations and joined words resolved ("birthplace", "frenchopenresult"). Don't use fields that aren't shown, or what the template displays for the field.
- **A field fits** when its plain meaning, together with what the value says, states or entails the property, also from the other side. A field with a specific meaning can express a more general property: `currency` → *country*, a results field → *participant in*.
- **A general field can't express a more specific property**, unless the value says so:

  | Field | Doesn't express |
  |---|---|
  | `subdivision name` | *country*, *basin country* |
  | `leader name` | *country of citizenship*, *head of state*, *head of government* |
  | `leader title` | *office held by head of state*, *office held by head of government* |
  | `languages`, `nation`, `states` | *official language*, *indigenous to* |
  | `national anthem`, `currency` | *country of origin* |
  | `notableworks` | *author*, *director* |

- **`free text`** has no field name. It counts only if the text itself states the relation. A bare list never does.

**One name contains the other (A4).** This alone expresses nothing: no *subclass of*, *instance of*, *part of* or *founded by*. The passage has to state or directly imply the relation. *Named after* is `yes` in two cases: the passage states where the name comes from ("named after X", "bears his name", "derived from X"), or the word is clearly formed from the other name ("Hitchcockian", "Himalayan", "Indonesians"). A name that is only similar ("euro" and *Europe*) or only contains the other one isn't enough.

**An earlier time or another state (A5)**
- **Before the root existed:** counts only if the passage itself ties the relation to the root ("in Nigeria", "in the country").
- **Same territory, but ruled as another state or colony:** it's about that state, so `no` (`not_about_root`), unless the passage states the relation for the root itself. That the root later emerged from it isn't enough.

**Disputed, uncertain or excluded (A6)**
- **Doubt is `no` (`not_stated`):** "some physicists have suggested", "might be", "may be a dialect", "sometimes considered … although other authorities disagree", "are debated", "reportedly".
- **Frequency isn't doubt:** "usually caused by", "generally", "may include" (symptoms) and "may be used" (a treatment) count.
- **Exclusions are `no` (`not_stated`):** "excluding X", "except X". Excluding a part of X doesn't say that the rest is included either.
- **Exception:** *different from* and *said to be the same as* are about differences and disputed sameness themselves, so these points don't apply to them (§18.3, B4).

**Conditions in the property's description (A7).** The core meaning is binding (*shares border with* needs a border, *official language* official status). Advice for Wikidata editors isn't: "not to be used for human beings", "of equal level", "creative work, food, phrase, product", "use P1382 if …".

**Adjectives (new rule).** An adjective that describes one of the two entities in the triple expresses the matching relation: "South American country", said of Peru, → *continent*, "Indian states" → *country*, "authoritarian ideology" → *has quality*. It doesn't when it describes another noun ("his American films" says nothing about the director's citizenship), has another meaning ("Russian style" isn't the language), or is part of a name (A4).

**Examples for the general rules**

| Rule | Triple | Evidence, shortened | Label |
|---|---|---|---|
| A1 | Viceroyalty of Peru – country – Spanish Empire | "The crown then established viceroyalties in … New Spain and Peru" | `yes` |
| A1 | runny nose – has cause – common cold | "Signs and symptoms may appear fewer than two days after exposure to the virus. … These may include coughing, sore throat, runny nose …" | `yes` |
| A1 | Gulf of Sidra – part of – Mediterranean Sea | "the shortest shipping route between … Trieste and the Libyan coastline of the Gulf of Sidra is about 1900 km" | `no` (`not_stated`) |
| A2 | administrative territorial entity of the Ottoman Empire – country – Ottoman Empire | "the empire contained 32 provinces" | `yes` |
| A2 | Tonga Trench – located in or next to body of water – Pacific Ocean | "The Pacific also contains … the Horizon Deep in the Tonga Trench" (matched: "Horizon Deep") | `yes`, the trench itself is named too |
| A2 | Hong Kong – diplomatic relation – Philippines | "Spain ceded the territory to the United States" (*Philippines*) | `no` (`wrong_entity`), "the territory" is the Philippines |
| A2 | September – country of origin – People's Republic of China | `established date: 20 September 1954` | `no` (`wrong_entity`), it's the month |
| A3 | Franklin Delano Roosevelt – conflict – World War II | `commander: Main Allied leaders: … Franklin D. Roosevelt …` | `yes` |
| A3 | Jakarta – country – Indonesia | `subdivision name: Indonesia` | `no` (`wrong_relation`) |
| A3 | Russia – office held by head of government – Prime Minister of Russia | `leader title: Prime Minister` | `no` (`wrong_relation`) |
| A4 | nuclear physics – part of – physics | "Advances in physics often enable … For example, advances in … nuclear physics" | `yes`, from the text |
| A4 | radical feminism – subclass of – feminism | "criticize radical feminist positions as harmful" | `no` (`not_stated`) |
| A4 | euro – named after – Europe | "adopted a common currency, the euro" | `no` (`not_stated`) |
| A5 | Nok culture – country – Nigeria | "Nigeria has been home to … the Nok civilization … in the country" | `yes` |
| A5 | New South Wales – country – Australia | "claimed the east coast of Australia for Great Britain … to establish the penal colony of New South Wales" | `no` (`not_about_root`) |
| A5 | Kingdom of Castile – country – Spain | "Several Christian kingdoms emerged in Northern Iberia, chief among them León, Castile …" | `no` (`not_stated`) |
| A6 | Universe – part of – multiverse | "Some physicists have suggested various multiverse hypotheses, in which our universe might be one …" | `no` (`not_stated`) |
| A6 | Sahara – located in the administrative territorial entity – Sudan | "excluding … the Nile Valley in Egypt and the Sudan" | `no` (`not_stated`) |
| A7 | Igbo people – country – Nigeria | "The three largest ethnic groups are … Igbo in the east" | `yes` |
| A7 | Lake Victoria – shares border with – Uganda | "The lake's area is divided among three countries: … Uganda 45%" | `no` (`wrong_relation`), that's division, not a border |

### 18.3 Rules by property
"Says" means: states or directly implies. The reason for `no` stands in brackets where it's always the same.

**Classes and parts (B1, B2)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *subclass of* | a kind, form, type or branch: "three broad forms of property: private property …"; for languages, species and other classes also "belongs to the Japonic … language family" | a statement about one concrete thing, such as a city (`wrong_relation`); a similar name; a bare list |
| *instance of* | the subject is one: "X is a Y", "one of the world's most populous megacities", "the arcade video game Computer Space", "first man"; also a class word that clearly points back to the subject ("the country", "the empire") | the class word means others (`not_about_root`); only known from elsewhere, or only in the name (`not_stated`) |
| *part of*, *has part(s)*: places | one lies in, belongs to or makes up the other: "a country in the southern half of South America", "the Indian Ocean has … seas such as the … Bay of Bengal" | near each other, on the same route, named together (`not_stated`) |
| … fields, ideas, processes | it's a branch, stage or component of the larger one | a similar name; a mere link or application; an example of a kind rather than of a part |
| … bodies and things | the body, species or thing has, contains or consists of it, also only in one stage of life: "larva with gills" | mere contact or use |
| *member of* | formal membership: "is a member of", "belongs to", "joined", founded it together with others | has UNESCO World Heritage Sites, works with it, signed a treaty with it, toured with it |

**Where something lies (B3)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *located in the administrative territorial entity*, *location*, *continent*, *located in/on physical feature* | it lies in, on or within the place: "located in X", "a South American country", or a field that clearly fits | the place is only where an unrelated event or find happened (`not_stated`) |
| *country* of a natural feature or region | it lies in, reaches into, crosses or flows through the country: "abut or cross five countries: Bhutan, India …" | "abuts" alone (that's a border); a find "at the Austrian–Italian border" (`not_stated`) |
| *contains the administrative territorial entity* | the smaller one is a state, province, region or municipality of the larger one: "31 states and Mexico City", "the Mexican state of X". It doesn't have to be a direct subdivision | both are named, but the evidence doesn't connect them: "rebellion in the state of Chiapas" (*Mexico*, `not_stated`) |
| *basin country* | the river or water flows through, drains, lies in or borders the country: "flows through India" | `subdivision name` |
| *located in or next to body of water* | the place lies in, on, along or beside the water | `subdivision name` |
| *capital*, *capital of* | it is or was the capital or seat of government: "the former capital, Dar es Salaam" | the largest city; has government offices |

**Only a part of a place lies there:** if the evidence puts a named part of a place in or next to X, that counts for the whole place: "Of the 100 highest major peaks of the Rocky Mountains, 78 … are located in Colorado" → *located in: Colorado* is `yes` for the Rocky Mountains. The part has to be tied to the place. *Capital* and *contains* don't carry over from a part to the whole. This doesn't contradict A2: A2 asks whether the matched word names the entity ("Horizon Deep" isn't the name of the Tonga Trench), this rule asks where a place lies, shown by one of its parts.

**Different or the same (B4)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *different from* | the two are told apart because they could be confused: "to prevent confusion with", "not to be confused with", "X is not Y", or a contrast after they were once grouped together (fungi and plants) | a passing comparison; named together; one is a subdivision of the other |
| *said to be the same as* | some see them as the same, or they mean the same: "often identified with", "synonymous with", "used interchangeably with" | a narrower definition: "Management is the administration of organizations" (`wrong_relation`); mere similarity |
| *model item* | it's the model for describing the subject. Ordinary text almost never says so | another relation is stated, such as *instance of* (`wrong_relation`) |

**Countries and what belongs to them (B5)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *country*, infobox field | the field means that something belongs to the country, in either direction: `country`, `capital`, `capital of`, `largest city`, `legislature`, `currency`, `national anthem`; `leader title` for an office of the country: `leader title: President` → *President of South Korea – country – South Korea* | `subdivision name`; `residence` |
| *country*, sentence | it lies in, belongs to, was set up or is controlled by the country, or is a city, subdivision, institution, ethnic group or cultural entity of it: "Delhi ranks fifth among the Indian states" | it's only about an earlier state or colony (A5): the Mau Mau revolution in "the colony", before Kenya existed (`not_about_root`) |
| … root is a city, former state, organisation or event | the same rules; an event has to take place in the country, a former state has to be tied to today's country by the text | `subdivision name`; it's only about an earlier state or colony (A5) |
| *applies to jurisdiction* | the institution, court, law, office or body belongs to the country or has authority there, in a sentence or in a fitting field (`jurisdiction`, `legislature`, `judiciary`, and `leader title` for an office of this country, city or organisation): "The Hague holds the seat of the … Supreme Court" (*Netherlands*) | it's only located there, such as an international organisation |
| *country of origin* | it comes from, was made or was developed there: "originated in", "created in", `origin`, "native to", a national adjective for a work, dish or product; for a people also `demonym` | the country only uses or adopted it: `national anthem`, `currency` (`wrong_relation`, that's *country*) |

**Relations between countries (B6)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *diplomatic relation* | formal ties, recognition, embassies or ambassadors, today or in the past: "maintains official diplomatic relations with …" | a common border, a war, a treaty that sets up no diplomatic ties, trade, membership in the same organisation (`wrong_relation` if another relation is stated, else `not_stated`) |
| *shares border with* | they border or adjoin each other, on land or at sea | an area divided between countries (`wrong_relation`); a ranking or comparison (`not_stated`) |

**People and offices (B7)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *country of citizenship* of a person | citizenship or nationality: "American singer", "French citizen", `citizenship`, `nationality`; a nationality word also counts for a territory ("the first Puerto Rican") | holds an office there, `leader name`, plays for the country, military service, born, lives or works there, lived in a historical period (`wrong_relation` if another relation is stated, else `not_stated`) |
| *country of citizenship* of a people | the group has the citizenship or nationality: "citizens of X", "X nationals" | it's part of the population: "minorities of Chinese" (*Malaysia*, `wrong_relation`, that's *country*) |
| *head of state*, *head of government* | exactly this role, or a title that means it: "reigning monarch", "leads the government"; past ones count | "President", "Prime Minister" or "Chancellor" without the role; `leader name` (`wrong_relation`) |
| *office held by head of state*, *… of government* | exactly this role of the office: "the president is head of state and head of government" | the title alone; `leader title` (`wrong_relation`) |

**Languages (B8)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *official language* | official status: "official language of", `official languages` | widely spoken; the most native speakers; `languages`, `regional languages`, `nation`, `states` (`wrong_relation`) |
| *language used* | it's spoken, written, used, official, or a first, national, regional or minority language there; `languages`, `official languages`, `recognized regional languages`, `spoken languages`; on a language's page also `states` and `nation` | whether it's a dialect of the language is disputed (A6) |
| *indigenous to* | it's native or comes from there: "indigenous to", "native to" | it's only spoken there; `languages`, `official languages`, `nation`, `states` (`wrong_relation`) |
| *country* of a language | it's spoken, used or official there; `languages`, `official languages`; on a language's page also `states` and `nation`: `states: mainly in Tanzania, … Rwanda …` | whether it's a dialect of the language is disputed (A6) |

**Fields of study and professions (B9)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *studied by*, *is the study of* | the field studies, analyses or is about the subject: "Subject matter can range from … to … social systems" (*Sociology*) | something in the field can be explained with it: "Most optical phenomena can be accounted for by using the … description of light" (`not_stated`) |
| *field of work* | the person or organisation works, does research or developed a theory in it, or has a job title that names it (§17): "The theory of evolution … was conceived independently by … Wallace" | the field is only mentioned in passing (`not_stated`) |
| *field of this occupation* | the field belongs to this occupation: "mathematicians … their academic discipline" | a similar name (A4) |
| *practiced by* | they are the ones who work in the field or study it: "judges may make binding case law" (*Law*) | they only regulate, fund or deal with it; mentioned in passing |

**Religions and ideas (B10)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *facet of* | it's an aspect, teaching, component or subtopic of the larger topic: "every time cycle of the cosmology" (*Jainism*) | a similar name (A4) |
| *has quality* | the subject has this trait, also as an adjective: "Fascism is a far-right, authoritarian … ideology" | the adjective describes something else |
| *religion or worldview* | the person, group, building, practice or institution belongs to the religion; `religion` | the text means something else than the entity: "Jain monks" for *Jain monasticism* (`wrong_entity`) |
| *worshipped by* | worship, or being a deity of the religion or group | founder, teacher, respected: "based on teachings attributed to the Buddha" (`wrong_relation`) |
| *foundational text* | the text established the institution or movement, or is its founding charter; for religions also its central scripture: `scripture: Hebrew Bible` | a text that is only by the movement or about it |

**Causes (B11)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *has cause*, *has effect* | one causes the other, in either direction: "caused by", "leads to", "results in", "due to", "usually caused by"; symptoms of a disease or infection | "is associated with" (`wrong_relation`); an outbreak *of* the disease: "The Black Death … was a bubonic plague pandemic" (`wrong_relation`); disputed or suspected causes (A6) |

**One after the other (B12)**

| Property | `yes` when the evidence says | Not enough |
|---|---|---|
| *follows*, *followed by* | one directly comes after the other, and they are different things; also conquest or annexation that ended the first: "The fall of Constantinople to the Ottoman Empire … marked the end of the Byzantine Empire"; `predecessor`, `successor` | a new name for the same thing: "Istanbul, formerly known as Constantinople" (`wrong_relation`); only the history of the earlier one (`not_stated`) |
| *replaces*, *replaced by* | one takes over the role or territory of the other, or absorbs it: "Since 1943, the Tokyo Metropolitan Government has administered the prefecture's 23 special wards (formerly Tokyo City)"; `predecessor`, `successor` of states, offices and institutions: `predecessor: Western Satraps` | a later item in a series that replaces nothing; a new name only |

---

## 19. One-page checklist

1. Read the triple as "**subject's property is object**" (verb phrases: read straight).
2. Read **context + evidence** together; "he/she/it" = root.
3. Check the **mention** really is the triple's entity; if not, look for the fact elsewhere in the passage (the fact
   counts, not the mention).
4. Does the passage **state or directly imply** the triple, in this direction (inverse statements count)? → `yes`.
5. Otherwise `no` with **one** reason, first that applies:
   `wrong_entity` → `not_about_root` → `wrong_direction` → `wrong_relation` → `not_stated`.
6. Truly ambiguous text → `unsure` + **note**.
7. Ignore truth, importance, outside knowledge, and the rest of the article.
8. Past facts count; plans, rumours and denials don't.
9. Infobox: each value is a statement; the field must fit the property; only `W` means won.
10. Names: only the root's own name, first sentence or name fields.
11. Article not about a person? Check the general rules and the property tables in §18.
12. Edit only `label`, `reason`, `note`; save as **CSV UTF-8**; never open `key.csv`.
