"""Rank a cohort with the five settings used in the final manuscript."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from citygml_sg.ovg.validation.oracle_observation import normalize_observation
from citygml_sg.retrieval.graph_matching.opening_context_certificate import (
    VERSION as OPENING_BACKEND, rank_opening_context,
)
from citygml_sg.retrieval.manuscript_scores import METHOD_VERSION, VARIANTS
from citygml_sg.retrieval.opening_pattern_ranker import ABSTENT, METHOD_VERSION as OPENING_GATE
from citygml_sg.retrieval.oracle_runner import git_provenance, load_run_config
from citygml_sg.retrieval.reference_graph import build_room_candidates
from citygml_sg.retrieval.tie_refinement import OpeningTieReference

CONFIG = ROOT / "configs/paper_table8_opening.yaml"


def read_json(path):
    data = path.read_bytes()
    return json.loads(data.decode("utf-8-sig")), sha256(data).hexdigest()


def index_rows(rows, fields):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty JSON list")
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"query_id", *fields}:
            raise ValueError(f"Expected query_id and {', '.join(sorted(fields))} in each row")
        query_id = row["query_id"]
        if not isinstance(query_id, str) or not query_id or query_id.strip() != query_id or query_id in by_id:
            raise ValueError(f"Missing or duplicate query ID: {query_id!r}")
        by_id[query_id] = row
    return by_id


def target_interval(report, target):
    if report["status"] in ABSTENT:
        return None, None
    row = next(row for row in report["ranking"] if row["room_id"] == target)
    return row["best_tie_rank"], row["worst_tie_rank"]


def score_cohort(reference, queries, manifest_dir, output):
    identities = []
    with output.open("x", encoding="utf-8") as rankings:
        for query_id, query in queries.items():
            observation_path = query["observation"]
            if not isinstance(observation_path, str) or not observation_path.strip():
                raise ValueError(f"{query_id}: missing observation path")
            observation, digest = read_json(manifest_dir / observation_path)
            identities.append({"query_id": query_id, "observation_sha256": digest})
            try:
                normalized = normalize_observation(observation)
                for method in ("full", *VARIANTS):
                    report = (reference.rank(observation) if method == "full" else
                              reference.exact.rank(normalized, variant=method))
                    if report["status"] != "completed" and report["status"] not in ABSTENT:
                        raise ValueError(f"{method}: incomplete ranking ({report['status']})")
                    item = {"query_id": query_id, "method": method, "report": report}
                    rankings.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n")
            except ValueError as exc:
                raise ValueError(f"{query_id}: {exc}") from exc
    return identities


def join_targets(target_path, queries, candidates, directory):
    raw_targets, digest = read_json(target_path)
    targets = index_rows(raw_targets, {"target_room_id", "in_table8"})
    if targets.keys() != queries.keys():
        raise ValueError("Target and observation query IDs must match exactly")
    for query_id, target in targets.items():
        if not isinstance(target["target_room_id"], str) or target["target_room_id"] not in candidates:
            raise ValueError(f"{query_id}: target_room_id is outside the candidate pool")
        if type(target["in_table8"]) is not bool:
            raise ValueError(f"{query_id}: in_table8 must be a boolean")
    with (directory / "rankings.jsonl").open(encoding="utf-8") as rankings, (
            directory / "target_intervals.jsonl").open("x", encoding="utf-8") as ledger:
        for line in rankings:
            item = json.loads(line)
            target = targets[item["query_id"]]
            low, high = target_interval(item["report"], target["target_room_id"])
            row = {
                "query_id": item["query_id"], "method": item["method"],
                "in_table8": target["in_table8"], "candidate_count": len(candidates),
                "abstained": low is None, "target_rank_low": low, "target_rank_high": high,
            }
            ledger.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    return digest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--reference-bundle", type=Path, help="JSON holding prepared reference_candidates, one graph per final candidate space")
    group.add_argument("--graph-json", type=Path, help="Semantic snapshot; score each extracted Room as one candidate (synthetic demo)")
    parser.add_argument("--manifest", required=True, type=Path, help="JSON list of query_id and observation path relative to this file")
    parser.add_argument("--targets", type=Path, help="Optional separate JSON list: query_id, target_room_id, boolean in_table8")
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for rankings, provenance and optional target intervals")
    args = parser.parse_args(argv)

    if args.output_dir.exists():
        parser.error("--output-dir must be a new directory")
    reference_data, reference_digest = read_json(args.reference_bundle or args.graph_json)
    candidates = (reference_data["reference_candidates"] if args.reference_bundle else
                  build_room_candidates(reference_data))
    reference = OpeningTieReference(candidates, load_run_config(CONFIG)["method"],
                                    core_rank=rank_opening_context, gate_policy=OPENING_GATE)
    raw_queries, query_digest = read_json(args.manifest)
    queries = index_rows(raw_queries, {"observation"})
    args.output_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output_dir.parent) as temporary:
        staging = Path(temporary) / "run"
        staging.mkdir()
        identities = score_cohort(reference, queries, args.manifest.parent, staging / "rankings.jsonl")
        manifest = {
            "source": git_provenance(ROOT), "methods": ["full", *VARIANTS],
            "manuscript_method": METHOD_VERSION,
            "full_opening_gate": OPENING_GATE, "full_opening_backend": OPENING_BACKEND,
            "full_config_sha256": sha256(CONFIG.read_bytes()).hexdigest(),
            "candidate_ids": sorted(reference.ids), "reference_file_sha256": reference_digest,
            "reference_input": "reference_bundle" if args.reference_bundle else "graph_json",
            "observation_manifest_sha256": query_digest, "queries": identities,
        }
        if args.targets:
            manifest["targets_sha256"] = join_targets(args.targets, queries, set(reference.ids), staging)
        (staging / "run_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        staging.rename(args.output_dir)
    print(f"Saved five rankings for each of {len(queries)} queries to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
