# WikES 1.0.5-relief (variant A): reports

The 48 published WikES 1.0.5 files (4 sets × s/m/l × full/train/val/test), relabelled with the RELIEF ground truth of
run `seeds-v1` (ground-truth policy §8; decisions D1–D6 in `RELIEF-plan.md`, "Phase 5 in detail"). The datasets
themselves are **local only** (sol: `~/.wikes_data/1.0.5-relief/`); they will be published with the 2026 datasets
(Phase 8). This folder holds the reports.

    # sol, conda env Wikes, DB_*/NEO4J_* from the preprocessor's .env (generator d9d3269)
    python scripts/relabel_with_relief.py --run-id seeds-v1 \
        --old-dir ~/.wikes_data/1.0.5 --out-dir ~/.wikes_data/1.0.5-relief

    # toolkit 8d8b192
    from wikes_toolkit import WikESToolkit, WikESGraph, WikESVersions
    G = WikESToolkit().load_graph(WikESGraph, WikESVersions.V1_RELIEF.WikiCinema.SMALL)            # RELIEF
    G = WikESToolkit().load_graph(WikESGraph, WikESVersions.V1_RELIEF.WikiCinema.SMALL, ground_truth="best_per_pair")
    G = WikESToolkit().load_graph(WikESGraph, WikESVersions.V1_RELIEF.WikiCinema.SMALL, ground_truth="wikes")

| File | Content |
|---|---|
| `reports/<dataset>.json` | per file: roots before/after and the dropped ones, RELIEF ground truth (placed on the summary / on its twin / added), nodes and edges added, old ground truth (published, re-read from Neo4j, recovered), components, checks a, b, d, g |
| `reports/summary.csv` | the same, one row per file |
| `reports/consistency.json` | check c: a root has the same RELIEF facts in every file (1,383 roots); 2,076 (root, fact) cases use a different copy in some file |
| `reports/toolkit_and_compare.json` | check e (toolkit counts per ground truth equal the reports, WikESGraph and PandasWikESGraph) and check f (`compare_with_v105.py` figures: roots, ground truth, mean/median per root, nodes, edges, components, Jaccard) |
| `reports/manifest.json` | run, minimum, generator commit, date, all checks passed |

Edge attributes: `summary_for` (first root), `summary_for_all` (every root, `|`-joined), `summary_best_for`,
`wikes_summary_for` / `wikes_summary_for_all` (the original ground truth from Neo4j `SUMMARY`, bug-free),
`relief_added` (edge added by the relabelling). Node attributes: `relief_added`, `relief_dropped_root`.
