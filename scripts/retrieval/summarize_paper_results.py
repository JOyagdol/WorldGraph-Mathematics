"""Aggregate inclusive target rank intervals using the paper's uniform tie policy.

Read a JSON Lines interval ledger containing one row for each query and method.
Optional timing rows contain measured cohort means, one per method and warm pass.
"""
import argparse
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
import json
from math import isfinite
from pathlib import Path
from statistics import mean, stdev


METHODS = ("full", "exact", "category_first", "objects_only", "relations_only")
METHOD_LABELS = ("Full", "Exact joint", "Category-first", "Objects only", "Relations only")
RANK_FIELDS = {
    "query_id", "method", "in_table8", "candidate_count",
    "abstained", "target_rank_low", "target_rank_high",
}
TIME_FIELDS = {"cohort", "method", "pass", "query_count", "mean_ms"}


@dataclass(frozen=True)
class Interval:
    low: int | None
    high: int | None


def records(path, fields):
    with path.open(encoding="utf-8-sig") as source:
        for number, line in enumerate(source, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("expected a JSON object")
                missing = fields - row.keys()
                if missing:
                    raise ValueError(f"missing fields: {', '.join(sorted(missing))}")
            except ValueError as error:
                raise ValueError(f"{path}:{number}: {error}") from error
            yield row


def read_ledger(path):
    runs = defaultdict(dict)
    included = {}
    pool_size = None
    for row in records(path, RANK_FIELDS):
        query = row["query_id"]
        method = row["method"]
        count = row["candidate_count"]
        selected = row["in_table8"]
        if not isinstance(query, str) or not query.strip() or query.strip() != query:
            raise ValueError("query_id must be a nonempty ID without surrounding whitespace")
        if method not in METHODS:
            raise ValueError(f"{query}: unknown method {method!r}")
        if type(count) is not int or count < 1 or (pool_size is not None and count != pool_size):
            raise ValueError(f"{query}/{method}: expected a fixed positive candidate_count")
        pool_size = count
        if type(selected) is not bool or selected != included.setdefault(query, selected):
            raise ValueError(f"{query}: inconsistent or invalid in_table8 flag")
        if method in runs[query]:
            raise ValueError(f"{query}/{method}: duplicate interval")
        low, high = row["target_rank_low"], row["target_rank_high"]
        if type(row["abstained"]) is not bool:
            raise ValueError(f"{query}/{method}: abstained must be boolean")
        if row["abstained"]:
            if low is not None or high is not None:
                raise ValueError(f"{query}/{method}: an abstention requires two null ranks")
        elif type(low) is not int or type(high) is not int or not 1 <= low <= high <= count:
            raise ValueError(f"{query}/{method}: invalid inclusive target rank interval")
        runs[query][method] = Interval(low, high)
    if not runs:
        raise ValueError("empty interval ledger")
    for query, methods in runs.items():
        missing = set(METHODS) - methods.keys()
        if missing:
            raise ValueError(f"{query}: missing methods: {', '.join(sorted(missing))}")
    return runs, included, pool_size


def summarize(intervals, pool_size):
    """Expected metrics under a uniform permutation of each target's tied block."""
    hits1 = hits3 = reciprocal = target_rank = Fraction()
    strict1 = strict3 = abstained = 0
    for interval in intervals:
        low, high = interval.low, interval.high
        if low is None:
            abstained += 1
            target_rank += pool_size + 1
            continue
        width = high - low + 1
        hits1 += Fraction(int(low == 1), width)
        hits3 += Fraction(max(0, min(3, high) - low + 1), width)
        reciprocal += sum(Fraction(1, rank) for rank in range(low, high + 1)) / width
        target_rank += Fraction(low + high, 2)
        strict1 += high == 1
        strict3 += high <= 3
    n = len(intervals)
    return {
        "query_count": n, "abstentions": abstained, "unique_first": strict1,
        "guaranteed_top3": strict3, "hit_at_1": float(hits1 / n) if n else None,
        "hit_at_3": float(hits3 / n) if n else None,
        "mrr": float(reciprocal / n) if n else None,
        "mtr": float(target_rank / n) if n else None,
    }


def attach_timings(cohorts, path):
    measurements = defaultdict(dict)
    timed_cohorts = set()
    for row in records(path, TIME_FIELDS):
        cohort, method = row["cohort"], row["method"]
        if not isinstance(cohort, str) or cohort not in cohorts or method not in METHODS:
            raise ValueError(f"unknown timing cohort/method: {cohort!r}/{method!r}")
        sample = cohorts[cohort][method]
        count, rep, value = row["query_count"], row["pass"], row["mean_ms"]
        if type(count) is not int or count <= 0 or count != sample["query_count"]:
            raise ValueError(f"{cohort}/{method}: timing query_count does not match the cohort")
        if type(rep) is not int or rep not in (1, 2, 3):
            raise ValueError(f"{cohort}/{method}: expected measured pass 1, 2 or 3")
        if type(value) not in (float, int) or not isfinite(value) or value < 0:
            raise ValueError(f"{cohort}/{method}: invalid mean_ms")
        group = measurements[cohort, method]
        if rep in group:
            raise ValueError(f"{cohort}/{method}: duplicate timing pass {rep}")
        group[rep] = value
        timed_cohorts.add(cohort)
    if not timed_cohorts:
        raise ValueError("empty timing ledger")
    for cohort in timed_cohorts:
        for method in METHODS:
            values = measurements[cohort, method]
            if len(values) != 3:
                raise ValueError(f"{cohort}/{method}: expected three measured cohort means")
            cohorts[cohort][method]["timing"] = {
                "passes": 3, "mean_ms": mean(values.values()), "sd_ms": stdev(values.values())
            }


def aggregate(ledger, timings=None, check_paper_counts=False):
    runs, included, pool_size = read_ledger(ledger)
    table8 = [query for query in runs if included[query]]
    spanning = Interval(1, pool_size)
    all_tied = {query for query in table8 if pool_size > 1 and runs[query]["full"] == spanning}
    groups = {
        "all": list(runs), "table8": table8, "all_tied": sorted(all_tied),
        "remaining": [query for query in table8 if query not in all_tied],
    }
    if check_paper_counts:
        counts = (pool_size, len(runs), len(table8), len(all_tied), len(groups["remaining"]))
        if counts != (10, 336, 304, 82, 222):
            raise ValueError(f"candidate/all/Table 8/all-tied/remaining counts differ: {counts}")
    cohorts = {
        cohort: {method: summarize([runs[q][method] for q in queries], pool_size)
                 for method in METHODS}
        for cohort, queries in groups.items()
    }
    if timings is not None:
        attach_timings(cohorts, timings)
    return {"candidate_count": pool_size, "cohorts": cohorts}


def markdown(result):
    cohorts = result["cohorts"]

    def fmt(value, spec):
        return "n/a" if value is None else format(value, spec)

    def method_table(cohort):
        rows = ["| Setting | Hit@1 | Hit@3 | MRR | MTR | Warm time, mean +/- SD (ms) |",
                "|---|---:|---:|---:|---:|---:|"]
        for method, name in zip(METHODS, METHOD_LABELS):
            r = cohorts[cohort][method]
            timing = r.get("timing")
            ms = f"{timing['mean_ms']:.3f} +/- {timing['sd_ms']:.3f}" if timing else "n/a"
            rows.append(f"| {name} | {fmt(r['hit_at_1'], '.2%')} | {fmt(r['hit_at_3'], '.2%')} "
                        f"| {fmt(r['mrr'], '.4f')} | {fmt(r['mtr'], '.4f')} | {ms} |")
        return rows

    full = cohorts["all"]["full"]
    lines = [f"Full on all {full['query_count']} queries across {result['candidate_count']} "
             f"candidate spaces: Hit@1 {full['hit_at_1']:.2%}, Hit@3 {full['hit_at_3']:.2%}, "
             f"unique first {full['unique_first']}/{full['query_count']}.", "",
             f"## Table 8 ({cohorts['table8']['full']['query_count']} queries)", "",
             *method_table("table8"), "",
             "## Table 9 (Full)", "",
             "| Query set | Queries | Unique first | Hit@1 | Hit@3 |",
             "|---|---:|---:|---:|---:|"]
    for cohort, label in (("table8", "Table 8"), ("all_tied", "All candidates tied"),
                          ("remaining", "Remaining")):
        r = cohorts[cohort]["full"]
        n = r["query_count"]
        unique = f"{r['unique_first']}/{n} ({r['unique_first'] / n:.2%})" if n else "n/a"
        lines.append(f"| {label} | {n} | {unique} | {fmt(r['hit_at_1'], '.2%')} "
                     f"| {fmt(r['hit_at_3'], '.2%')} |")
    lines += ["", "## Supplementary Table S1 (remaining queries)", "", *method_table("remaining")]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True, help="JSON Lines target intervals")
    parser.add_argument("--timings", type=Path, help="JSON Lines measured per-pass cohort means")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--check-paper-counts", action="store_true",
                        help="require the paper's 10/336/304/82/222 candidate and cohort counts")
    args = parser.parse_args(argv)
    try:
        result = aggregate(args.ledger, args.timings, args.check_paper_counts)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False) if args.format == "json" else markdown(result))


if __name__ == "__main__":
    main()
