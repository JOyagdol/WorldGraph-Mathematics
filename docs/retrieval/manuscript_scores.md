# Manuscript correspondence scores

`manuscript_key_correspondence_v1` implements room-ranking objectives from Eqs. (19)–(25). The frozen reference is a pool of directed room graphs. Each graph has one room node, canonical node labels, subtypes and categories, and stored edge strengths. A single normalized Observed View Graph is the query.

| Variant | Computation |
| --- | --- |
| `exact` | Find an injective, equal-key correspondence maximizing the total node and edge evidence. |
| `category_first` | Within each key, pair observation nodes in descending weight and then alias order with stored nodes in identifier order. Evaluate the relations for that fixed assignment. |
| `objects_only` | Use the same node correspondence with only the object term active in the numerator and denominator. |
| `relations_only` | Set α to zero and maximize edge evidence over all admissible correspondences, using the same exact solver. An observation with zero retained edge weight yields an abstention. A positive edge denominator with no positive match yields tied zero scores. |

Each score uses the same candidate pool to compute inverse room frequency for the full (label, subtype, category) key. Every non-room anchor, including a surface, contributes node weight. Categories absent from the candidate graphs are filtered before scoring. A zero normalizer yields an abstention. The unknown room placeholder always maps to the candidate room and contributes zero node weight. A generic opening matches only its exact key. Anchor selection applies the positive weight and threshold conditions to both nodes and edges.

The relation lookup keeps directed endpoints and the compatibility pairs in Definition 7. For each observed edge it uses one strongest stored edge, resolving ties by stored edge ID. The evidence report names both edges and the matched endpoints. The exact solver enumerates consistent assignments of positive relation witnesses. With those endpoints fixed, the remaining nodes can be matched optimally within each key by weight. At least one branch includes optimal witnesses for every positive relation under an optimal correspondence. Complexity is exponential in the worst case.

Every ranked row reports object and relation numerators, matched nodes and edges, and its ambiguity bound from Theorem 1. The rank display sorts by score, then by relation numerator and room ID. Score ties are evaluated at 12 decimal places and reported as an inclusive rank interval. A unique top result requires a singleton first-place interval.

From the repository root in PowerShell, run the example with the synthetic room graphs:

```powershell
.\.venv\Scripts\python.exe scripts/retrieval/run_manuscript_scores.py --graph-json tests/fixtures/oracle/reference_graph.json --observation tests/fixtures/oracle/observations/opening_context.json --variant exact
```

The program writes the complete ranking and its matched evidence to standard output. For already prepared room graphs, supply `--reference-bundle` with a JSON object containing `reference_candidates`. The preprocessing choice and pool define the reference graph and its IDF values. Within Python, prepare `ManuscriptReference(candidates)` once and call `.rank(normalize_observation(raw), variant=...)` separately for each observation and objective.
