"""The rehearsal record must be a real, complete, time-stamped checklist."""
import csv
import json

import pytest

import conftest


def load_record():
    record = conftest.read_json("evidence/rehearsal-actual.json")
    if record is None:
        pytest.skip("run scripts.rehearse first")
    return record


def test_rehearsal_record_covers_every_step_with_actual_time():
    record = load_record()
    timeline = conftest.read_json("docs/timeline.json")
    recorded = {row["id"] for row in record["records"]}
    expected = {step["id"] for step in timeline["steps"]}
    assert expected.issubset(recorded), f"missing steps: {expected - recorded}"
    for row in record["records"]:
        assert row["start_local"] and row["end_local"], row["id"]
        assert row["actual_seconds"] >= 0
        assert row["ok"] is True, f"{row['id']} did not pass: {row.get('error')} {row.get('detail')}"


def test_rehearsal_decisions_were_go():
    record = load_record()
    decisions = {row["id"]: row for row in record["records"] if row["id"].startswith("D")}
    assert set(decisions) == {"D1", "D2", "D3"}
    for decision_id, row in decisions.items():
        assert row["ok"] is True, f"{decision_id} was No-Go: {row['detail']}"


def test_rehearsal_csv_matches_the_markdown_record():
    record = load_record()
    path = conftest.ROOT / "evidence/rehearsal-record.csv"
    assert path.exists()
    with path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) >= len(record["records"])
    assert all(row["ticked"] == "☑" for row in rows)
    markdown = (conftest.ROOT / "evidence/rehearsal-record.md").read_text(encoding="utf-8")
    for row in rows:
        assert row["step"] in markdown


def test_rollback_drill_ran_and_passed():
    drill = conftest.read_json("evidence/rollback-drill.json")
    if drill is None:
        pytest.skip("rollback drill not run")
    assert drill["verdict"] == "PASS"
    assert drill["seconds"] <= 60 * 60, "the drill must fit the 60 minute buffer"
    assert [step["step"] for step in drill["steps"]][:4] == [
        "R1-route-back", "R2-alembic-down", "R3-maintenance-on", "R4-unfreeze"]
