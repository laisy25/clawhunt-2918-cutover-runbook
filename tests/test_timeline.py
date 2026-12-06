"""The window must be <= 4 hours and must reserve >= 1 hour of rollback buffer."""
import re

from conftest import read_json

LIMIT_MINUTES = 240
BUFFER_MINIMUM = 60


def active_steps(timeline):
    return [s for s in timeline["steps"] if s["kind"] in ("op", "wait")]


def window_math(timeline):
    window = timeline["task"]["window"]
    last_active = max(s["offset_min"] + s["duration_min"] for s in active_steps(timeline))
    close = next(s for s in timeline["steps"] if s["kind"] == "close")
    return {
        "total": window["total_minutes"],
        "first": min(s["offset_min"] for s in timeline["steps"]),
        "last_active": last_active,
        "close": close["offset_min"],
        "buffer_start": window["buffer"]["start_offset"],
        "buffer": close["offset_min"] - window["buffer"]["start_offset"],
    }


def test_window_under_four_hours_with_hour_buffer(timeline):
    math = window_math(timeline)
    assert math["total"] <= LIMIT_MINUTES, f"window is {math['total']} minutes"
    assert math["buffer"] >= BUFFER_MINIMUM, f"buffer is {math['buffer']} minutes"
    assert math["close"] - math["first"] == math["total"], "declared total must match the timeline span"


def test_declared_buffer_matches_computed_buffer(timeline):
    declared = timeline["task"]["window"]["buffer"]
    math = window_math(timeline)
    assert declared["minutes"] == math["buffer"]
    assert declared["start_offset"] == math["buffer_start"]
    assert math["last_active"] <= math["close"], "a step runs past the window close"


def test_rollback_plan_fits_inside_the_buffer(timeline):
    """The buffer is 60 minutes; the read-only observation eats the first 30, so the rollback
    plan must fit the remaining 30 minutes of the reserved block."""
    budget = sum(item["minutes"] for item in timeline["rollback"])
    math = window_math(timeline)
    close = math["close"]
    final_decision = max(d["offset_min"] for d in timeline["decisions"])
    usable = close - final_decision
    assert budget <= usable, f"rollback needs {budget} minutes, only {usable} left after the last decision"
    assert budget <= math["buffer"]


def test_steps_are_chronological_and_do_not_overlap(timeline):
    steps = sorted(timeline["steps"], key=lambda s: s["offset_min"])
    previous_end = None
    for step in steps:
        if step["kind"] == "close":
            continue
        assert step["offset_min"] >= (previous_end if previous_end is not None else -10_000), step["id"]
        previous_end = step["offset_min"] + step["duration_min"]


def test_every_step_declares_the_five_required_fields(timeline):
    for step in timeline["steps"]:
        for field in ("owner", "duration_min", "command", "success", "failure_branch"):
            assert step.get(field) is not None, f"{step['id']} is missing {field}"
        for field in ("owner", "command", "success", "failure_branch"):
            assert step[field], f"{step['id']} has an empty {field}"
        assert step["duration_min"] >= 0
        assert step["command"], f"{step['id']} has no command"
        assert step["kind"] in ("op", "wait", "close")


def test_three_decision_points_are_quantified(timeline):
    decisions = timeline["decisions"]
    assert len(decisions) == 3
    for decision in decisions:
        assert decision["deciders"], decision["id"]
        assert decision["quorum"], decision["id"]
        assert decision["on_no_go"], decision["id"]
        for criterion in decision["criteria"]:
            assert re.search(r"\d", criterion["threshold"]), (
                f"{decision['id']} criterion {criterion['metric']} has no numeric threshold")
            assert criterion["source"], criterion["id"] if "id" in criterion else criterion["metric"]


def test_decision_points_sit_after_their_steps(timeline):
    by_id = {s["id"]: s for s in timeline["steps"]}
    for decision in timeline["decisions"]:
        step = by_id[decision["after_step"]]
        assert decision["offset_min"] >= step["offset_min"] + step["duration_min"], decision["id"]
