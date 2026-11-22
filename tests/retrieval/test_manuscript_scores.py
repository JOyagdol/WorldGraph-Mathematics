from itertools import product
from math import fsum, log1p
import random

import pytest

from citygml_sg.ovg.validation.oracle_observation import normalize_observation
from citygml_sg.retrieval.manuscript_scores import ManuscriptReference


def node(identifier, label, category, subtype=None):
    return {"id": identifier, "label": label, "category": category, "subtype": subtype}


def edge(identifier, source, relation, target, strength=1):
    return {"id": identifier, "source": source, "target": target, "type": relation,
            "gamma": strength, "epsilon": 1}


def room(identifier, nodes, edges=()):
    return {"room_id": identifier, "nodes": [node(identifier, "Room", "room"), *nodes],
            "edges": list(edges)}


def observation(objects, relations=()):
    return normalize_observation({"objects": objects, "relations": list(relations)})


def observed(alias, label, category, confidence=1):
    return {"alias": alias, "type": label, "category": category, "confidence": confidence}


def test_duplicate_key_tradeoff_exact_and_gap():
    ref = ManuscriptReference([room("r", [node("t", "Furniture", "table"),
                                         node("f", "BoundarySurface", "floor", "FloorSurface")],
                                    [edge("attachment", "t", "ATTACHED_TO", "f")])])
    q = observation([observed("a", "Furniture", "table", 0.9), observed("b", "Furniture", "table", 0.8),
                     observed("floor", "FloorSurface", "floor")], [["b", "ATTACHED_TO", "floor"]])
    exact = ref.rank(q, variant="exact")["ranking"][0]
    cf = ref.rank(q, variant="category_first")["ranking"][0]
    objects = ref.rank(q, variant="objects_only")["ranking"][0]
    assert exact["relation_numerator"] == 1 and cf["relation_numerator"] == 0
    assert exact["object_numerator"] < cf["object_numerator"] == objects["object_numerator"]
    assert 0 < exact["score"] - cf["score"] <= cf["gap_bound"]
    assert exact["edge_matches"][0]["stored_edge_id"] == "attachment"
    assert cf["ambiguous_edge_count"] == 1


def test_map_vocabulary_subtype_keys_surfaces_threshold_and_ties():
    wall = node("w", "BoundarySurface", "wall", "WallSurface")
    nodes = [wall, node("door", "Opening", "door", "Door")]
    a = room("a", nodes, [edge("host", "door", "HOSTED_BY", "w")])
    b = room("b", nodes, [edge("host", "w", "HOSTED_BY", "door")])
    ref = ManuscriptReference([b, a])
    q = observation([observed("door", "Opening", "door"), observed("wall", "WallSurface", "wall"),
                     observed("invisible_key", "Furniture", "sink"), observed("generic", "Opening", "opening")],
                    [{"source": "door", "type": "HOSTED_BY", "target": "wall", "weight": 0.5}])
    found = ref.rank(q, variant="exact")
    assert found["denominator"] == pytest.approx(2 * log1p(2 / 3) + 0.5)
    assert [row["score_tie_size"] for row in found["ranking"]] == [1, 1]
    assert found["ranking"][0]["score"] == 1 and found["ranking"][0]["gap_bound"] == 0
    assert found["ranking"][1]["relation_numerator"] == 0
    tied = ref.rank(q, variant="exact", anchor_threshold=0.6)["ranking"]
    assert [r["room_id"] for r in tied] == ["a", "b"]
    assert all((r["best_tie_rank"], r["worst_tie_rank"]) == (1, 2) for r in tied)
    assert ref.rank(observation([observed("s", "Installation", "sink")]), variant="exact")["ranking"] == []
    q = observation([observed("wrong_label", "Furniture", "door")])
    assert ref.rank(q, variant="exact")["ranking"][0]["score"] == 0


def test_tolerant_directed_edges_and_forced_room():
    nodes = [node("a", "Furniture", "chair"), node("b", "Furniture", "table")]
    ref = ManuscriptReference([room("r", nodes, [edge("touch", "a", "TOUCHES", "b", 0.6),
                                                edge("intersects", "a", "INTERSECTS", "b", 0.8),
                                                edge("reverse", "b", "ADJACENT_TO", "a"),
                                                edge("inside", "a", "INSIDE", "r")])])
    q = observation([observed("chair", "Furniture", "chair"), observed("table", "Furniture", "table")],
                    [["chair", "ADJACENT_TO", "table"], ["chair", "INSIDE", "Room"]])
    r = ref.rank(q, variant="exact")["ranking"][0]
    assert r["relation_numerator"] == pytest.approx(1.8)
    assert {m["stored_edge_id"] for m in r["edge_matches"]} == {"intersects", "inside"}
    assert {"observation_id": "__context__Room", "candidate_id": "r"} in r["node_matches"]
    assert r["score"] == ref.rank(q, variant="category_first")["ranking"][0]["score"]


def test_against_independent_exhaustive_partial_injections():
    rng = random.Random(104)
    ref_ids = ["a", "b", "c"]
    for _ in range(20):
        stored = [edge(f"{a}{b}", a, "ABOVE", b, rng.random()) for a in ref_ids for b in ref_ids
                  if rng.random() < 0.45]
        quality = {(e["source"], e["target"]): e["gamma"] for e in stored}
        ids = ["w", "x", "y", "z"]
        observed_weights = {a: 0.2 + 0.8 * rng.random() for a in ids}
        q_edges = [(a, b) for a in ids for b in ids if rng.random() < 0.22]
        q = observation([observed(a, "Furniture", "chair", w) for a, w in observed_weights.items()],
                        [[a, "ABOVE", b] for a, b in q_edges])
        ref = ManuscriptReference([room("r", [node(a, "Furniture", "chair") for a in ref_ids], stored)])
        result = ref.rank(q, variant="exact")
        best = 0
        best_relation = 0
        for assignment in product([None, *ref_ids], repeat=len(ids)):
            selected = [v for v in assignment if v is not None]
            if len(set(selected)) != len(selected):
                continue
            m = dict(zip(ids, assignment))
            obj = fsum(observed_weights[a] * log1p(1 / 2) for a in ids if m[a] is not None)
            rel = fsum(quality.get((m[a], m[b]), 0) for a, b in q_edges)
            best = max(best, obj + rel)
            best_relation = max(best_relation, rel)
        exact = result["ranking"][0]["score"]
        assert exact == pytest.approx(best / result["denominator"])
        cf = ref.rank(q, variant="category_first")["ranking"][0]
        assert -1e-12 <= exact - cf["score"] <= cf["gap_bound"] + 1e-12
        relation = ref.rank(q, variant="relations_only")
        if q_edges:
            assert relation["denominator"] == len(q_edges)
            assert relation["ranking"][0]["object_numerator"] == 0
            assert relation["ranking"][0]["score"] == pytest.approx(best_relation / len(q_edges))
        else:
            assert relation["status"] == "abstained_no_evidence"


def test_relations_only_abstains_on_zero_weight_and_ranks_unmatched_positive_evidence():
    ref = ManuscriptReference([room("r", [node("s", "Furniture", "sofa")]),
                               room("t", [node("s", "Furniture", "sofa")])])
    nodes = [observed("sofa", "Furniture", "sofa")]
    assert ref.rank(observation(nodes), variant="relations_only")["ranking"] == []
    q = observation(nodes, [["sofa", "INSIDE", "Room"]])
    report = ref.rank(q, variant="relations_only")
    assert report["denominator"] == 1 and report["status"] == "completed"
    assert all(r["score"] == 0 and r["score_tie_size"] == 2 for r in report["ranking"])
