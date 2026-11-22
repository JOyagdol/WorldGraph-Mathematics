"""Exact opening-benchmark evaluator for bipartite object–context evidence.

Enumerate zero-object-weight context assignments, then solve the remaining
additive injective object assignment by a subset dynamic program. The caller
supplies a normalized observation and the preprocessed candidate graphs.
"""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
import math


VERSION = "offline_context_assignment_certificate_v1"
SCORING = {"Furniture", "Installation", "Opening"}


def compatible(observed, stored, room_id):
    if observed["label"] != stored["label"]:
        return False
    if observed["label"] == "Room":
        return stored["id"] == room_id
    a, b = observed["category"].casefold(), stored["category"].casefold()
    sa, sb = str(observed.get("subtype") or "").casefold(), str(stored.get("subtype") or "").casefold()
    if observed["label"] == "Opening":
        sa = sa or (a if a in {"door", "window"} else "")
        sb = sb or (b if b in {"door", "window"} else "")
        return (not sa or sa == sb) and (a == "opening" or a == b or a == sb)
    if sa and sa != sb:
        return False
    return (observed["label"] == "BoundarySurface" and a in {"", "boundary", "boundarysurface", "boundary_surface"}) or a == b


def make_options(observed_edges, stored_edges, domains, method):
    result = {}
    symmetric = set(method["symmetric_relations"])
    for edge in observed_edges:
        choices = {}
        accepted = {edge["type"], *method["relation_compatibility"].get(edge["type"], [])}
        for stored in sorted(stored_edges, key=lambda e: e["id"]):
            gamma, epsilon = stored.get("gamma"), stored.get("epsilon")
            if gamma is None or epsilon is None or not (0 <= gamma <= 1 and 0 <= epsilon <= 1):
                raise ValueError("Offline proof requires explicit unit-interval metadata")
            quality = gamma * epsilon
            orientations = []
            if stored["type"] in accepted:
                orientations.append((stored["source"], stored["target"], "forward"))
                if edge["type"] in symmetric and stored["type"] in symmetric:
                    orientations.append((stored["target"], stored["source"], "symmetric_reverse"))
            if method["inverse_relations"].get(edge["type"]) == stored["type"]:
                orientations.append((stored["target"], stored["source"], "inverse_reverse"))
            for source, target, direction in orientations:
                if source not in domains[edge["source"]] or target not in domains[edge["target"]]:
                    continue
                if (edge["source"] == edge["target"]) != (source == target):
                    continue
                previous = choices.get((source, target))
                if previous is None or quality > previous["quality"]:
                    choices[(source, target)] = {"quality": quality, "edge": stored, "orientation": direction}
        result[edge["id"]] = choices
    return result


def _assignment_dp(aliases, domains, weights):
    """Independent exact lexicographic weighted matching, including unmatched."""
    targets = sorted(set().union(*(set(domains[a]) for a in aliases))) if aliases else []
    bit = {v: 1 << i for i, v in enumerate(targets)}
    # State values use exact rationals of the already computed binary64 atoms.
    states = {0: ((Fraction(0), Fraction(0)), ())}
    visited = 1
    for alias in aliases:
        following = {}
        for mask, (objective, mapping) in states.items():
            for target in [None, *domains[alias]]:
                if target is not None and mask & bit[target]:
                    continue
                next_mask = mask | (bit[target] if target is not None else 0)
                add = weights[(alias, target)] if target is not None else (Fraction(0), Fraction(0))
                value = (objective[0] + add[0], objective[1] + add[1])
                incumbent = following.get(next_mask)
                if incumbent is None or value > incumbent[0]:
                    following[next_mask] = (value, (*mapping, target))
        states = following
        visited += len(states)
    value, mapping = max(states.values(), key=lambda item: item[0])
    return value, dict(zip(aliases, mapping)), visited


def certify_candidate(observation, candidate, method, object_weights, relation_weights, denominator):
    nodes = sorted(observation["nodes"], key=lambda n: n["id"])
    edges = sorted(observation["edges"], key=lambda e: e["id"])
    lookup = {n["id"]: n for n in nodes}
    domains = {n["id"]: sorted(s["id"] for s in candidate["nodes"] if compatible(n, s, candidate["room_id"])) for n in nodes}
    scored = {n["id"] for n in nodes if n["scoring"] and n["label"] in SCORING}
    contexts = set(lookup) - scored
    options = make_options(edges, candidate["edges"], domains, method) if any(relation_weights.values()) else {e["id"]: {} for e in edges}
    active = []
    supports = defaultdict(set)
    for edge in edges:
        positive = {pair: item for pair, item in options[edge["id"]].items() if item["quality"] > 0}
        if relation_weights[edge["id"]] == 0 or not positive:
            continue
        if (edge["source"] in scored) == (edge["target"] in scored):
            raise ValueError("Unsupported active relation: exact certificate requires one scored and one context endpoint")
        active.append(edge)
        context_alias = edge["source"] if edge["source"] in contexts else edge["target"]
        pos = 0 if edge["source"] == context_alias else 1
        supports[context_alias].update(pair[pos] for pair in positive)
    # Context labels and scored labels are disjoint in this model. Reject any
    # overlap that would invalidate independent context/object injectivity.
    if {lookup[a]["label"] for a in contexts} & {lookup[a]["label"] for a in scored}:
        raise ValueError("Context/object label overlap needs a more general certificate")
    active_contexts = sorted(supports)
    context_domains = [[candidate["room_id"]] if lookup[a]["label"] == "Room" else [None, *sorted(supports[a])] for a in active_contexts]
    by_label = defaultdict(list)
    for alias in sorted(scored):
        by_label[lookup[alias]["label"]].append(alias)
    best, best_mapping = None, None
    context_states, dp_states = 0, 0
    cache = {}
    for assignment in product(*context_domains):
        real = [a for a in assignment if a is not None]
        if len(real) != len(set(real)):
            continue
        context_states += 1
        mapping = {n["id"]: candidate["room_id"] if n["label"] == "Room" else None for n in nodes}
        mapping.update(dict(zip(active_contexts, assignment)))
        weights = {}
        for alias in sorted(scored):
            for target in domains[alias]:
                relation_atoms = []
                for edge in active:
                    if alias not in (edge["source"], edge["target"]):
                        continue
                    source = target if edge["source"] == alias else mapping[edge["source"]]
                    destination = target if edge["target"] == alias else mapping[edge["target"]]
                    option = options[edge["id"]].get((source, destination))
                    relation_atoms.append(relation_weights[edge["id"]] * option["quality"] if option else 0.0)
                relation = sum(map(Fraction.from_float, relation_atoms), Fraction(0))
                weights[(alias, target)] = (Fraction.from_float(object_weights[alias]) + relation, relation)
        objective = (Fraction(0), Fraction(0))
        for label, aliases in sorted(by_label.items()):
            signature = tuple((a, target, weights[(a, target)]) for a in aliases for target in domains[a])
            if signature not in cache:
                cache[signature] = _assignment_dp(aliases, domains, weights)
            value, partial, visits = cache[signature]
            dp_states += visits
            mapping.update(partial)
            objective = (objective[0] + value[0], objective[1] + value[1])
        if best is None or objective > best:
            best, best_mapping = objective, mapping
    assert best_mapping is not None
    node_matches, unmatched_nodes, edge_matches, unmatched_edges = [], [], [], []
    for node in nodes:
        target = best_mapping[node["id"]]
        if target is None:
            unmatched_nodes.append({"observation_id": node["id"], "reason": "not_mapped"})
        else:
            node_matches.append({"observation_id": node["id"], "candidate_id": target,
                                 "category": node["category"], "scoring": node["scoring"],
                                 "contribution": object_weights[node["id"]]})
    for edge in edges:
        option = options[edge["id"]].get((best_mapping[edge["source"]], best_mapping[edge["target"]]))
        if relation_weights[edge["id"]] == 0 or option is None:
            unmatched_edges.append({"observation_id": edge["id"], "reason": "inactive_or_unmatched"})
        else:
            stored = option["edge"]
            edge_matches.append({"observation_id": edge["id"], "stored_edge_id": stored["id"],
                                 "observed_type": edge["type"], "stored_type": stored["type"],
                                 "mapped_source": best_mapping[edge["source"]], "mapped_target": best_mapping[edge["target"]],
                                 "orientation": option["orientation"], "gamma": stored["gamma"], "epsilon": stored["epsilon"],
                                 "contribution": relation_weights[edge["id"]] * option["quality"]})
    objects = math.fsum(n["contribution"] for n in node_matches)
    relations = math.fsum(e["contribution"] for e in edge_matches)
    numerator = math.fsum((objects, relations))
    return {"room_id": candidate["room_id"], "room_name": candidate.get("room_name", candidate["room_id"]),
            "object_numerator": objects, "relation_numerator": relations, "numerator": numerator,
            "denominator": denominator, "score": numerator / denominator if denominator else 0.0,
            "node_matches": node_matches, "unmatched_nodes": unmatched_nodes,
            "edge_matches": edge_matches, "unmatched_edges": unmatched_edges,
            "solver": {"algorithm": VERSION, "optimality_proven": True,
                       "termination_reason": "exhaustive_context_and_exact_assignment_DP",
                       "context_assignments_enumerated": context_states,
                       "assignment_dp_states_including_cached": dp_states,
                       "distinct_assignment_matrices": len(cache),
                       "exact_binary64_atom_objective": [str(best[0]), str(best[1])]}}


def rank_opening_context(observation, candidates, *, config, variant):
    """Evaluate a historical opening-ranker component with its benchmark solver.

    Each active matching relation must connect a scored object to a context
    node. The reference graphs carry explicit edge metadata. Exactness assumes
    the original scoring labels and room-IDF policy of the opening objective.
    """
    method = config
    if variant not in {"full", "objects_only"}:
        raise ValueError("The opening benchmark supports full and objects_only")
    if set(method["node_scoring_labels"]) != SCORING or method["category_weight"] != "room_idf":
        raise ValueError("The opening benchmark requires its original scoring labels and room IDF")
    ids = sorted(candidate["room_id"] for candidate in candidates)
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Expected a nonempty pool of distinct candidate rooms")
    alpha, beta = method["alpha"], 0.0 if variant == "objects_only" else method["beta"]
    df = defaultdict(int)
    for candidate in candidates:
        for category in {n["category"].casefold() for n in candidate["nodes"] if n["label"] in SCORING}:
            df[category] += 1
    rho = {n["category"].casefold(): math.log1p(len(candidates) / (1 + df[n["category"].casefold()]))
           for n in observation["nodes"] if n["scoring"]}
    object_weights = {n["id"]: alpha * n["weight"] * rho[n["category"].casefold()]
                      if n["scoring"] and n["label"] in SCORING else 0.0 for n in observation["nodes"]}
    relation_weights = {e["id"]: beta * e["weight"] for e in observation["edges"]}
    denominator = math.fsum((math.fsum(object_weights.values()), math.fsum(relation_weights.values())))
    rows = [certify_candidate(observation, candidate, method, object_weights, relation_weights, denominator)
            for candidate in candidates]
    decimals = method["score_tie_decimals"]
    rows.sort(key=lambda r: (-round(r["score"], decimals), -round(r["relation_numerator"], decimals), r["room_id"]))
    groups = defaultdict(list)
    for index, row in enumerate(rows, 1):
        groups[(round(row["score"], decimals), round(row["relation_numerator"], decimals))].append(index)
    for index, row in enumerate(rows, 1):
        tied = groups[(round(row["score"], decimals), round(row["relation_numerator"], decimals))]
        row.update(rank=index, best_tie_rank=tied[0], worst_tie_rank=tied[-1], tie_size=len(tied))
    status = "abstained_no_anchor" if not denominator else "abstained_no_evidence" if not any(r["numerator"] for r in rows) else "completed"
    return {"status": status, "certification_stage": "offline_objective_certificate_only",
            "operational_execution_status": "not_claimed_by_this_report", "ranking": rows, "full_ranking": True,
            "candidate_ids": ids, "candidate_count": len(ids),
            "candidate_ids_hash": sha256(json.dumps(ids, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest(),
            "variant": variant, "method_version": method["version"], "denominator": denominator,
            "category_weights": rho, "score_tie_decimals": decimals,
            "top_score_tie": len(rows)>1 and round(rows[0]["score"],decimals)==round(rows[1]["score"],decimals),
            "offline_solver_version": VERSION}
