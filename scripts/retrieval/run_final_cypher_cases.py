"""Measure the Table 6 Cypher scenarios on a supplied Neo4j room inventory."""
import argparse
import hashlib
import json
import logging
from math import isfinite
from pathlib import Path
import re
from statistics import mean, stdev
import sys
from time import perf_counter_ns

from neo4j import GraphDatabase, READ_ACCESS

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from citygml_sg.config.settings import load_project_config
from citygml_sg.retrieval.query_generator import SCENARIOS

TEMPLATES = {
    "kitchen": "combined_room_score",
    "living": "combined_room_score",
    "sparse": "opening_boundary_room_score",
}
ROUNDS = [
    ("kitchen", "living", "sparse"),   # Warm-up
    ("kitchen", "living", "sparse"),
    ("living", "sparse", "kitchen"),
    ("sparse", "kitchen", "living"),
]


def rank_spaces(rows, room_to_space):
    """Take the best physical-room score per space, preserving Cypher display order."""
    ids = [row["room_id"] for row in rows]
    if len(ids) != len(room_to_space) or set(ids) != set(room_to_space):
        raise ValueError("Expected one result for every physical room in the map")
    scores = [row["total_score"] for row in rows]
    if not all(isinstance(s, (int, float)) and not isinstance(s, bool) and isfinite(s) for s in scores):
        raise ValueError("Room scores must be finite numbers")
    if scores != sorted(scores, reverse=True):
        raise ValueError("Expected the registered query's descending score order")
    winners = {}
    for row in rows:
        winners.setdefault(room_to_space[row["room_id"]], row)
    result = []
    intervals = {}
    for rank, (space, row) in enumerate(winners.items(), 1):
        score = row["total_score"]
        interval = intervals.setdefault(score, [rank, rank])
        interval[1] = rank
        result.append({"space": space, "winning_room_id": row["room_id"], "score": score,
                       "rank": rank, "rank_interval": interval})
    return result


def prepare_cases(spec):
    rooms = spec["room_to_space"]
    if not isinstance(rooms, dict) or not rooms or not all(
        isinstance(s, str) and s.strip() for pair in rooms.items() for s in pair
    ):
        raise ValueError("room_to_space must map physical room IDs to named spaces")
    if set(spec["cases"]) != set(TEMPLATES):
        raise ValueError("Supply the kitchen, living and sparse case parameters")
    cases = {}
    for case, template in TEMPLATES.items():
        text = SCENARIOS[template]["query"].strip()
        prefix = "MATCH (r:Room)\n"
        if not text.startswith(prefix) or not text.endswith("LIMIT $limit"):
            raise ValueError(f"Unexpected room scope in template {template}")
        query = text.replace(prefix, "MATCH (r:Room) WHERE r.id IN $v16_physical_room_ids\n", 1)
        params = dict(spec["cases"][case])
        params.update(limit=len(rooms), v16_physical_room_ids=sorted(rooms))
        missing = set(re.findall(r"\$(\w+)", query)) - params.keys()
        if missing:
            raise ValueError(f"{case} is missing query parameters: {sorted(missing)}")
        cases[case] = (query, params)
    return cases


def measure(session, spec):
    cases = prepare_cases(spec)
    start = perf_counter_ns()
    if session.run("RETURN 1 AS ok").single()["ok"] != 1:
        raise RuntimeError("Neo4j preflight failed")
    preflight_ms = (perf_counter_ns() - start) / 1e6
    calls = []
    rankings = {}
    for round_id, order in enumerate(ROUNDS):
        for case in order:
            query, params = cases[case]
            start = perf_counter_ns()
            rows = session.run(query, params).data()
            received = perf_counter_ns()
            ranked = rank_spaces(rows, spec["room_to_space"])
            stop = perf_counter_ns()
            if ranked != rankings.setdefault(case, ranked):
                raise ValueError(f"Ranking changed between calls for {case}")
            calls.append({"case": case, "round": round_id, "warmup": round_id == 0,
                          "query_and_fetch_ms": (received - start) / 1e6,
                          "including_space_ranking_ms": (stop - start) / 1e6})
    summaries = {}
    for case in cases:
        times = [c["including_space_ranking_ms"] for c in calls if c["case"] == case and not c["warmup"]]
        summaries[case] = {"mean_ms": mean(times), "sample_sd_ms": stdev(times),
                           "query_sha256": hashlib.sha256(cases[case][0].encode()).hexdigest(),
                           "ranking": rankings[case]}
    return {"physical_rooms": len(spec["room_to_space"]), "spaces": len(set(spec["room_to_space"].values())),
            "preflight_ms": preflight_ms, "cases": summaries, "calls": calls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Private local YAML with Neo4j settings")
    parser.add_argument("--cases", type=Path, required=True, help="JSON with room_to_space and cases")
    args = parser.parse_args()
    conf = load_project_config(args.config).neo4j
    spec = json.loads(args.cases.read_text(encoding="utf-8-sig"))
    logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)
    with GraphDatabase.driver(conf.uri, auth=(conf.username, conf.password), max_transaction_retry_time=0) as driver:
        with driver.session(database=conf.database, default_access_mode=READ_ACCESS) as session:
            print(json.dumps(measure(session, spec), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
