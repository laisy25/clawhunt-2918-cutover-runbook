"""The Gantt chart must display the same numbers the timeline computes (<= 4 h, >= 60 min)."""
import re

from conftest import ROOT, read_json


def test_gantt_matches_timeline_numbers():
    from test_timeline import window_math

    timeline = read_json("docs/timeline.json")
    gantt = (ROOT / "docs/gantt.md").read_text(encoding="utf-8")
    math = window_math(timeline)

    assert "240 分钟" in gantt
    assert f"{math['buffer']} 分钟" in gantt
    assert "≤ 4 小时" in gantt
    assert "≥ 60 分钟" in gantt
    for step in timeline["steps"]:
        assert step["title"] in gantt, f"{step['title']} missing from the Gantt table"


def test_gantt_svg_contains_every_row_and_the_buffer_band():
    svg = (ROOT / "docs/gantt.svg").read_text(encoding="utf-8")
    timeline = read_json("docs/timeline.json")
    assert svg.startswith("<svg")
    assert "受保护回滚缓冲 60 分钟" in svg
    for step in timeline["steps"]:
        assert step["id"] in svg
    heights = [float(x) for x in re.findall(r'<rect[^>]*height="([0-9.]+)"', svg)]
    assert heights, "the chart has no bars"


def test_checklist_template_lists_every_step_and_decision():
    checklist = (ROOT / "templates/checklist-template.md").read_text(encoding="utf-8")
    timeline = read_json("docs/timeline.json")
    for step in timeline["steps"]:
        assert f"| {step['id']} |" in checklist
    assert "| BUF |" in checklist
    for decision in timeline["decisions"]:
        assert decision["id"] in checklist
    assert "☐ Go ☐ No-Go" in checklist
