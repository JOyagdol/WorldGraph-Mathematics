"""Scores in manuscript Eqs. (19)–(25) for prepared, directed room graphs.

The reference is shared across query calls. No query result or ground truth is
cached. All non-room anchor nodes, including surfaces, receive the Eq. (20) IDF.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import groupby
from math import fsum, log1p

from citygml_sg.retrieval.graph_matching.joint_matcher import _validate_graph
from citygml_sg.retrieval.scoring.joint_score import finite_number


METHOD_VERSION = "manuscript_key_correspondence_v1"
VARIANTS = ("exact", "category_first", "objects_only", "relations_only")
TIE_DECIMALS = 12
RELATIONS = {
    "HOSTED_BY", "ADJACENT_SURFACE", "ATTACHED_TO", "ABOVE", "BELOW",
    "ADJACENT_TO", "TOUCHES", "INTERSECTS", "CONNECTS", "INSIDE",
}
STORED_TYPES = {relation: (relation,) for relation in RELATIONS}
STORED_TYPES.update(ADJACENT_TO=("ADJACENT_TO", "TOUCHES", "INTERSECTS"),
                    TOUCHES=("TOUCHES", "INTERSECTS"))
ROOM_KEY = ("Room", None, "room")


def _key(node):
    if node["label"] == "Room":
        return ROOM_KEY
    return node["label"], node.get("subtype") or None, node["category"]


class _Room:
    def __init__(self, candidate):
        graph = _validate_graph(candidate, observed=False)
        self.id = graph["room_id"]
        self.name = graph.get("room_name", self.id)
        self.groups = defaultdict(list)
        keys = {}
        for node in graph["nodes"]:
            keys[node["id"]] = _key(node)
            self.groups[_key(node)].append(node["id"])
        if self.groups[ROOM_KEY] != [self.id]:
            raise ValueError("A candidate must contain its unique Room node")

        # For each permitted observed type, index (21) by directed endpoint keys
        # and IDs. Parallel stored edges supply the maximum, never a sum.
        self.edges = defaultdict(dict)
        for edge in graph["edges"]:
            for observed_type, compatible in STORED_TYPES.items():
                if edge["type"] not in compatible:
                    continue
                gamma = finite_number(edge.get("gamma"), field="stored gamma", unit_interval=True)
                epsilon = finite_number(edge.get("epsilon"), field="stored epsilon", unit_interval=True)
                quality = gamma * epsilon
                if quality == 0:
                    continue
                source, target = edge["source"], edge["target"]
                options = self.edges[observed_type, keys[source], keys[target]]
                old = options.get((source, target))
                if old is None or quality > old[0]:
                    # _validate_graph orders edges by identifier for strength ties.
                    options[source, target] = (quality, edge["id"])


class ManuscriptReference:
    """Prepare the same fixed room pool for all methods and queries.

    Pass normalized candidates from build_room_candidates or the published
    protocol's prepared candidate bundle. rank() accepts normalize_observation
    output *before* anchor filtering. Each call executes one requested method.
    """
    def __init__(self, candidates):
        self.rooms = [_Room(c) for c in candidates]
        if not self.rooms or len({room.id for room in self.rooms}) != len(self.rooms):
            raise ValueError("Expected a nonempty pool with distinct room IDs")
        self.room_counts = Counter(key for room in self.rooms for key in room.groups if key != ROOM_KEY)
        self.categories = {key[2] for key in self.room_counts}

    def rank(self, normalized_observation, *, variant, alpha=1.0, beta=1.0, anchor_threshold=0.0):
        if variant not in VARIANTS:
            raise ValueError(f"Unknown manuscript variant: {variant}")
        alpha = finite_number(alpha, field="alpha")
        beta = finite_number(beta, field="beta")
        if variant == "relations_only":
            alpha = 0.0
        if (variant != "relations_only" and alpha <= 0) or (variant != "objects_only" and beta <= 0):
            raise ValueError("The active objective weights must be positive")
        threshold = finite_number(anchor_threshold, field="anchor_threshold", unit_interval=True)
        query = _validate_graph(normalized_observation, observed=True)
        groups = defaultdict(list)
        keys = {}
        weights = {}
        root_alias = next((n["id"] for n in query["nodes"] if n["label"] == "Room"), "__context__Room")
        if any(n["id"] == root_alias and n["label"] != "Room" for n in query["nodes"]):
            raise ValueError("Reserved Room placeholder conflicts with an observation node")
        keys[root_alias] = ROOM_KEY
        for node in query["nodes"]:
            if (node["label"] == "Room" or node["category"] not in self.categories
                    or node["weight"] <= 0 or node["weight"] < threshold):
                continue
            alias, key = node["id"], _key(node)
            keys[alias] = key
            rho = log1p(len(self.rooms) / (1 + self.room_counts[key]))
            weights[alias] = alpha * node["weight"] * rho
            groups[key].append(alias)
        for aliases in groups.values():
            aliases.sort(key=lambda alias: (-weights[alias], alias))
        edges = []
        for edge in query["edges"]:
            if edge["type"] not in RELATIONS:
                raise ValueError(f"Outside manuscript observation vocabulary: {edge['type']}")
            if (variant != "objects_only" and edge["source"] in keys and edge["target"] in keys
                    and edge["weight"] > 0 and edge["weight"] >= threshold):
                edges.append({**edge, "mass": beta * edge["weight"]})
        denominator = fsum([*weights.values(), *(e["mass"] for e in edges)])
        result = {"method_version": METHOD_VERSION, "variant": variant, "denominator": denominator,
                  "candidate_count": len(self.rooms), "ranking": [], "status": "abstained_no_evidence"}
        if not denominator:
            return result

        rows = []
        for room in self.rooms:
            mapping = {root_alias: room.id}
            options = [room.edges.get((e["type"], keys[e["source"]], keys[e["target"]]), {}) for e in edges]
            initial = _complete(mapping, groups, room)
            if variant in {"exact", "relations_only"}:
                initial = _optimal(initial, mapping, groups, weights, edges, room, options)
            obj, rel, matched_edges = _evidence(initial, weights, edges, options)
            ambiguous = {alias for key, aliases in groups.items()
                         if len(aliases) > 1 or len(room.groups.get(key, ())) > 1 for alias in aliases}
            ambiguous_edges = [e for e in edges if e["source"] in ambiguous or e["target"] in ambiguous]
            rows.append({"room_id": room.id, "room_name": room.name, "score": fsum((obj, rel)) / denominator,
                         "object_numerator": obj, "relation_numerator": rel,
                         "gap_bound": fsum(e["mass"] for e in ambiguous_edges) / denominator,
                         "ambiguous_edge_count": len(ambiguous_edges),
                         "node_matches": [{"observation_id": a, "candidate_id": b} for a, b in sorted(initial.items())],
                         "edge_matches": matched_edges})
        rows.sort(key=lambda row: (-round(row["score"], TIE_DECIMALS), -row["relation_numerator"], row["room_id"]))
        for rank, row in enumerate(rows, 1):
            row["rank"] = rank
        for _, tied in groupby(rows, key=lambda row: round(row["score"], TIE_DECIMALS)):
            group = list(tied)
            for row in group:
                row.update(score_tie_size=len(group), best_tie_rank=group[0]["rank"], worst_tie_rank=group[-1]["rank"])
        return {**result, "ranking": rows, "status": "completed"}


def _complete(fixed, groups, room):
    """Maximize object evidence subject to fixed pairs, using Definition 8."""
    mapping = dict(fixed)
    used = set(mapping.values())
    for key, aliases in groups.items():
        available = (v for v in room.groups.get(key, ()) if v not in used)
        free = (a for a in aliases if a not in fixed)
        mapping.update(zip(free, available))
    return mapping


def _evidence(mapping, weights, edges, options):
    obj = fsum(weights.get(a, 0) for a in mapping)
    matched = []
    for edge, witnesses in zip(edges, options, strict=True):
        source, target = mapping.get(edge["source"]), mapping.get(edge["target"])
        witness = witnesses.get((source, target))
        if witness is not None:
            quality, stored_id = witness
            matched.append({"observation_id": edge["id"], "stored_edge_id": stored_id,
                            "mapped_source": source, "mapped_target": target,
                            "quality": quality, "contribution": edge["mass"] * quality})
    return obj, fsum(m["contribution"] for m in matched), matched


def _optimal(initial, root, groups, weights, edges, room, options):
    """Exact by enumerating mutually consistent positive edge witnesses.

    For an optimum, fix the endpoint pairs of one best witness per satisfied
    edge. Completing the other pairs by maximum node weight preserves all its
    relation contributions and cannot decrease its object evidence. The search
    includes this choice, including the case of no positive witness.
    """
    obj, rel, _ = _evidence(initial, weights, edges, options)
    best = initial
    optimum = fsum((obj, rel))
    attainable_rel = fsum(e["mass"] * max((v[0] for v in w.values()), default=0)
                          for e, w in zip(edges, options, strict=True))
    upper = fsum((obj, attainable_rel))
    active = [(e, w) for e, w in zip(edges, options, strict=True) if w]
    active.sort(key=lambda item: len(item[1]))

    def visit(index, fixed):
        nonlocal best, optimum
        if optimum >= upper:
            return
        if index == len(active):
            complete = _complete(fixed, groups, room)
            node_value, relation_value, _ = _evidence(complete, weights, edges, options)
            score = fsum((node_value, relation_value))
            if score > optimum:
                optimum, best = score, complete
            return
        edge, witnesses = active[index]
        for source, target in witnesses:
            new = dict(fixed)
            for alias, candidate in ((edge["source"], source), (edge["target"], target)):
                if alias in new:
                    if new[alias] != candidate:
                        break
                elif candidate in new.values():
                    break
                else:
                    new[alias] = candidate
            else:
                visit(index + 1, new)
                if optimum >= upper:
                    return
        visit(index + 1, fixed)

    visit(0, root)
    return best
