"""Rank a single observed view graph under manuscript Eqs. (19)–(25)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from citygml_sg.ovg.validation.oracle_observation import normalize_observation
from citygml_sg.retrieval.manuscript_scores import ManuscriptReference, VARIANTS
from citygml_sg.retrieval.reference_graph import build_room_candidates


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    reference = parser.add_mutually_exclusive_group(required=True)
    reference.add_argument("--graph-json", type=Path, help="Semantic graph snapshot")
    reference.add_argument("--reference-bundle", type=Path, help="JSON containing reference_candidates")
    parser.add_argument("--observation", required=True, type=Path, help="Raw Observed View Graph JSON")
    parser.add_argument("--variant", choices=VARIANTS, default="exact")
    parser.add_argument("--alpha", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=1.0)
    parser.add_argument("--anchor-threshold", type=float, default=0.0)
    args = parser.parse_args(argv)
    path = args.reference_bundle or args.graph_json
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    candidates = data["reference_candidates"] if args.reference_bundle else build_room_candidates(data)
    observation = json.loads(args.observation.read_text(encoding="utf-8-sig"))
    score = ManuscriptReference(candidates).rank(
        normalize_observation(observation), variant=args.variant,
        alpha=args.alpha, beta=args.beta, anchor_threshold=args.anchor_threshold,
    )
    print(json.dumps(score, ensure_ascii=True, allow_nan=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
