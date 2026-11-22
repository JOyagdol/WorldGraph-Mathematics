from copy import deepcopy
import json
from pathlib import Path

import pytest

from citygml_sg.retrieval.tie_refinement import refine_ties
from scripts.retrieval.run_manuscript_scores import main


def report(*blocks):
    rows = []
    for group in blocks:
        start = len(rows) + 1
        rows.extend({"room_id": room, "best_tie_rank": start, "worst_tie_rank": start + len(group) - 1}
                    for room in group)
    return {"candidate_count": len(rows), "method_version": "fixture", "variant": "test",
            "status": "completed", "ranking": rows}


def test_refines_only_primary_ties_and_preserves_intersection_ties():
    a = report("dcb", "a")
    b = report("a", "bc", "d")
    ranked = refine_ties(a, b, "abcd")["ranking"]
    assert [(r["room_id"], r["best_tie_rank"], r["worst_tie_rank"]) for r in ranked] == [
        ("b", 1, 2), ("c", 1, 2), ("d", 3, 3), ("a", 4, 4)]
    a["ranking"].reverse()
    assert refine_ties(a, b, "dcba")["ranking"] == ranked


def test_primary_abstention_and_secondary_abstention():
    abstained = {**report(), "candidate_count": 3, "status": "abstained_no_anchor"}
    a = report("ab", "c")
    assert refine_ties(abstained, a, "abc")["ranking"] == []
    rows = refine_ties(a, abstained, "abc")["ranking"]
    assert [(r["worst_tie_rank"], r["component_best_ranks"]) for r in rows] == [
        (2, [1, None]), (2, [1, None]), (3, [3, None])]


def test_shared_wall_control_has_its_own_report_identity():
    from citygml_sg.retrieval.opening_pattern_ranker import SHARED_WALL_ONLY
    from citygml_sg.retrieval.tie_refinement import METHOD_VERSION, SHARED_WALL_REFINEMENT

    primary = report("ab")
    secondary = report("a", "b")
    assert refine_ties(primary, secondary, "ab")["method_version"] == METHOD_VERSION
    secondary["method_version"] = SHARED_WALL_ONLY
    assert refine_ties(primary, secondary, "ab")["method_version"] == SHARED_WALL_REFINEMENT


def test_reject_incomplete_pool_and_malformed_blocks():
    valid = report("ab", "c")
    for invalid in (report("abc", "d"), report("ab", "d"), {**valid, "status": "solver_incomplete"}):
        with pytest.raises(ValueError):
            refine_ties(valid, invalid, "abc")
    malformed = deepcopy(valid)
    malformed["ranking"][2]["best_tie_rank"] = 2
    with pytest.raises(ValueError, match="intervals"):
        refine_ties(malformed, valid, "abc")


@pytest.mark.parametrize("backend", ["native", "context-certificate"])
def test_fresh_query_via_cli(backend, capsys, tmp_path):
    root = Path(__file__).resolve().parents[2]
    oracle = root / "tests/fixtures/oracle"
    # The restricted certificate covers relations incident to scored objects.
    query = json.loads((oracle/"observations/opening_context.json").read_text(encoding="utf-8"))
    query["relations"] = [edge for edge in query["relations"] if edge["type"] != "ADJACENT_SURFACE"]
    query_path = tmp_path/"openings.json"
    query_path.write_text(json.dumps(query), encoding="utf-8")
    assert main(["--graph-json", str(oracle/"reference_graph.json"),
                 "--observation", str(query_path),
                 "--opening-tie-config", str(root/"configs/paper_table8_opening.yaml"),
                 "--opening-backend", backend]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "completed"
    assert [(r["room_id"], r["best_tie_rank"], r["worst_tie_rank"]) for r in result["ranking"]] == [
        ("synthetic_room_c", 1, 1), ("synthetic_room_a", 2, 3), ("synthetic_room_b", 2, 3)]
