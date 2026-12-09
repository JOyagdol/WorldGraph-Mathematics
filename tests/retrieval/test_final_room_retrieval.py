import json
from pathlib import Path

import pytest

from scripts.retrieval.run_final_room_retrieval import index_rows, main

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
GRAPH = FIXTURES / "oracle" / "reference_graph.json"
QUERIES = FIXTURES / "final_retrieval" / "queries.json"
TARGETS = FIXTURES / "final_retrieval" / "targets.json"


@pytest.mark.parametrize("row", [
    {"query_id": " padded", "observation": "view.json"},
    {"query_id": "test", "observation": "view.json", "target_room_id": "room_a"},
])
def test_inference_manifest_rejects_inconsistent_ids_and_evaluation_fields(row):
    with pytest.raises(ValueError):
        index_rows([row], {"observation"})


def test_five_rankings_and_target_intervals(tmp_path):
    destination = tmp_path / "out"
    args = ["--graph-json", str(GRAPH), "--manifest", str(QUERIES)]
    assert main([*args, "--targets", str(TARGETS), "--output-dir", str(destination)]) == 0
    rows = [json.loads(s) for s in (destination / "target_intervals.jsonl").read_text().splitlines()]
    assert len(rows) == 20
    by_pair = {(r["query_id"], r["method"]): r for r in rows}
    assert len(by_pair) == len(rows)
    typed = by_pair["typed_chair", "full"]
    assert (typed["target_rank_low"], typed["target_rank_high"]) == (1, 3)
    abstention = by_pair["typed_chair", "relations_only"]
    assert abstention["abstained"] and abstention["target_rank_low"] is None
    assert abstention["target_rank_high"] is None
    assert not by_pair["hosted_window", "full"]["in_table8"]
    assert by_pair["chair_pair", "exact"]["target_rank_low"] == 1
    assert by_pair["chair_pair", "category_first"]["target_rank_low"] == 2

    unlabeled = tmp_path / "unlabeled"
    assert main([*args, "--output-dir", str(unlabeled)]) == 0
    assert (unlabeled / "rankings.jsonl").read_bytes() == (destination / "rankings.jsonl").read_bytes()
    assert not (unlabeled / "target_intervals.jsonl").exists()


def test_missing_target_aborts_without_partial_publication(tmp_path):
    labels = json.loads(TARGETS.read_text())
    targets = tmp_path / "labels.json"
    targets.write_text(json.dumps(labels[1:]))
    dest = tmp_path / "out"
    with pytest.raises(ValueError, match="IDs must match"):
        main(["--graph-json", str(GRAPH), "--manifest", str(QUERIES),
              "--targets", str(targets), "--output-dir", str(dest)])
    assert not dest.exists()


def test_unsupported_opening_objective_aborts_without_partial_publication(tmp_path):
    observation = FIXTURES / "oracle" / "observations" / "opening_context.json"
    queries = tmp_path / "queries.json"
    queries.write_text(json.dumps([{"query_id": "wall_to_floor", "observation": str(observation)}]))
    dest = tmp_path / "out"
    with pytest.raises(ValueError, match="wall_to_floor: Unsupported active relation"):
        main(["--graph-json", str(GRAPH), "--manifest", str(queries), "--output-dir", str(dest)])
    assert not dest.exists()
