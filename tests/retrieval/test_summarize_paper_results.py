import json
from pathlib import Path

import pytest

from scripts.retrieval import summarize_paper_results as report


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "paper_results"
LEDGER = FIXTURE / "intervals.jsonl"
TIMES = FIXTURE / "warm_pass_means.jsonl"


def load_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def write_rows(path, rows):
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    return path


def test_expected_tie_metrics_and_abstention_penalty():
    result = report.summarize([report.Interval(1, 2)], 4)
    assert (result["hit_at_1"], result["mrr"], result["mtr"]) == (0.5, 0.75, 1.5)
    ranked = report.summarize([report.Interval(2, 4)], 4)
    assert ranked["hit_at_1"] == 0
    assert ranked["hit_at_3"] == pytest.approx(2 / 3)
    assert (ranked["unique_first"], ranked["guaranteed_top3"]) == (0, 0)
    abstained = report.summarize([report.Interval(None, None)], 10)
    assert [abstained[k] for k in ("hit_at_1", "hit_at_3", "mrr", "mtr", "abstentions")] == [
        0, 0, 0, 11, 1]


def test_full_partition_applies_to_all_settings_and_timing(tmp_path, capsys):
    report.main(["--ledger", str(LEDGER), "--timings", str(TIMES), "--format", "json"])
    cohorts = json.loads(capsys.readouterr().out)["cohorts"]
    assert [cohorts[name]["full"]["query_count"] for name in
            ("all", "table8", "all_tied", "remaining")] == [4, 3, 1, 2]
    assert cohorts["all"]["full"]["unique_first"] == 1
    table8 = cohorts["table8"]["full"]
    assert table8["hit_at_1"] == pytest.approx((0.5 + 0.25) / 3)
    assert table8["hit_at_3"] == pytest.approx((1 + 0.75 + 2 / 3) / 3)
    assert table8["timing"] == {"passes": 3, "mean_ms": 12, "sd_ms": 1}
    assert "timing" not in cohorts["remaining"]["full"]
    # The retained Full partition contains both queries even when their Exact scores tie all rooms.
    assert cohorts["remaining"]["exact"]["query_count"] == 2
    assert cohorts["remaining"]["exact"]["hit_at_1"] == pytest.approx((1/3 + 1/4) / 2)
    assert cohorts["all_tied"]["relations_only"]["hit_at_1"] == 0.5
    # Re-label and shuffle the ledger: ordering and ID cannot affect any scores.
    rows = load_rows(LEDGER)
    for row in rows:
        row["query_id"] = row["query_id"][::-1]
    shuffled = write_rows(tmp_path / "renamed.jsonl", reversed(rows))
    assert report.aggregate(shuffled, TIMES)["cohorts"] == cohorts


@pytest.mark.parametrize("field,value", [
    ("target_rank_low", -1), ("target_rank_high", 8), ("target_rank_low", 2.0),
    ("abstained", True), ("abstained", 0), ("candidate_count", 3),
    ("in_table8", False), ("method", "legacy"),
])
def test_malformed_ledger_rows_are_rejected(tmp_path, field, value):
    rows = load_rows(LEDGER)
    rows[1][field] = value
    with pytest.raises(ValueError):
        report.aggregate(write_rows(tmp_path / "bad.jsonl", rows))


def test_missing_and_duplicate_methods_and_expected_counts(tmp_path):
    rows = load_rows(LEDGER)
    with pytest.raises(ValueError, match="missing methods"):
        report.aggregate(write_rows(tmp_path / "missing.jsonl", rows[1:]))
    with pytest.raises(ValueError, match="duplicate interval"):
        report.aggregate(write_rows(tmp_path / "duplicate.jsonl", [*rows, rows[0]]))
    with pytest.raises(ValueError, match="counts differ"):
        report.aggregate(LEDGER, check_paper_counts=True)


def test_full_abstention_is_retained_and_empty_groups_do_not_invent_metrics(tmp_path):
    rows = [r for r in load_rows(LEDGER) if r["query_id"] == "synthetic-b"]
    for row in rows:
        row.update(abstained=True, target_rank_low=None, target_rank_high=None)
    result = report.aggregate(write_rows(tmp_path / "abstain.jsonl", rows))
    assert result["cohorts"]["remaining"]["full"]["abstentions"] == 1
    assert result["cohorts"]["all_tied"]["full"]["hit_at_1"] is None
    assert "n/a" in report.markdown(result)


def test_single_candidate_is_a_unique_rank_not_an_all_tied_set(tmp_path):
    rows = [r for r in load_rows(LEDGER) if r["query_id"] == "synthetic-b"]
    for row in rows:
        row.update(candidate_count=1, target_rank_low=1, target_rank_high=1)
    result = report.aggregate(write_rows(tmp_path / "singleton.jsonl", rows))
    assert result["cohorts"]["remaining"]["full"]["unique_first"] == 1
    assert result["cohorts"]["all_tied"]["full"]["query_count"] == 0


def test_timing_requires_all_three_passes_for_same_cohort(tmp_path):
    rows = load_rows(TIMES)
    with pytest.raises(ValueError, match="three measured cohort means"):
        report.aggregate(LEDGER, write_rows(tmp_path / "missing.jsonl", rows[1:]))
    with pytest.raises(ValueError, match="duplicate timing pass"):
        report.aggregate(LEDGER, write_rows(tmp_path / "duplicate.jsonl", [*rows, rows[0]]))
    rows[0]["query_count"] += 1
    with pytest.raises(ValueError, match="does not match"):
        report.aggregate(LEDGER, write_rows(tmp_path / "wrong-size.jsonl", rows))
