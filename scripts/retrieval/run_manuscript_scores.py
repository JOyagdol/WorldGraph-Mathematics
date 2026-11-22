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
from citygml_sg.retrieval.oracle_runner import load_run_config
from citygml_sg.retrieval.opening_pattern_ranker import GATE_POLICIES, METHOD_VERSION as ORIGINAL_GATE
from citygml_sg.retrieval.reference_graph import build_room_candidates
from citygml_sg.retrieval.tie_refinement import OpeningTieReference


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
    parser.add_argument("--opening-tie-config", type=Path,
                        help="Refine ties of the default exact score with an opening-pattern configuration")
    parser.add_argument("--opening-backend", choices=("native", "context-certificate"),
                        default="native", help="Opening component solver (only with --opening-tie-config)")
    parser.add_argument("--opening-gate", choices=GATE_POLICIES, default=ORIGINAL_GATE,
                        help="Observed wall/opening evidence required for structural tie resolution")
    args = parser.parse_args(argv)
    if args.opening_tie_config and (args.variant != "exact" or
                                    (args.alpha, args.beta, args.anchor_threshold) != (1, 1, 0)):
        parser.error("Opening tie refinement requires the default exact score and weights")
    if not args.opening_tie_config and args.opening_backend != "native":
        parser.error("--opening-backend requires --opening-tie-config")
    if not args.opening_tie_config and args.opening_gate != ORIGINAL_GATE:
        parser.error("--opening-gate requires --opening-tie-config")
    path = args.reference_bundle or args.graph_json
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    candidates = data["reference_candidates"] if args.reference_bundle else build_room_candidates(data)
    observation = json.loads(args.observation.read_text(encoding="utf-8-sig"))
    if args.opening_tie_config:
        opening_config = load_run_config(args.opening_tie_config)["method"]
        if args.opening_backend == "context-certificate":
            from citygml_sg.retrieval.graph_matching.opening_context_certificate import rank_opening_context
            reference = OpeningTieReference(candidates, opening_config, core_rank=rank_opening_context,
                                            gate_policy=args.opening_gate)
        else:
            reference = OpeningTieReference(candidates, opening_config, gate_policy=args.opening_gate)
        score = reference.rank(observation)
    else:
        score = ManuscriptReference(candidates).rank(
            normalize_observation(observation), variant=args.variant,
            alpha=args.alpha, beta=args.beta, anchor_threshold=args.anchor_threshold,
        )
    print(json.dumps(score, ensure_ascii=True, allow_nan=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
