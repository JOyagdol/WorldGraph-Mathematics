from copy import deepcopy

import pytest

from citygml_sg.retrieval.hosted_reference import (
    build_hosted_support_ledger, scope_hosted_by, scope_opening_nodes,
)
from .test_hosted_reference import candidates, fixture


@pytest.mark.parametrize("room_link", [False, True])
def test_node_and_incident_edges_follow_host_scope_unless_room_has_direct_evidence(room_link):
    snapshot, geometry = fixture()
    if room_link:
        snapshot["edges"].append({"id": "connection", "source_id": "opening", "target_id": "b",
                                  "relation": "CONNECTS", "properties": {}})
    ledger = build_hosted_support_ledger(snapshot, geometry)
    initial = candidates(snapshot)
    for c in initial:
        c["edges"] = [e for e in c["edges"] if e["type"] != "CONNECTS" or e["target"] == c["room_id"]]
    frozen = scope_hosted_by(initial, ledger, snapshot)
    before = deepcopy(frozen)
    result = scope_opening_nodes(frozen, ledger, snapshot)
    assert frozen == before
    owner, other = result
    assert owner["nodes"] == before[0]["nodes"] and owner["edges"] == before[0]["edges"]
    assert ("opening" in {n["id"] for n in other["nodes"]}) == room_link
    assert any(e["type"] == "HAS_OPENING" for e in other["edges"]) == room_link
    assert all(e["type"] != "HOSTED_BY" for e in other["edges"])
    assert ("opening" in owner["membership"]["shared_node_ids"]) == room_link


def test_globally_unresolved_opening_keeps_baseline_candidates():
    snapshot, geometry = fixture()
    geometry["nodes"].pop("core")
    ledger = build_hosted_support_ledger(snapshot, geometry)
    assert ledger["relations"][0]["status"] == "unresolved"
    before = scope_hosted_by(candidates(snapshot), ledger, snapshot)
    result = scope_opening_nodes(before, ledger, snapshot)
    assert [c["nodes"] for c in result] == [c["nodes"] for c in before]
    assert [c["edges"] for c in result] == [c["edges"] for c in before]


def test_mismatched_ledger_and_pregrouped_candidates_are_rejected():
    snapshot, geometry = fixture()
    ledger = build_hosted_support_ledger(snapshot, geometry)
    before = scope_hosted_by(candidates(snapshot), ledger, snapshot)
    incorrect = deepcopy(ledger)
    incorrect["geometry_errors"]["unexpected"] = "changed ledger"
    with pytest.raises(ValueError, match="ledger differs"):
        scope_opening_nodes(before, incorrect, snapshot)
    before[0]["space_group"] = {"member_room_ids": ["a", "b"]}
    with pytest.raises(ValueError, match="before grouping"):
        scope_opening_nodes(before, ledger, snapshot)
