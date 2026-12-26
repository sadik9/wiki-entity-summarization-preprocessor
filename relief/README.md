# RELIEF

RElation extraction via LexIcal-matching and Entailment-based Filtering: a new ground-truth annotation pipeline for WikES. It decides which of an entity's existing Wikidata edges its Wikipedia lead section and infobox express, and it never invents triples.

- Plan and decisions: `RELIEF-plan.md` (thesis folder)
- What counts as ground truth: [`docs/ground-truth-policy.md`](docs/ground-truth-policy.md)
- Gold-set labelling: [`docs/annotation-guidelines-explained.md`](docs/annotation-guidelines-explained.md)
- Template-bank review: [`docs/template-review-guidelines.md`](docs/template-review-guidelines.md)
- What changed in the code since the published ground truth, and its effect (about 1.6% of the facts, nearly all in 17 seeds): [`docs/rebuilding-the-ground-truth.md`](docs/rebuilding-the-ground-truth.md)

## Running it (Docker)
RELIEF runs as the `relief` service of this repository's `compose.yaml`, next to Postgres and Neo4j, with GPU access.

```bash
# once: data folders and settings (adds RELIEF_RUNS_PATH, RELIEF_MODELS_PATH, RELIEF_DEVICE to an existing .env)
bash config-files-generator.sh

# build the image; records the git commit in it
bash relief/docker-build.sh

# verify GPUs, Postgres and Neo4j from inside the container
docker compose run --rm relief check

# tests (unit tests always; database tests with RELIEF_INTEGRATION=1)
docker compose run --rm --entrypoint pytest relief -q
docker compose run --rm -e RELIEF_INTEGRATION=1 --entrypoint pytest relief -q
```

- `relief-runs` and `models` folders are mounted from the host, so results and model downloads survive container restarts.
- Per-machine settings (`RELIEF_DEVICE`, paths) live in `.env`.
- On Docker Desktop (Windows + WSL2), run `docker compose` from the WSL distribution that holds the data, not from Windows.

## A new seed set
The steps and thresholds are in `RELIEF-plan.md`, "Phase 7 in detail"; the full guide (`docs/reuse.md`) is still to be written.

```bash
relief seeds from-titles --titles titles.csv --seed-set NAME --out seeds.csv
relief extract --seeds seeds.csv --run-id RUN                         # skips roots with more than 1,000,000 edges
relief score --run-id RUN --bank /runs/bank/full-v1                   # GPU; one scores folder per bank
relief seeds check --run-id RUN --bank /runs/bank/full-v1 --write-run RUN-usable
relief templates new-version --from /runs/bank/full-v1 --to /runs/bank/full-v2
relief templates review-sheet --bank /runs/bank/full-v2 --usage-run RUN-usable --scores /runs/RUN-usable/scores/roberta_full-v1/pairs.jsonl
relief templates apply-review --bank /runs/bank/full-v2 --usage-run RUN-usable --sheet /runs/filled_sheet.csv
relief score --run-id RUN-usable --bank /runs/bank/full-v2
relief gold sample --run-id RUN-usable                                # then copy the sheets out and label them
relief gold report --gold-dir DIR --agreement-only                    # after the overlap; `gold second-round` if it fails
relief gold report --gold-dir DIR --instances INSTANCES               # writes gold_labels.csv
relief evaluate --gold-dir DIR --instances INSTANCES --scores PAIRS [--scores PAIRS2] --seeds seeds.csv --tau 0.63 --out OUT
relief evaluate ... --final                                           # opens the test part: once, with every bank in this one call
relief summarise --run-id RUN-usable --bank /runs/bank/full-v2 --tau T
relief stats --run-id RUN-usable --seeds seeds.csv
```

`gold report`, `gold second-round` and `evaluate` need neither a database nor a GPU; run them where the labelled sheets are. Keep `roots.jsonl` next to `instances.jsonl` for the results by infobox and edges.

The Docker image only contains the repository as it was built: put your own files (titles, seeds, filled-in sheets) into the mounted runs folder and refer to them as `/runs/...`. Folders the container creates belong to root, so copy files into the runs folder itself, not into those.

## Running it without Docker (development)
```bash
pip install -r relief/requirements.lock
pip install --no-deps -e relief
relief check          # reads the repository's .env; DB_HOST/NEO4J_HOST=localhost
```

## Layout
| Path | Contents |
|---|---|
| `src/relief/csvio.py` | reads CSV files edited in Excel (BOM, semicolons) |
| `src/relief/config.py` | settings from environment variables (same names as the preprocessor's `.env`) |
| `src/relief/db.py` | Postgres (UTF-8) and Neo4j connections |
| `src/relief/checks.py`, `cli.py` | `relief check` and the command line |
| `src/relief/{text,policy,seeds,anchors,candidates,mentions,align,gold}.py` | Phase 1: candidate extraction (R1–R4) and the gold-set sample |
| `src/relief/properties.py`, `resources/` | Phase 2: property counts, metadata, symmetric/inverse shares (`relief_properties`); `resources/infobox-field-labels.tsv`: readable infobox field names (`majorwins` → "major wins") |
| `src/relief/infobox_stats.py` | Phase 2: infobox field statistic (`relief_infobox_*`) |
| `src/relief/templates.py` | Phase 2: template bank (generated with a local LLM) |
| `src/relief/nli.py`, `template_checks.py`, `review.py` | Phase 2: NLI checks, review sheet, review import |
| `src/relief/{scoring,evaluate,summaries,relations,stats}.py` | Phases 3–4: NLI scores, τ on the gold set, ground truth, statistics |
| `src/relief/seed_check.py`, `seeds.py` | Phase 7: is a new seed set usable, seed files from titles |
| `docs/` | ground-truth policy, annotation guidelines, template-review guidelines, effect of later code changes on the published ground truth |
| `pilot/` | pilot seeds and gold-set annotation sheets (one folder per sample) |
| `template-bank/` | template-bank review sheets (one folder per bank, e.g. `full-v1`) |
| `seeds/` | seed files (`wikies_seeds.csv`) and the titles of the Phase 7 seed set (`vital3_titles.csv`) |
| `scripts/` | `property_resource.py` (builds `resources/wikidata-properties-2023.tsv`), `vital_articles.py` (Phase 7 titles), `label_count.py` (how many gold labels are enough), `check_gold_sheet.py` (checks labelled gold sheets when they are handed in, and lists where two annotators differ) |
| `tests/` | unit tests, plus integration tests against the restored 2023 databases |
| `requirements.lock` | exact versions of the working environment on `sol` (CUDA 12.6 PyTorch) |
| `Dockerfile`, `docker-build.sh` | the image |
