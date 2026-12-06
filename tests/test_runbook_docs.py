"""Every step in the generated runbook must carry the five fields the acceptance asks for."""
import re

from conftest import read_json

REQUIRED_MARKERS = [
    "- 负责角色：",
    "- 预计耗时：",
    "```bash",
    "- 成功判据：",
    "- 失败分支：",
    "| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |",
]


def sections_of(runbook: str) -> dict:
    parts = re.split(r"^### (S\d+|D\d) ", runbook, flags=re.MULTILINE)
    out = {}
    for index in range(1, len(parts), 2):
        out[parts[index]] = parts[index + 1]
    return out


def test_every_step_has_role_owner_duration_command_success_failure():
    runbook = (__import__("conftest").ROOT / "docs/runbook.md").read_text(encoding="utf-8")
    sections = sections_of(runbook)
    timeline = read_json("docs/timeline.json")
    for step in timeline["steps"]:
        assert step["id"] in sections, f"{step['id']} has no section in the runbook"
        body = sections[step["id"]]
        for marker in REQUIRED_MARKERS:
            assert marker in body, f"{step['id']} is missing {marker}"
        assert str(step["duration_min"]) in body


def test_three_go_no_go_decision_points_quantified():
    text = (__import__("conftest").ROOT / "docs/decision-points.md").read_text(encoding="utf-8")
    timeline = read_json("docs/timeline.json")
    assert text.count("## 决策点") == 3
    for decision in timeline["decisions"]:
        assert decision["title"] in text, decision["title"]
        assert "决策角色" in text and "量化阈值" in text
        assert "☐ Go / ☐ No-Go" in text
    for decision in timeline["decisions"]:
        for criterion in decision["criteria"]:
            assert criterion["metric"] in text, f"criterion {criterion['metric']} missing from the table"


def test_runbook_states_the_window_and_buffer():
    text = (__import__("conftest").ROOT / "docs/runbook.md").read_text(encoding="utf-8")
    assert "240 分钟" in text
    assert "60 分钟" in text
    assert "回滚缓冲" in text


def test_runbook_has_no_template_leftovers():
    text = (__import__("conftest").ROOT / "docs/runbook.md").read_text(encoding="utf-8")
    for leftover in ("TODO", "TBD", "待补充", "（待定）", "XXX"):
        assert leftover not in text
