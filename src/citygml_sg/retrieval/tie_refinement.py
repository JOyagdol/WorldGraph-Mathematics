"""Refine ties between complete candidate rankings without using their display order."""
from collections import defaultdict

from citygml_sg.ovg.validation.oracle_observation import normalize_observation, select_anchors
from citygml_sg.retrieval.graph_matching.joint_matcher import rank_rooms
from citygml_sg.retrieval.manuscript_scores import ManuscriptReference
from citygml_sg.retrieval.opening_pattern_ranker import (
    ABSTENT, METHOD_VERSION as ORIGINAL_GATE, SHARED_WALL_ONLY, prepare_opening_patterns,
    rank_opening_evidence,
)


METHOD_VERSION = "evidence_tie_refinement_v1"
SHARED_WALL_REFINEMENT = "evidence_tie_refinement_shared_wall_v1"


def _blocks(report, pool):
    rows = report["ranking"]
    if report.get("candidate_count") != len(pool):
        raise ValueError("Component candidate count differs from reference pool")
    if "candidate_ids" in report and set(report["candidate_ids"]) != pool:
        raise ValueError("Component candidate IDs differ from reference pool")
    if report["status"] in ABSTENT:
        if rows:
            raise ValueError("Abstaining component supplied ranked candidates")
        return {}
    if report["status"] != "completed":
        raise ValueError(f"Incomplete component: {report['status']}")
    if len(rows) != len(pool) or {row["room_id"] for row in rows} != pool:
        raise ValueError("Component ranking differs from reference pool")
    by_interval = defaultdict(list)
    for row in rows:
        by_interval[row["best_tie_rank"], row["worst_tie_rank"]].append(row)
    following = 1
    for (first, last), members in sorted(by_interval.items()):
        if first != following or last != first + len(members) - 1:
            raise ValueError("Invalid component tie intervals")
        following = last + 1
    return {row["room_id"]: row["best_tie_rank"] for row in rows}


def refine_ties(primary, secondary, candidate_ids):
    """Sort by the two evidence equivalence classes and preserve surviving ties.

    A primary abstention remains an abstention. A secondary abstention contributes
    no information. Canonical IDs affect display only.
    """
    ids = tuple(candidate_ids)
    pool = set(ids)
    if not ids or len(ids) != len(pool):
        raise ValueError("A nonempty pool of distinct candidate IDs is required")
    first = _blocks(primary, pool)
    second = _blocks(secondary, pool)
    result = {
        "method_version": (SHARED_WALL_REFINEMENT if secondary["method_version"] == SHARED_WALL_ONLY
                           else METHOD_VERSION), "candidate_count": len(ids),
        "components": [{"method_version": report["method_version"], "variant": report["variant"],
                        "status": report["status"]} for report in (primary, secondary)],
        "status": primary["status"], "ranking": [],
    }
    if not first:
        return result
    groups = defaultdict(list)
    for candidate in ids:
        groups[first[candidate], second.get(candidate)].append(candidate)
    for (a, b), members in sorted(groups.items()):
        start = len(result["ranking"]) + 1
        for rank, candidate in enumerate(sorted(members), start):
            result["ranking"].append({
                "room_id": candidate, "rank": rank, "component_best_ranks": [a, b],
                "best_tie_rank": start, "worst_tie_rank": start + len(members) - 1,
                "tie_size": len(members),
            })
    return result


class OpeningTieReference:
    """Preload a single reference pool for exact-score and opening-pattern ranking."""

    def __init__(self, candidates, opening_config, *, core_rank=rank_rooms, gate_policy=ORIGINAL_GATE):
        self.candidates = list(candidates)
        self.ids = tuple(room["room_id"] for room in self.candidates)
        self.exact = ManuscriptReference(self.candidates)
        self.patterns = prepare_opening_patterns(self.candidates)
        self.config = opening_config
        self.core_rank = core_rank
        self.gate_policy = gate_policy

    def rank(self, raw_observation):
        """Score fresh normalized observations under each method's own anchor policy."""
        exact = self.exact.rank(normalize_observation(raw_observation), variant="exact")
        anchors = select_anchors(normalize_observation(raw_observation, self.config),
                                 self.config["anchor_threshold"])
        opening = rank_opening_evidence(
            anchors, self.candidates, config=self.config, variant="full",
            reference_patterns=self.patterns, core_rank=self.core_rank, gate_policy=self.gate_policy,
        )
        return refine_ties(exact, opening, self.ids)
