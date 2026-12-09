# Reproduce the final room-ranking evaluation

## Score prepared observations

The [cohort runner](../../scripts/retrieval/run_final_room_retrieval.py) computes Full, Exact joint, Category-first, Objects only and Relations only for every prepared observation. It writes complete candidate rankings to `rankings.jsonl` and records the source revision, configuration, map and observation hashes in `run_manifest.json`. Supplying target labels adds a separate evaluation ledger after all scoring finishes.

The [README example](../../README.md#run-the-public-example) uses a small synthetic snapshot. For an evaluation on named spaces, supply `--reference-bundle` with one prepared room graph per candidate. The study prepared ten candidate graphs by scoping opening membership in each source room and taking the union of E102 and E103. The [reference preparation guide](hosted_reference.md) documents this operation. A plain `--graph-json` snapshot treats each extracted room as a separate candidate.

```powershell
python scripts/retrieval/run_final_room_retrieval.py --reference-bundle scoped_candidates.json --manifest queries.json --targets targets.json --output-dir data/output/ranked-cohort
```

The manifest is a JSON list of objects with `query_id` and `observation` (path relative to the manifest). The optional targets file contains the same query IDs, their `target_room_id` in the candidate bundle and a Boolean `in_table8`. The study sets this flag for E101 and E102+E103. The E104 queries remain in the full-cohort evaluation. See [example observations](../../tests/fixtures/final_retrieval/queries.json) and [example evaluation labels](../../tests/fixtures/final_retrieval/targets.json).

### Scoring

The primary exact score uses a directed, injective node correspondence and IDF for the full (label, subtype, category) key. Every retained non-room anchor, including a surface, contributes to the node term. Category-first fixes node assignments by key and weight before scoring their relations. Objects only retains node evidence and Relations only retains edge evidence. See the [mathematical objectives](manuscript_scores.md).

Full orders candidates by the exact score first. Within each tied score group it compares, in descending order:

1. The normalized object score on Furniture, Installation and Opening anchors, using category-level IDF.
2. The fraction of ordered samples of distinct hosted openings that satisfy the observed types and pairwise wall identities.
3. The optimized secondary joint score on object and relation evidence.
4. The secondary relation numerator among optimal assignments.

The final three terms activate for multiple openings sharing a host wall, or a single scored opening with its hosting edge as the only observed edge. Otherwise Full uses only the first secondary term. The opening fraction uses exact integer arithmetic. The scorers round the primary score and scalar secondary terms to twelve decimal places for tie grouping. An abstaining secondary scorer preserves the primary tie. A primary abstention returns no ranking. Space IDs determine the display order inside ties. The cohort runner uses the [context-assignment evaluator](../../src/citygml_sg/retrieval/graph_matching/opening_context_certificate.py) used for the reported Full timing. Its active scoring relations must connect a scored object to a context node.

## Aggregate a rank ledger

```powershell
python scripts/retrieval/summarize_paper_results.py --ledger tests/fixtures/paper_results/intervals.jsonl --timings tests/fixtures/paper_results/warm_pass_means.jsonl
```

This example contains synthetic intervals and synthetic pass means. For your own data, pass the scoring run’s `target_intervals.jsonl`. Each JSON line has `query_id`, `method`, `in_table8`, `candidate_count`, `abstained`, `target_rank_low` and `target_rank_high`. An abstention uses two null ranks. The command checks for duplicate and missing method rows, invalid intervals and cohort inconsistencies. Add `--format json` for machine-readable results. Add `--check-paper-counts` when checking the full paper cohorts, which have ten candidates, 336 queries overall, 304 for Table 8, and 82 all-candidate ties and 222 remaining queries within Table 8.

For a target interval [l, u], Hit@k is the number of positions at or above the cutoff (positions ≤ k) divided by u − l + 1. Reciprocal rank averages 1/j over j = l, …, u. Target rank is the interval midpoint. An abstention earns zero hit and reciprocal-rank credit and receives target rank N + 1 for N candidates. A unique first-place hit requires [1, 1]. Table 9 partitions Table 8 using Full’s output, then Table S1 evaluates all five settings on the same remaining queries.

If supplied, the timing ledger contains one record per cohort, method and measured pass with `cohort`, `method`, `pass` (1, 2, 3), `query_count` and `mean_ms`. Table 8 uses `table8`, and Table S1 uses `remaining` with **separate measurements of the 222-query cohort**. The reported standard deviation is the sample SD across three pass means. Accuracy scoring in a fresh process does not by itself reproduce the archived CPU times.

## Live Cypher scenarios

The [Table 6 runner](../../scripts/retrieval/run_final_cypher_cases.py) uses the [registered Cypher templates](../../src/citygml_sg/retrieval/query_generator/room_localization.py). Supply a local read-only Neo4j connection and your own physical-room-to-space mapping. The cases file is a JSON object with these fields:

| Field | Value |
|---|---|
| `room_to_space` | Map each physical Room ID to its evaluation space. Use the same space ID for the two members of an open-plan space. |
| `cases.kitchen`, `cases.living` | Parameter objects for the `combined_room_score` template. |
| `cases.sparse` | Parameter object for the `opening_boundary_room_score` template. |

The scenario `params` from [room_localization_queries.py](../../scripts/retrieval/room_localization_queries.py) can be used directly. The runner supplies the complete physical ID list and query limit from the mapping. The paper used 11 physical IDs and ten named spaces.

```powershell
python scripts/retrieval/run_final_cypher_cases.py --config configs/default.local.yaml --cases cases.local.json
```

After a connection preflight, the runner performs one warm-up per scenario, then three measured rounds with rotated case order. It fetches the entire physical-room pool, retains the highest-scoring member of each named space, and reports the native display rank and inclusive score-tie interval. The measured interval starts before query submission and ends after space grouping. Its output exposes the preflight time, individual call times, query hashes and grouped rankings.

## Evidence for the manuscript numbers

| Reported experiment | Recorded checkout | SHA-256 of archived input or source |
|---|---|---|
| Three live Cypher cases, Table 6 | [7fead03](https://github.com/JOyagdol/WorldGraph-Mathematics/tree/7fead0326c5bc80705f120701374f71a48426f00) plus the historical profiling script | Script `67810eb22d6dbeac17b7fd816a58b3f2bf0534e4056a166d5846b17a2cf6d928` |
| Corrected candidate map, 336-query rankings | [b1871de](https://github.com/JOyagdol/WorldGraph-Mathematics/tree/b1871de1936281834e970e65659c915a4efb05c3) plus the frozen run sources | Source archive `22d1d9aef9d17b743f72a7fbaaf671f343f71a5ac29e44f3bd2830802d3c1ac7` |
| Table 8, 304-query timing replay | [deb471b](https://github.com/JOyagdol/WorldGraph-Mathematics/tree/deb471bc6ea208a9d2b2d4cbf4ca79a9f514a2a7) plus the timing harness | Source archive `15be9404dee9bb84f3dd91de6569a20f5081e19be8666cc19131d7a52c1f5d49` |

The release cohort runner was replayed against the privately held input bundle. All 1,680 query–method reports across the five settings agreed with the archived reports. Reaggregating the target intervals and historical pass means reproduced Tables 8, 9 and S1 at the paper’s precision. Replaying the archived physical-room rows also reproduced all three Table 6 space rankings. The public fixtures allow independent execution of the comparison and aggregation rules on synthetic inputs.
