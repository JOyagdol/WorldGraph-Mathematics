from pathlib import Path

import pytest

from citygml_sg.retrieval.graph_matching.joint_matcher import rank_rooms
from citygml_sg.retrieval.graph_matching.opening_context_certificate import rank_opening_context
from citygml_sg.retrieval.oracle_runner import load_run_config
from .test_opening_pattern_ranker import candidates, graph


CONFIG = load_run_config(Path(__file__).resolve().parents[2] / "configs/paper_table8_opening.yaml")["method"]


@pytest.mark.parametrize("variant", ["full", "objects_only"])
def test_certified_opening_component_agrees_with_general_solver(variant):
    query = graph(["door", "door", "window"], ["w", "w", "w"], chair=True)
    query["nodes"][1]["weight"] = 0.45
    pool = candidates()
    observed = rank_opening_context(query, pool, config=CONFIG, variant=variant)
    expected = rank_rooms(query, pool, config=CONFIG, variant=variant)
    assert observed["status"] == expected["status"] == "completed"
    assert observed["candidate_ids"] == expected["candidate_ids"]
    for left, right in zip(observed["ranking"], expected["ranking"], strict=True):
        assert (left["room_id"], left["best_tie_rank"], left["worst_tie_rank"]) == (
            right["room_id"], right["best_tie_rank"], right["worst_tie_rank"]
        )
        for field in ("score", "object_numerator", "relation_numerator"):
            assert left[field] == pytest.approx(right[field])


def test_certificate_rejects_active_relation_between_two_scoring_objects():
    query = graph(["door", "door"], ["w", "w"])
    edge = {"id": "adjacent", "source": "o0", "target": "o1", "type": "ADJACENT_TO",
            "weight": 1, "gamma": 1, "epsilon": 1}
    query["edges"].append(edge)
    pool = candidates()
    pool[0]["edges"].append(edge.copy())
    with pytest.raises(ValueError, match="one scored and one context endpoint"):
        rank_opening_context(query, pool, config=CONFIG, variant="full")
