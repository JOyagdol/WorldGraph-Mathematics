import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from neo4j import READ_ACCESS

from scripts.retrieval import run_final_cypher_cases as cases


def synthetic_spec():
    common = {"observed_objects": [], "min_doors": 1, "floor_surface_types": ["FloorSurface"]}
    furnished = {**common, "default_object_weight": 1, "furniture_keywords": []}
    return {
        "room_to_space": {"r1": "closed", "r2": "open", "r3": "open", "r4": "hall"},
        "cases": {
            "kitchen": {**furnished, "observed_objects": ["kitchen"]},
            "living": {**furnished, "observed_objects": ["living"]},
            "sparse": {**common, "observed_objects": ["sparse"], "min_windows": 1,
                       "door_weight": 1, "installation_keywords": [], "installation_target_ids": [],
                       "installation_weight": 1, "wall_surface_types": ["WallSurface"]},
        },
    }


ROWS = [
    {"room_id": "r3", "total_score": 4}, {"room_id": "r1", "total_score": 4},
    {"room_id": "r4", "total_score": 1}, {"room_id": "r2", "total_score": 0},
]


def test_read_session_warmup_and_rotated_complete_pool(monkeypatch, tmp_path, capsys):
    spec = synthetic_spec()
    spec_file = tmp_path / "cases.json"
    spec_file.write_text(json.dumps(spec))
    monkeypatch.setattr(sys, "argv", ["run_final_cypher_cases", "--config", "unused", "--cases", str(spec_file)])
    config = SimpleNamespace(uri="bolt://fixture.invalid", database="test", username="demo", password="")
    monkeypatch.setattr(cases, "load_project_config", lambda path: SimpleNamespace(neo4j=config))
    session = MagicMock()
    requests = []

    def run(query, params=None):
        reply = MagicMock()
        if params is None:
            assert not requests and query == "RETURN 1 AS ok"
            reply.single.return_value = {"ok": 1}
        else:
            assert query.startswith("MATCH (r:Room) WHERE r.id IN $v16_physical_room_ids\n")
            assert params["limit"] == 4 and params["v16_physical_room_ids"] == sorted(spec["room_to_space"])
            requests.append(params["observed_objects"][0])
            reply.data.return_value = ROWS
        return reply

    session.run.side_effect = run
    driver_factory = MagicMock()
    driver = driver_factory.return_value.__enter__.return_value
    driver.session.return_value.__enter__.return_value = session
    monkeypatch.setattr(cases.GraphDatabase, "driver", driver_factory)
    ticks = [0, 500_000_000]
    for duration_ms in [100, 1, 2, 3]:
        for _ in range(3):
            start = ticks[-1] + 100
            ticks.extend((start, start + 1000, start + duration_ms * 1_000_000))
    monkeypatch.setattr(cases, "perf_counter_ns", iter(ticks).__next__)

    cases.main()
    driver.session.assert_called_once_with(database="test", default_access_mode=READ_ACCESS)
    assert requests == ["kitchen", "living", "sparse", "kitchen", "living", "sparse",
                        "living", "sparse", "kitchen", "sparse", "kitchen", "living"]
    report = json.loads(capsys.readouterr().out)
    assert (report["physical_rooms"], report["spaces"], report["preflight_ms"]) == (4, 3, 500)
    assert sum(c["warmup"] for c in report["calls"]) == 3
    for summary in report["cases"].values():
        assert (summary["mean_ms"], summary["sample_sd_ms"]) == (2, 1)
        assert [(r["space"], r["winning_room_id"], r["rank_interval"]) for r in summary["ranking"]] == [
            ("open", "r3", [1, 2]), ("closed", "r1", [1, 2]), ("hall", "r4", [3, 3])]


def test_rejects_incomplete_room_pool_unsorted_scores_and_missing_parameter():
    spec = synthetic_spec()
    with pytest.raises(ValueError, match="every physical room"):
        cases.rank_spaces([*ROWS[:3], ROWS[0]], spec["room_to_space"])
    with pytest.raises(ValueError, match="descending score"):
        cases.rank_spaces(list(reversed(ROWS)), spec["room_to_space"])
    del spec["cases"]["kitchen"]["furniture_keywords"]
    with pytest.raises(ValueError, match="kitchen is missing query parameters"):
        cases.prepare_cases(spec)
