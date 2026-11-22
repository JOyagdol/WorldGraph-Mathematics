"""Build room-scoped opening candidates from a map snapshot and host-support ledger."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from citygml_sg.retrieval.hosted_reference import scope_hosted_by, scope_opening_nodes
from citygml_sg.retrieval.reference_graph import build_room_candidates
from citygml_sg.retrieval.space_groups import group_room_candidates


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph-json", type=Path, required=True, help="Frozen semantic map snapshot")
    parser.add_argument("--hosted-support-ledger", type=Path, required=True, help="Source-only opening host evidence")
    parser.add_argument("--space-groups", type=Path, help="Optional explicit space unions")
    parser.add_argument("--output", type=Path, required=True, help="New reference bundle JSON")
    args = parser.parse_args(argv)
    snapshot = json.loads(args.graph_json.read_bytes())
    ledger = json.loads(args.hosted_support_ledger.read_bytes())
    groups = json.loads(args.space_groups.read_bytes()) if args.space_groups else []
    if isinstance(groups, dict):
        groups = groups["groups"]
    hosted = scope_hosted_by(build_room_candidates(snapshot), ledger, snapshot)
    rooms = scope_opening_nodes(hosted, ledger, snapshot)
    bundle = {"source_room_candidates": rooms, "reference_candidates": group_room_candidates(rooms, groups)}
    encoded = json.dumps(bundle, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
