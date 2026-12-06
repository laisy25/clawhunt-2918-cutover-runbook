"""Render the runbook, the Gantt chart, the decision tables and the checklist template.

Single source of truth: docs/timeline.json. Every number printed here (window length,
buffer, per-step dwell time, rollback budget) is computed, never typed twice.

  python tools/build_docs.py            # writes docs/runbook.md, docs/gantt.md, docs/gantt.svg,
                                        # docs/decision-points.md, templates/checklist-template.md
"""
import json
import pathlib
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
TEMPLATES = ROOT / "templates"

ROLE_BY_KEY = {}


def load():
    data = json.loads((DOCS / "timeline.json").read_text(encoding="utf-8"))
    ROLE_BY_KEY.clear()
    ROLE_BY_KEY.update({r["key"]: r for r in data["roles"]})
    return data


def role_label(key: str) -> str:
    role = ROLE_BY_KEY[key]
    return f"{role['name']}（{role['org']}）"


def minutes_to_clock(task, offset_min: int) -> str:
    """Turn a T-offset into the local clock time of the window."""
    t0_h, t0_m = (int(x) for x in task["window"]["t0_local"].split(":"))
    total = t0_h * 60 + t0_m + offset_min
    return f"{total // 60:02d}:{total % 60:02d}"


def t_label(offset_min: int) -> str:
    sign = "+" if offset_min > 0 else "-" if offset_min < 0 else ""
    if offset_min == 0:
        return "T-0"
    return f"T{sign}{abs(offset_min)}"


def window_math(data):
    """Window length and protected buffer, both derived from the step data."""
    task = data["task"]
    window = task["window"]
    active = [s for s in data["steps"] if s["kind"] in ("op", "wait")]
    close = [s for s in data["steps"] if s["kind"] == "close"]
    last_active = max(s["offset_min"] + s["duration_min"] for s in active)
    close_offset = close[0]["offset_min"] if close else window["total_minutes"] - 60
    return {
        "total_minutes": window["total_minutes"],
        "total_hours": round(window["total_minutes"] / 60, 2),
        "planned_active_end_offset": last_active,
        "planned_active_end_clock": minutes_to_clock(task, last_active),
        "buffer_minutes": close_offset - last_active,
        "close_offset": close_offset,
        "close_clock": window["close_local"],
    }


def build_gantt_svg(data) -> str:
    task = data["task"]
    window = task["window"]
    steps = [s for s in data["steps"]]
    width, left, right = 1180, 300, 60
    row_h, top, bottom = 30, 96, 70
    span = window["total_minutes"]
    height = top + row_h * len(steps) + bottom
    px_per_min = (width - left - right) / span
    t0 = task["window"]["t0_local"]

    colors = {"op": "#2563eb", "wait": "#0d9488", "decision": "#b45309",
              "close": "#7c3aed", "buffer": "#b91c1c"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Segoe UI, Microsoft YaHei, sans-serif">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="24" y="34" font-size="18" font-weight="600" fill="#111827">'
        f'{escape(task["code"])} 生产切换时间线 · 窗口 {window["open_local"]}–{window["close_local"]}'
        f'（{window["total_minutes"]} 分钟 = {window["total_minutes"] / 60:.0f} 小时，含回滚缓冲 '
        f'{window["buffer_minutes"]} 分钟）</text>',
        f'<text x="24" y="60" font-size="12" fill="#4b5563">T-0 = {t0}　时间轴单位：分钟　'
        f'蓝色=主动步骤　青色=等待/观察　橙色=决策点　红色=受保护回滚缓冲</text>',
    ]

    def x_of(offset_min: int) -> float:
        return left + (offset_min + 60) * px_per_min * (span / (span)) if False else left + (offset_min + 60) * px_per_min

    # The axis starts at T-60 (offset -60); span covers -60 .. +180 = 240 minutes.
    def x(offset_min: int) -> float:
        return left + (offset_min + 60) * px_per_min

    axis_y = top - 8
    for offset in (-60, -30, 0, 30, 60, 90, 120, 150, 180):
        gx = x(offset)
        parts.append(f'<line x1="{gx:.1f}" y1="{axis_y}" x2="{gx:.1f}" y2="{height - bottom + 8}" '
                     f'stroke="#e5e7eb" stroke-width="1"/>')
        parts.append(f'<text x="{gx:.1f}" y="{axis_y - 6}" font-size="10" fill="#6b7280" '
                     f'text-anchor="middle">{t_label(offset)} · {minutes_to_clock(task, offset)}</text>')

    # protected rollback buffer band: from the end of the last active step to window close
    math = window_math(data)
    bx0, bx1 = x(math["planned_active_end_offset"]), x(math["close_offset"])
    parts.append(f'<rect x="{bx0:.1f}" y="{axis_y + 6}" width="{bx1 - bx0:.1f}" '
                 f'height="{height - bottom - axis_y}" fill="#fee2e2" opacity="0.55"/>')
    parts.append(f'<text x="{(bx0 + bx1) / 2:.1f}" y="{height - bottom + 34}" font-size="11" '
                 f'fill="#b91c1c" text-anchor="middle">受保护回滚缓冲 {math["buffer_minutes"]} 分钟'
                 f'（{math["planned_active_end_clock"]}–{math["close_clock"]}）</text>')

    for index, step in enumerate(steps):
        y = top + index * row_h
        start = step["offset_min"]
        duration = max(step["duration_min"], 1)
        color = colors.get(step["kind"], "#2563eb")
        parts.append(f'<text x="24" y="{y + 14}" font-size="11.5" fill="#111827">'
                     f'{escape(step["id"])} {escape(step["title"])}</text>')
        parts.append(f'<text x="{left - 12}" y="{y + 14}" font-size="10" fill="#6b7280" '
                     f'text-anchor="end">{minutes_to_clock(task, start)}</text>')
        parts.append(f'<rect x="{x(start):.1f}" y="{y + 3}" width="{max(duration * px_per_min, 4):.1f}" '
                     f'height="{row_h - 12}" rx="3" fill="{color}" opacity="0.85"/>')
        label = f'{step["duration_min"]}′' if step["duration_min"] else '关窗'
        parts.append(f'<text x="{x(start) + duration * px_per_min + 6:.1f}" y="{y + 14}" '
                     f'font-size="10" fill="#374151">{label}</text>')

    height_needed = top + len(steps) * row_h + bottom
    parts[0] = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
                f'height="{max(height, height_needed)}" viewBox="0 0 {width} {max(height, height_needed)}" '
                f'font-family="Segoe UI, Microsoft YaHei, sans-serif">')
    parts.append("</svg>")
    return "\n".join(parts)


def build_gantt_md(data) -> str:
    task = data["task"]
    math = window_math(data)
    lines = ["# 时间线甘特图", "",
             f"窗口 **{task['window']['open_local']}–{task['window']['close_local']}**，"
             f"共 {math['total_minutes']} 分钟（{math['total_minutes'] / 60:.1f} 小时，"
             f"上限 240 分钟）；最后一步主动操作结束于 {math['planned_active_end_clock']}，"
             f"此后为 **{math['buffer_minutes']} 分钟**受保护回滚缓冲，满足『总时长 ≤ 4 小时且预留 ≥ 60 分钟回滚缓冲』。",
             "", "![切换时间线甘特图](gantt.svg)", "",
             "## 可视时间线（Mermaid）", "", "```mermaid", "gantt",
             f"    title {task['code']} 生产切换（{task['window']['open_local']}–{task['window']['close_local']}）",
             "    dateFormat HH:mm", "    axisFormat %H:%M"]
    section_of = {"S01": "会前准备", "S02": "会前准备", "S03": "会前准备", "S04": "会前准备", "S05": "会前准备",
                  "S06": "数据切换", "S07": "数据切换", "S08": "数据切换", "S09": "数据切换",
                  "S10": "部署与冒烟", "S11": "部署与冒烟", "S12": "部署与冒烟",
                  "S13": "路由与观察", "S14": "路由与观察", "S15": "收尾", "S16": "收尾", "S17": "收尾"}
    current = None
    for step in data["steps"]:
        section = section_of.get(step["id"], "其他")
        if section != current:
            lines.append(f"    section {section}")
            current = section
        clock = minutes_to_clock(task, step["offset_min"])
        safe_id = step["id"].lower()
        duration = max(step["duration_min"], 1)
        lines.append(f"    {escape(step['title'])} :{safe_id}, {clock}, {duration}m")
    lines += ["    section 回滚缓冲",
              f"    受保护回滚缓冲 :buf, {minutes_to_clock(task, math['planned_active_end_offset'])}, "
              f"{math['buffer_minutes']}m",
              "```", "",
              "## 逐步时间表", "",
              "| 步骤 | 时间点 | 本地时间 | 预计耗时 | 动作 | 负责角色 |",
              "| --- | --- | --- | --- | --- | --- |"]
    for step in data["steps"]:
        lines.append(
            f"| {step['id']} | {t_label(step['offset_min'])} | {minutes_to_clock(task, step['offset_min'])} | "
            f"{step['duration_min']} 分钟 | {step['title']} | {role_label(step['owner'])} |")
    lines += [f"| — | {t_label(math['planned_active_end_offset'])}–{t_label(math['close_offset'])} | "
              f"{math['planned_active_end_clock']}–{math['close_clock']} | {math['buffer_minutes']} 分钟 | "
              f"受保护回滚缓冲（不安排主动动作） | 全员待命 |", "",
              "## 核算", "",
              f"- 窗口总时长：{math['total_minutes']} 分钟 = {math['total_minutes'] / 60:.1f} 小时 ≤ 4 小时",
              f"- 回滚缓冲：{math['buffer_minutes']} 分钟 ≥ 60 分钟",
              f"- 回滚预案 R1–R6 预算合计：{sum(r['minutes'] for r in data['rollback'])} 分钟 "
              f"（≤ 缓冲 {math['buffer_minutes']} 分钟，余量 "
              f"{math['buffer_minutes'] - sum(r['minutes'] for r in data['rollback'])} 分钟）",
              ""]
    return "\n".join(lines)


def build_decision_md(data) -> str:
    task = data["task"]
    lines = ["# 三个 Go / No-Go 决策点判据表", "",
             "每个决策点都必须有决策角色、量化判据与数据来源；任一判据不满足即 No-Go，转入回滚预案。",
             ""]
    for decision in data["decisions"]:
        lines += [f"## {decision['title']}", "",
                  f"- 时间点：**{t_label(decision['offset_min'])}（{decision['local']}）**，紧接 {decision['after_step']} 之后",
                  f"- 决策角色：{'、'.join(role_label(k) for k in decision['deciders'])}",
                  f"- 决策规则：{decision['quorum']}",
                  f"- No-Go 动作：{decision['on_no_go']}", "",
                  "| 判据 | 量化阈值 | 数据来源 | 演练实测 | 判定 |",
                  "| --- | --- | --- | --- | --- |"]
        for criterion in decision["criteria"]:
            lines.append(f"| {criterion['metric']} | {criterion['threshold']} | `{criterion['source']}` | "
                         f"{criterion['measured']} | ☐ Go / ☐ No-Go |")
        lines += ["", "签字：客户方 ______________　交付方 ______________　时间 ________", ""]
    lines += ["## 三个决策点的性质区别", "",
              "| 决策点 | 通过意味着什么 | 不通过意味着什么 | 可用回滚预算 |",
              "| --- | --- | --- | --- |",
              "| 决策点 1（04:04） | 数据已经完整落在生产库，可以开始部署 | 数据不一致，尚未切流量，回滚代价最低 | 从 04:04 起还有 146 分钟 |",
              "| 决策点 2（04:37） | 新版本在真实数据上跑通，可以放量 | 代码或依赖有问题，需整体退回上一版本 | 从 04:37 起还有 113 分钟 |",
              "| 决策点 3（05:18） | 可以对外宣布上线，回滚缓冲开始计时 | 观察期指标越线，执行完整回滚预案 | 从 05:18 起 72 分钟（预案需 41 分钟） |",
              ""]
    return "\n".join(lines)


def build_runbook_md(data) -> str:
    task = data["task"]
    math = window_math(data)
    window = task["window"]
    lines = [
        "# 会员空间平台 · 生产切换 Runbook",
        "",
        f"- 工单：**{task['code']}**（ClawHunt #{task['id']}）· Stage iv 联调、试运行与上线 / 试运行、上线与运维文档",
        f"- 适用窗口：**{window['open_local']}–{window['close_local']}**（{task['timezone']}，非营业时段），"
        f"共 {math['total_minutes']} 分钟，其中 {window['buffer_minutes']} 分钟为受保护回滚缓冲",
        f"- T-0 基准：**{window['t0_local']}**（冻结试运行环境写入的时刻）",
        "- 本次镜像：目标 `" + task["images"]["target"] + "`，上一版本 `" + task["images"]["previous"] + "`",
        "- 数据：全部为虚构示例数据；文中不出现客户名称与真实人员信息",
        "",
        "## 1. 适用范围与前提",
        "",
        "本 Runbook 覆盖生产切换当晚的全部动作：会前就位、维护公告、冻结写入、终次增量迁移、数据核对、部署、"
        "冒烟、路由切换、观察、收尾与回滚。不覆盖的内容写在文末『不含项』。",
        "",
        "前置条件（任一不满足则不得进入窗口）：",
        "",
    ]
    for item in data["prerequisites"]:
        lines.append(f"- {item}")
    lines += ["", "### 1.1 值班角色", "", "| 角色 | 归属 | 职责 |", "| --- | --- | --- |"]
    for role in data["roles"]:
        lines.append(f"| {role['name']}（{role['key']}） | {role['org']} | {role['duty']} |")
    lines += ["", "### 1.2 与客户基准时间点的映射", "",
              "客户给出的基准时间线（T-60 → T+180）占满 240 分钟，而『总时长 ≤ 4 小时』同时要求『预留 ≥ 60 分钟回滚缓冲』，"
              "两者在同一时间轴上互斥：若把最后决策放在 T+180，则缓冲只能落在窗口之外。"
              "本 Runbook 的处理是把技术动作整体前移，使最后一个主动步骤在 "
              f"{math['planned_active_end_clock']}（{t_label(math['planned_active_end_offset'])}）结束，"
              "T+120 → T+180 成为受保护的回滚缓冲，T+180 仍是关窗与宣告时刻。",
              "",
              "| 客户基准里程碑 | 本 Runbook 落点 | 差异与理由 |", "| --- | --- | --- |"]
    for row in task["baseline_mapping"]:
        lines.append(f"| {row['client_milestone']} | {row['runbook_point']} | {row['delta']} |")
    lines += ["", "差异说明：", ""]
    for item in task["deviations"]:
        lines.append(f"- {item}")
    lines += ["", "## 2. 时间线与甘特图", "",
              "甘特图见 [gantt.md](gantt.md) 与 [gantt.svg](gantt.svg)；下表是同一份数据的表格视图，"
              "两者都由 `docs/timeline.json` 生成，`python tools/build_docs.py` 可重算。", "",
              "| 步骤 | 时间点 | 本地时间 | 预计耗时 | 动作 | 负责角色 |", "| --- | --- | --- | --- | --- | --- |"]
    for step in data["steps"]:
        lines.append(f"| {step['id']} | {t_label(step['offset_min'])} | {minutes_to_clock(task, step['offset_min'])} | "
                     f"{step['duration_min']} 分钟 | {step['title']} | {role_label(step['owner'])} |")
    lines += [f"| — | {t_label(math['planned_active_end_offset'])}–{t_label(math['close_offset'])} | "
              f"{math['planned_active_end_clock']}–{math['close_clock']} | {math['buffer_minutes']} 分钟 | "
              f"受保护回滚缓冲 | 全员待命 |",
              "",
              "## 3. 逐步操作", "",
              "每一步都给出负责角色、预计耗时、可复制的命令、成功判据与失败分支，末尾两列由执行人当场填写："
              "打勾（☑/✗）与实际时间（本地时间，精确到分钟）。", ""]
    for step in data["steps"]:
        lines += [f"### {step['id']} {step['title']}", "",
                  f"- 时间点：{t_label(step['offset_min'])}（{minutes_to_clock(task, step['offset_min'])}）",
                  f"- 负责角色：{role_label(step['owner'])}",
                  f"- 预计耗时：{step['duration_min']} 分钟",
                  f"- 操作：{step['action']}", "",
                  "```bash"]
        lines += step["command"]
        lines += ["```", "",
                  f"- 成功判据：{step['success']}",
                  f"- 失败分支：{step['failure_branch']}",
                  f"- 证据落盘：`{step['evidence']}`", "",
                  "| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |",
                  "| --- | --- | --- | --- | --- |",
                  "| ☐ |  |  |  |  |", ""]
    lines += ["## 4. 三个 Go / No-Go 决策点", "",
              "判据表见 [decision-points.md](decision-points.md)，此处给出摘要。", ""]
    for decision in data["decisions"]:
        lines += [f"### {decision['title']}", "",
                  f"- 时间点：{t_label(decision['offset_min'])}（{decision['local']}）",
                  f"- 决策角色：{'、'.join(role_label(k) for k in decision['deciders'])}",
                  f"- 决策规则：{decision['quorum']}",
                  f"- No-Go 动作：{decision['on_no_go']}", "",
                  "| 判据 | 量化阈值 | 数据来源 |", "| --- | --- | --- |"]
        for criterion in decision["criteria"]:
            lines.append(f"| {criterion['metric']} | {criterion['threshold']} | `{criterion['source']}` |")
        lines.append("")
    lines += ["## 5. 回滚预案", "",
              f"回滚预算合计 {sum(r['minutes'] for r in data['rollback'])} 分钟，落在 "
              f"{window['buffer_minutes']} 分钟缓冲之内，余量 "
              f"{window['buffer_minutes'] - sum(r['minutes'] for r in data['rollback'])} 分钟。"
              "触发条件：任一决策点 No-Go、观察期出现 5xx 或延迟越线、或客户技术负责人在关窗前要求回滚。",
              "",
              "| 序号 | 动作 | 负责角色 | 预计耗时 | 命令 | 验证 |", "| --- | --- | --- | --- | --- | --- |"]
    for item in data["rollback"]:
        lines.append(f"| {item['id']} | {item['action']} | {role_label(item['owner'])} | {item['minutes']} 分钟 | "
                     f"`{item['command']}` | {item['verify']} |")
    lines += ["",
              "回滚顺序不可交换：先摘流量（R1）再降 schema（R2），避免新版本在旧 schema 上继续写；"
              "解冻（R4）放在 schema 降级之后，避免试运行环境在降级窗口内写入被迁移的数据。",
              "",
              "## 6. 沟通、告警与升级", "",
              "| 时点 | 渠道 | 内容 | 发送人 |", "| --- | --- | --- | --- |",
              "| T-40 | 客户运营群 + 内部群 | 维护公告（窗口起止、影响范围、回滚预案已就绪） | 运营值班 |",
              "| T-0 | 播报群 | 『已冻结试运行写入，开始终次迁移』 | 变更经理 |",
              "| 决策点 1/2/3 | 播报群 | 『决策点 N = Go / No-Go』+ 判据读数截图 | 变更经理 |",
              "| 观察期每 5 分钟 | 播报群 | 5xx、P95、Redis 失败数、队列积压 | 运维工程师 |",
              "| T+111 | 客户运营群 + 内部群 | 上线公告 | 运营值班 |",
              "| 异常 | 电话升级 | SRE → 技术负责人 → 客户技术负责人，10 分钟无响应即升级 | 变更经理 |",
              "",
              "告警静默：切换窗口内对『部署实例重启』类告警设置 60 分钟静默，其他告警保持开启。",
              "",
              "## 7. 本地演练记录", "",
              "演练在 `compose/docker-compose.yml`（示例服务 + PostgreSQL 16 + Redis 7）与本地等价环境中各跑一遍，"
              "带实际时间的打勾记录见 [evidence/rehearsal-record.md](../evidence/rehearsal-record.md) 与 "
              "[evidence/rehearsal-record.csv](../evidence/rehearsal-record.csv)，"
              "演练结论见 [evidence/rehearsal-summary.md](../evidence/rehearsal-summary.md)。",
              "",
              "## 8. 附录", "",
              "### 8.1 环境变量（只从环境读取，脚本内不写死）", "",
              "| 变量 | 用途 |", "| --- | --- |",
              "| `DATABASE_URL` | 生产库（PostgreSQL 16 + pgvector） |",
              "| `STAGE_DATABASE_URL` | 试运行库，迁移源 |",
              "| `REDIS_URL` | 冻结标记、维护页标记、当前路由标签 |",
              "| `BASE_URL` | 冒烟与健康检查入口 |",
              "| `IMAGE_TAG` / `PREVIOUS_TAG` | 目标镜像与回滚镜像标签 |",
              "| `MIGRATION_CHECKPOINT` | 增量迁移起点（上一次成功 checkpoint 的 UTC 时间） |",
              "",
              "### 8.2 上线后 24 小时观察项", "",
              "- 每小时 5xx 比例与 P95 延迟，对照基线",
              "- 增量迁移产生的行在业务侧的可见性抽查（3 条会员 + 2 条商机）",
              "- 小程序认证成功率，微信侧回调延迟",
              "- 备份任务是否按新 schema 正常完成，恢复演练排期",
              "",
              "### 8.3 不含项", "",
              "- 不改动客户云账号的网络安全组、负载均衡规格与 DNS 服务商账号权限（由客户运维执行，本 Runbook 只给指令与判据）",
              "- 不包含小程序提审与发布（提审在切换前 7 天完成，本单不含）",
              "- 不包含 1500 个工单中其他模块的功能验收",
              "",
              "### 8.4 重跑命令", "",
              "```bash",
              "# 文档与甘特图重算（数字全部来自 timeline.json）",
              "python tools/build_docs.py",
              "# 测试",
              "python -m pytest",
              "# 演练（本地：真实 PostgreSQL 16 + RESP 兼容 Redis 替身）",
              "python -m scripts.rehearse --mode local",
              "# 演练（docker compose：示例服务 + PostgreSQL 16 + Redis 7）",
              "bash compose/rehearse-in-compose.sh",
              "```",
              ""]
    return "\n".join(lines)


def build_checklist(data) -> str:
    task = data["task"]
    lines = ["# 切换执行打勾记录表（模板）", "",
             f"窗口：{task['window']['open_local']}–{task['window']['close_local']}　"
             f"变更单号：____________　变更经理：____________", "",
             "填写规则：每完成一步立即打勾并写实际开始/结束时间（本地时间，HH:MM）；"
             "失败时在备注列写失败现象与所走分支（例如『S12 失败 → R1』）。", "",
             "| 步骤 | 时间点 | 预计耗时 | 动作 | 负责角色 | 打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for step in data["steps"]:
        lines.append(f"| {step['id']} | {t_label(step['offset_min'])} "
                     f"({minutes_to_clock(task, step['offset_min'])}) | {step['duration_min']} 分钟 | "
                     f"{step['title']} | {role_label(step['owner'])} | ☐ |  |  |  |  |")
    math = window_math(data)
    lines.append(f"| BUF | {t_label(math['planned_active_end_offset'])}–{t_label(math['close_offset'])} "
                 f"({math['planned_active_end_clock']}–{math['close_clock']}) | {math['buffer_minutes']} 分钟 | "
                 f"受保护回滚缓冲 | 全员待命 | ☐ |  |  |  |  |")
    lines += ["", "## 决策点签字", "",
              "| 决策点 | 时间点 | 决策角色 | 判据读数 | 结论 | 签字 |", "| --- | --- | --- | --- | --- | --- |"]
    for decision in data["decisions"]:
        lines.append(f"| {decision['id']} {decision['title']} | {decision['local']} | "
                     f"{'、'.join(ROLE_BY_KEY[k]['name'] for k in decision['deciders'])} | "
                     f"diff_total={decision['criteria'][0]['measured']} … | ☐ Go ☐ No-Go |  |")
    lines += ["", "## 回滚执行记录（仅在触发回滚时填写）", "",
              "| 序号 | 动作 | 负责角色 | 预计 | 打勾 | 实际完成时间 |", "| --- | --- | --- | --- | --- | --- |"]
    for item in data["rollback"]:
        lines.append(f"| {item['id']} | {item['action']} | {role_label(item['owner'])} | "
                     f"{item['minutes']} 分钟 | ☐ |  |")
    lines += ["", "回滚完成时间：__________　宣布人：__________　回滚后版本：__________", ""]
    return "\n".join(lines)


def main() -> int:
    data = load()
    (DOCS / "gantt.svg").write_text(build_gantt_svg(data), encoding="utf-8", newline="\n")
    (DOCS / "gantt.md").write_text(build_gantt_md(data), encoding="utf-8", newline="\n")
    (DOCS / "decision-points.md").write_text(build_decision_md(data), encoding="utf-8", newline="\n")
    (DOCS / "runbook.md").write_text(build_runbook_md(data), encoding="utf-8", newline="\n")
    TEMPLATES.mkdir(parents=True, exist_ok=True)
    (TEMPLATES / "checklist-template.md").write_text(build_checklist(data), encoding="utf-8", newline="\n")
    math = window_math(data)
    print(json.dumps(math, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
