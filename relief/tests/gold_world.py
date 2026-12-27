"""A made-up gold set with everything that has gone wrong once: strata sampled at different rates, a fact with several passages, a
passage listed twice in the run, unsure and unlabelled items, contradictions for the guard, borderline notes of both annotators."""
import csv
import json
import random

IDS = ("root", "subject", "predicate", "object", "unit")
TEMPLATES = (("{subject} t {object}.", ("reviewed", "generated")), ("{subject} was in {object}.", ("reviewed",)),
             ("{subject} n {object}.", ("generated",)), ("{subject} g {object}.", ("generic",)))


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fewer_draws(monkeypatch):
    """The figures don't depend on the number of random samples; 1,000 per interval take most of the time."""
    from relief import compare, evaluate
    for function, defaults in ((compare.Resamples.__init__, (100,)), (evaluate.bootstrap, (100,)), (evaluate.paired_difference, (100,))):
        assert len(function.__defaults__) == len(defaults)
        monkeypatch.setattr(function, "__defaults__", defaults)
    monkeypatch.setattr(evaluate.stability, "__defaults__", (30, 20))
    monkeypatch.setattr(compare, "ARTICLE_RESAMPLES", 100)


def write_world(folder, flip_test=False):
    """Writes the files `evaluate` and `compare` read. flip_test: every test label becomes the opposite, with another reason and
    another annotator; the unsure and unlabelled test items get a label."""
    rng = random.Random(3)
    gold = folder / "gold"
    gold.mkdir(parents=True)
    key, labels, parts, instances, notes = [], [], [], [], {"annotator_A": [], "annotator_B": []}
    for n in range(120):
        naming, test, yes = n % 6 == 0, n % 5 in (1, 2), rng.random() < 0.6
        ids = {"root": f"Q{n % 11}", "subject": f"Q{n % 11}", "predicate": f"P{n % 4 + 1}", "object": f"Q{100 + n}", "unit": "s1"}
        inst = {**ids, "root_is_subject": n % 4 != 3, "evidence_type": "prose", "mention_source": "link" if n % 3 else "alias",
                "multi_predicate": False, "naming": naming, "evidence": f"text {n}", "context": "", "mention": f"m{n}",
                "in_original_gt": rng.random() < 0.5}
        stratum = f"prose/{'link' if n % 3 else 'unlinked'}/single/{'naming' if naming else 'relation'}"
        instances += [inst] + [{**inst, "object": f"Q{1000 + n * 10 + k}"} for k in range(3 if naming else 1)]
        if n % 7 == 0:
            instances.append({**inst, "unit": "s2"})                                        # a second passage of the same fact
        key.append({"item_id": f"G{n}", **ids, "stratum": stratum})
        parts.append({"item_id": f"G{n}", "split": "test" if test else "dev"})
        unsure, unlabelled = (n % 40 in rest and not (flip_test and test) for rest in ((5, 11), (9, 12)))
        label = "unsure" if unsure else "yes" if yes != (flip_test and test) else "no"
        if not unlabelled:
            labels.append({"item_id": f"G{n}", "label": label, "reason": "" if label == "yes" else "flipped" if flip_test and test
                           else ("not_stated", "wrong_entity")[n % 2], "source": "B" if flip_test and test else "AB"[n % 2]})
        notes["annotator_A" if n % 2 else "annotator_B"].append(
            {"item_id": f"G{n}", "note": "Borderline, see §18" if n % 9 == 0 else "clear" if not (flip_test and test) else "changed"})
    instances += [dict(i) for i in instances if i["object"] in ("Q103", "Q1010")]           # listed twice; Q103 is a gold item
    for name, rows in (("key", key), ("gold_labels", labels), ("split", parts), *notes.items()):
        write_csv(gold / f"{name}.csv", rows)
    write_jsonl(folder / "instances.jsonl", instances)
    write_jsonl(folder / "roots.jsonl", [{"root": f"Q{k}", "infobox_fields": k % 2, "edges": 10 ** (k % 4 + 2)} for k in range(11)])
    write_csv(folder / "seeds.csv", [{"qid": f"Q{k}", "categories": ("Arts", "History|Arts")[k % 2]} for k in range(11)])
    write_jsonl(folder / "reference.jsonl", [i for i in instances if i["predicate"] != "P2"])
    true = {tuple(k[x] for x in IDS): labels_by_item(labels).get(k["item_id"]) == "yes" for k in key if parts[int(k["item_id"][1:])]["split"] == "dev"}
    for run, model in (("roberta_b1", "FacebookAI/roberta-large-mnli"), ("deberta_b2", "microsoft/deberta-v3-large")):
        scores = folder / "scores" / run
        scores.mkdir(parents=True)
        pairs, seen = [], set()
        for i in instances:
            ids = tuple(i[x] for x in IDS)
            if ids in seen:
                continue
            seen.add(ids)
            for template, sets in TEMPLATES:
                p = rng.random() ** (0.5 if true.get(ids, rng.random() < 0.5) else 1.5)
                pairs.append({**dict(zip(IDS, ids)), "template": template, "sets": list(sets), "p_entail": round(p, 2 if len(pairs) % 9 else 1),
                              "p_contra": round(0.8 * rng.random(), 4)})
        write_jsonl(scores / "pairs.jsonl", pairs)
        (scores / "manifest.json").write_text(json.dumps({"model": model, "bank": f"/runs/bank/{run.split('_')[1]}"}), encoding="utf-8")
    head = ("property_id", "direction", "template", "source", "reviewed", "usable")
    for name, changed in (("b1", "a"), ("b2", "c")):
        rows = [("P1", "forward", "a", "reviewed", "True", "True"), ("P2", "forward", changed, "reviewed", "True", "True"),
                ("P3", "forward", "a", "generated", "" if name == "b1" else "True", "True"), ("P4", "inverse", "a", "generated", "", "True"),
                ("P4", "inverse", f"generic {name}", "generic", "", "True")]
        (folder / f"{name}.tsv").write_text("\n".join("\t".join(r) for r in (head, *rows)) + "\n", encoding="utf-8")


def labels_by_item(labels):
    return {r["item_id"]: r["label"] for r in labels}
