# Indoor Localization via Soft Conjunctive Pattern Matching on a Building World Graph

This repository accompanies the manuscript on room-level indoor localization. Given an observation graph of visible objects, surfaces and relations, the method ranks candidate spaces in a CityGML building and returns a rank interval for each tie. The full ranking method first scores the evidence under a single object assignment. It uses a secondary object and opening comparison inside exact-score ties.

On **336 prepared views from one rendered development sequence**, Full achieved **64.57% tie-adjusted Hit@1** and **73.11% Hit@3** across ten spaces. The target ranked uniquely first in **203/336** views (60.42%). Those hits came from 198 of 288 views of the open-plan living room and kitchen, five of 16 E101 views, and zero of 32 E104 views. See the [research page](https://joyagdol.github.io/WorldGraph-Mathematics/) for a visual overview.

![Public framework illustration of the building reference graph, observed view graph and matching step.](docs/figures/world-graph-localization-framework.png)

*The framework diagram illustrates the map and observation inputs. The measured output is a ranking of candidate spaces, including ties.*

## Table 8 · Retrieval on 304 prepared observations

The post hoc subset contains the 16 E101 and 288 open-plan E102+E103 views. E104’s 32 queries were omitted after inspecting their ambiguity. E104 remained one of the ten candidates for every query. Full’s gain from 63.83% to 70.64% Hit@1 measures the complete secondary rule.

| Setting | Hit@1 | Hit@3 | MRR | Mean target rank | Mean warm query time ± SD (ms) |
|---|---:|---:|---:|---:|---:|
| Full | **70.64%** | **77.70%** | **0.7709** | **2.4655** | 21.763 ± 0.223 |
| Exact joint | 63.83% | 75.55% | 0.7289 | 2.6480 | 0.851 ± 0.024 |
| Category-first | 60.02% | 68.87% | 0.6853 | 3.0296 | 0.485 ± 0.014 |
| Objects only | 60.02% | 68.87% | 0.6853 | 3.0296 | 0.442 ± 0.013 |
| Relations only | 15.16% | 35.78% | 0.2946 | 6.3964 | 0.717 ± 0.011 |

Hit@k is the fraction of positions within the target’s tie interval that fall in the first k. For example, a target tied across ranks 2–4 earns 0 for Hit@1 and 2/3 for Hit@3. The CPU timer ran from normalization of a prepared observation to the returned ranking with the map in memory. Each value summarizes three measured cohort means after warm-up.

**Table 9.** All ten candidates tied on 82 of the 304 Full queries. The other 222 account for all 203 unique first-place hits and yield 93.04% tie-adjusted Hit@1. These 222 queries were selected using Full’s output from the same sequence.

## Run the public example

From the repository root with Python 3.10 or later, run these commands in PowerShell. The first script scores a synthetic map and four observations under all five settings. The second aggregates the target intervals and produces the same table formats as the paper.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe scripts/retrieval/run_final_room_retrieval.py --graph-json tests/fixtures/oracle/reference_graph.json --manifest tests/fixtures/final_retrieval/queries.json --targets tests/fixtures/final_retrieval/targets.json --output-dir data/output/final-demo
.\.venv\Scripts\python.exe scripts/retrieval/summarize_paper_results.py --ledger data/output/final-demo/target_intervals.jsonl
```

Choose a new output directory for each scoring run. A second [synthetic example with timing inputs](docs/retrieval/final_evaluation.md#aggregate-a-rank-ledger) exercises the mean and sample SD calculation. The [reproduction guide](docs/retrieval/final_evaluation.md) describes map preparation, scoring, archived timing and the optional check for the paper’s cohort sizes.

## Table 6 · Live Cypher retrieval

The query retrieves all 11 physical rooms from Neo4j. E102 and E103 form one continuous space and receive the larger of their two scores. Table 8 instead scores the union of their room graphs as one candidate.

| View | Target space | Display rank (tied interval) | Warm end-to-end time ± SD (ms) |
|---|---|---:|---:|
| Kitchen | E102+E103 | 1 (1–1) | 137.5 ± 199.4 |
| Living room, TV and sofa | E102+E103 | 1 (1–1) | 28.8 ± 12.5 |
| Sparse openings | E204 | 3 (3–5) | 70.1 ± 19.3 |

Each time covers database submission, receipt of all rows, grouping and ranking. The connection preflight and one warm-up per case preceded the three measured calls. The [Table 6 protocol](docs/retrieval/final_evaluation.md#live-cypher-scenarios) includes the runner for a local Neo4j database.

## Code, data and history

The public materials include the scoring and aggregation code, synthetic inputs, the framework illustration and aggregate manuscript results. The testbed CityGML model is access-restricted. The rendered research sequence, prepared research graphs, individual rankings and raw timing logs are held locally. The development sequence includes AI-assisted annotations and outcome-informed review. Independent human verification and evaluation on a new traversal are pending.

The [archived README at 7fead03](https://github.com/JOyagdol/WorldGraph-Mathematics/blob/7fead0326c5bc80705f120701374f71a48426f00/README.md) reports the earlier object-first experiment. Its 72.92% Hit@1 and 62.305 ms used three settings and ID-resolved display ranks on 336 queries. The [legacy runner](scripts/retrieval/run_paper_table8.py) preserves that protocol. The CityGML pipeline derives from [3DCitySG](https://github.com/JOyagdol/3DCitySG). See the [graph schema](docs/graph_schema.md) and [source provenance](docs/upstream_provenance.json).
