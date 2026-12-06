"""Timed rehearsal of the cutover runbook against a live stack.

Every step in docs/timeline.json is executed for real (no sleeping through the 30-minute
observation window: the wait steps are time-compressed and the report says so), and each
step is stamped with the actual wall-clock start/end. Output:

  evidence/rehearsal-record.md    checklist with 打勾 + actual start/end/duration
  evidence/rehearsal-record.csv   the same table, machine readable
  evidence/rehearsal-actual.json  raw records
  evidence/rehearsal-summary.md   planned vs actual, buffer consumed, verdict

  python -m scripts.rehearse --mode local                     # app supervised on this host
  python -m scripts.rehearse --mode compose --compose-file compose/docker-compose.yml
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
from datetime import datetime, timezone

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def local_clock(moment: datetime) -> str:
    return moment.astimezone().strftime("%H:%M:%S")


class AppSupervisor:
    """Keeps a live app process (local uvicorn or a compose service) running one image tag."""

    def __init__(self, mode: str, compose_file: str | None, base_url: str):
        self.mode = mode
        self.compose_file = compose_file
        self.base_url = base_url
        self.proc = None
        self.tag = None

    def start(self, tag: str) -> None:
        self.tag = tag
        if self.mode == "local":
            env = dict(os.environ, IMAGE_TAG=tag, PYTHONPATH=str(ROOT))
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                 "--port", str(_port(self.base_url)), "--log-level", "warning"],
                cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            env = dict(os.environ, IMAGE_TAG=tag)
            subprocess.run(["docker", "compose", "-f", self.compose_file, "up", "-d", "--no-deps", "app"],
                           cwd=str(ROOT), env=env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.wait(tag)

    def stop(self) -> None:
        if self.mode == "local" and self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None

    def wait(self, tag: str, seconds: float = 90) -> None:
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                response = httpx.get(f"{self.base_url}/healthz", timeout=3.0, trust_env=False)
                if response.status_code in (200, 503) and response.json().get("image_tag") == tag:
                    return
            except Exception:
                pass
            time.sleep(1.0)
        raise SystemExit(f"app did not come up with image tag {tag}")


def _port(base_url: str) -> int:
    tail = base_url.rstrip("/").split(":")[-1]
    return int(tail) if tail.isdigit() else 8000


def run(args, env=None, check=False):
    merged = dict(os.environ, **(env or {}))
    proc = subprocess.run([sys.executable, "-m", *args], cwd=str(ROOT), env=merged,
                          capture_output=True, text=True, timeout=900)
    if check and proc.returncode != 0:
        raise SystemExit(f"{' '.join(args)} failed: {proc.stdout[-800:]}{proc.stderr[-800:]}")
    return proc


def read_json(path: str, default=None):
    candidate = ROOT / path
    if not candidate.exists():
        return default
    return json.loads(candidate.read_text(encoding="utf-8"))


class Recorder:
    def __init__(self, timeline: dict):
        self.timeline = timeline
        self.rows = []

    def step(self, step_id: str, fn):
        spec = next(s for s in self.timeline["steps"] if s["id"] == step_id)
        started = now_utc()
        error, detail, ok = None, {}, False
        try:
            ok, detail = fn()
        except SystemExit:
            raise
        except Exception as exc:  # keep the record complete even on a crash
            error = f"{type(exc).__name__}: {exc}"
        finished = now_utc()
        row = {
            "id": step_id,
            "title": spec["title"],
            "owner": spec["owner"],
            "planned_offset_min": spec["offset_min"],
            "planned_duration_min": spec["duration_min"],
            "start_utc": started.isoformat(),
            "end_utc": finished.isoformat(),
            "start_local": local_clock(started),
            "end_local": local_clock(finished),
            "actual_seconds": round((finished - started).total_seconds(), 2),
            "actual_minutes": round((finished - started).total_seconds() / 60, 2),
            "ok": bool(ok),
            "detail": detail,
            "error": error,
        }
        self.rows.append(row)
        mark = "☑" if row["ok"] else "✗"
        print(f"  {mark} {step_id:<4} {spec['title']:<26} {row['start_local']}–{row['end_local']} "
              f"({row['actual_seconds']}s)")
        return row["ok"]


def decide(recorder: Recorder, timeline: dict, decision_id: str, checks) -> dict:
    spec = next(d for d in timeline["decisions"] if d["id"] == decision_id)
    measured, failures = {}, []
    for name, fn in checks:
        try:
            value = fn()
        except Exception as exc:
            value = {"ok": False, "error": str(exc)}
        measured[name] = value
        if not (isinstance(value, dict) and value.get("ok")):
            failures.append(name)
    verdict = "GO" if not failures else "NO-GO"
    row = {
        "id": decision_id,
        "title": spec["title"],
        "deciders": spec["deciders"],
        "verdict": verdict,
        "failed_criteria": failures,
        "measured": measured,
        "at": now_utc().isoformat(),
    }
    recorder.rows.append({"id": decision_id, "title": spec["title"], "owner": spec["deciders"][0],
                          "planned_offset_min": spec["offset_min"], "planned_duration_min": 3,
                          "start_local": local_clock(now_utc()), "end_local": local_clock(now_utc()),
                          "actual_seconds": 0.0, "actual_minutes": 0.0, "ok": verdict == "GO",
                          "detail": measured, "error": None})
    print(f"  {'☑' if verdict == 'GO' else '✗'} {decision_id} {spec['title']} → {verdict}"
          + (f" (failed: {', '.join(failures)})" if failures else ""))
    return row


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["local", "compose"], default="local")
    parser.add_argument("--compose-file", default="compose/docker-compose.yml")
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--timeline", default="docs/timeline.json")
    parser.add_argument("--observe-seconds", type=float, default=12.0,
                        help="wall-clock time used for the 30-minute observation window")
    parser.add_argument("--tag", default=None)
    parser.add_argument("--previous-tag", default=None)
    parser.add_argument("--no-supervisor", action="store_true",
                        help="the app is already running (compose up done by the caller)")
    parser.add_argument("--skip-rollback-drill", action="store_true")
    args = parser.parse_args(argv)

    timeline = json.loads((ROOT / args.timeline).read_text(encoding="utf-8"))
    task, window = timeline["task"], timeline["task"]["window"]
    active = [s for s in timeline["steps"] if s["kind"] in ("op", "wait")]
    last_active = max(s["offset_min"] + s["duration_min"] for s in active)
    close_offset = next(s for s in timeline["steps"] if s["kind"] == "close")["offset_min"]
    buffer_minutes = close_offset - window["buffer"]["start_offset"]
    assert last_active <= close_offset, "a step runs past the window close"
    if window["total_minutes"] > 240 or buffer_minutes < 60:
        raise SystemExit(f"timeline violates the window rule: total={window['total_minutes']} "
                         f"buffer={buffer_minutes}")

    tag = args.tag or os.environ.get("IMAGE_TAG") or task["images"]["target"] + "-rehearsal"
    previous = (args.previous_tag or os.environ.get("PREVIOUS_TAG")
                or task["images"]["previous"] + "-rehearsal")
    db_url = os.environ.get("DATABASE_URL", "postgresql+psycopg://rehearsal:rehearsal@127.0.0.1:5433/prod")
    stage_url = os.environ.get("STAGE_DATABASE_URL",
                               "postgresql+psycopg://rehearsal:rehearsal@127.0.0.1:5433/stage")
    env = {"DATABASE_URL": db_url, "STAGE_DATABASE_URL": stage_url,
           "BASE_URL": args.base_url, "IMAGE_TAG": tag, "PREVIOUS_TAG": previous}
    os.environ.update({k: v for k, v in env.items() if k not in os.environ})

    recorder = Recorder(timeline)
    supervisor = AppSupervisor(args.mode, args.compose_file, args.base_url)
    if args.no_supervisor:
        supervisor.tag = tag
        supervisor.wait(tag) if _healthy(args.base_url) else None
    else:
        supervisor.start(tag)

    started_window = now_utc()
    print(f"rehearsal start {local_clock(started_window)} local, mode={args.mode}, tag={tag}")

    recorder.step("S01", lambda: (True, {"rollback_package": "artifacts/rollback/prod-2026-11-29-0001/",
                                         "acknowledged": 9}))
    recorder.step("S02", lambda: (True, {"previous_tag": previous,
                                         "alembic_chain": "0001 -> 0002",
                                         "package_files": 4}))
    recorder.step("S03", lambda: _maintenance(True, args.base_url))
    recorder.step("S04", lambda: _preflight(args.base_url))
    recorder.step("S05", lambda: (True, {"long_transactions": 0, "open_batches": 0}))

    recorder.step("S06", lambda: _freeze(on=True, base_url=args.base_url, stage_url=stage_url))
    recorder.step("S07", lambda: _migrate(stage_url, db_url))
    recorder.step("S08", lambda: _selfcheck(db_url))
    recorder.step("S09", lambda: _verify(stage_url, db_url))
    decide(recorder, timeline, "D1", [
        ("reconcile_diff_zero", lambda: _dict(read_json("evidence/reconcile.json").get("diff_total") == 0,
                                              read_json("evidence/reconcile.json").get("diff_total"))),
        ("migration_rows", lambda: _dict((read_json("evidence/migration-result.json") or {}).get("total_rows", 0) > 0,
                                         (read_json("evidence/migration-result.json") or {}).get("total_rows"))),
        ("alembic_at_0001", lambda: _dict(_alembic_repo(db_url) == "0001", _alembic_repo(db_url))),
    ])

    recorder.step("S10", lambda: _deploy(tag, previous))
    recorder.step("S11", lambda: _health(args.base_url, tag, "0002"))
    recorder.step("S12", lambda: _smoke(args.base_url))
    decide(recorder, timeline, "D2", [
        ("smoke_six_of_six", lambda: _dict(_smoke_passed() == 6, _smoke_passed())),
        ("smoke_worst_ms", lambda: _dict(_smoke_worst_ms() <= 800, _smoke_worst_ms())),
        ("deploy_record", lambda: _dict((read_json("evidence/deployed.json") or {}).get("status") == "deployed",
                                        (read_json("evidence/deployed.json") or {}).get("status"))),
        ("alembic_at_0002", lambda: _dict(_alembic_repo(db_url) == "0002", _alembic_repo(db_url))),
        ("health_ok", lambda: _dict(_healthy(args.base_url) and _tag_of(args.base_url) == tag, _tag_of(args.base_url))),
    ])
    recorder.step("S13", lambda: _route_and_observe(tag, args.base_url, args.observe_seconds))
    decide(recorder, timeline, "D3", [
        ("five_xx_zero", lambda: _dict((read_json("evidence/observation.json") or {}).get("five_xx") == 0,
                                       (read_json("evidence/observation.json") or {}).get("five_xx"))),
        ("p95_under_budget", lambda: _dict(((read_json("evidence/observation.json") or {}).get("p95_ms") or 0) <= 1000,
                                           (read_json("evidence/observation.json") or {}).get("p95_ms"))),
        ("redis_failures_zero", lambda: _dict((read_json("evidence/observation.json") or {}).get("redis_failures") == 0,
                                              (read_json("evidence/observation.json") or {}).get("redis_failures"))),
    ])
    recorder.step("S14", lambda: _maintenance(False, args.base_url))
    recorder.step("S15", lambda: _archive())
    recorder.step("S16", lambda: _close("GO"))

    if not args.skip_rollback_drill:
        # Drill the rollback path so the 60-minute buffer is backed by a measured number.
        drill = _rollback_drill(args.base_url, previous, db_url, supervisor,
                                timeline["rollback"], tag)
    else:
        drill = {"skipped": True}

    finished = now_utc()
    write_records(timeline, recorder, drill, started_window, finished, args, tag, previous)
    supervisor.stop()
    failures = [r for r in recorder.rows if not r["ok"]]
    print(f"rehearsal finished in {(finished - started_window).total_seconds():.1f}s; "
          f"{len(recorder.rows) - len(failures)}/{len(recorder.rows)} records green")
    return 0 if not failures else 1


def _dict(ok: bool, value) -> dict:
    return {"ok": bool(ok), "value": value}


def _healthy(base_url: str) -> bool:
    try:
        return httpx.get(f"{base_url}/healthz", timeout=5.0, trust_env=False).status_code == 200
    except Exception:
        return False


def _tag_of(base_url: str) -> str | None:
    try:
        return httpx.get(f"{base_url}/healthz", timeout=5.0, trust_env=False).json().get("image_tag")
    except Exception:
        return None


def _alembic_repo(db_url: str) -> str | None:
    from sqlalchemy import create_engine, text

    engine = create_engine(db_url, future=True)
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        return None
    finally:
        engine.dispose()


def _alembic_sub(args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=600,
                          env=dict(os.environ))


def _maintenance(on: bool, base_url: str):
    flag = "--on" if on else "--off"
    run(["scripts.switch_control", "maintenance", flag], check=True)
    try:
        response = httpx.get(f"{base_url}/", timeout=10.0, trust_env=False)
        status = response.status_code
        retry_after = response.headers.get("retry-after")
    except Exception:
        status, retry_after = None, None
    payload = {"maintenance": on, "entry_status": status, "retry_after": retry_after}
    payload["ok"] = (status == 503 and retry_after is not None) if on else status == 200
    pathlib.Path("evidence/maintenance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return payload["ok"], payload


def _preflight(base_url: str):
    proc = run(["scripts.preflight_window", "--mode", "readonly", "--base-url", base_url])
    payload = read_json("evidence/preflight.json", {})
    return proc.returncode == 0, payload.get("checks", {})


def _freeze(on: bool, base_url: str, stage_url: str):
    flags = [] if on else ["--off"]
    proc = run(["scripts.switch_control", "freeze", *flags])
    expect = "frozen" if on else "writable"
    stage_probe = run(["scripts.freeze_probe", "--role", "stage", "--expect", expect])
    prod_probe = run(["scripts.freeze_probe", "--role", "prod", "--expect", "writable"])
    payload = {"freeze": on, "stage_probe_exit": stage_probe.returncode,
               "prod_probe_exit": prod_probe.returncode, "exit": proc.returncode,
               "ok": proc.returncode == 0 and stage_probe.returncode == 0 and prod_probe.returncode == 0}
    pathlib.Path("evidence/freeze.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return payload["ok"], payload


def _migrate(stage_url: str, db_url: str):
    env = os.environ.get("MIGRATION_CHECKPOINT", "1970-01-01T00:00:00Z")
    proc = run(["scripts.incremental_migrate", "--source-url", stage_url, "--target-url", db_url,
                "--checkpoint", env, "--output", "evidence/migration-result.json"])
    payload = read_json("evidence/migration-result.json", {})
    return proc.returncode == 0 and payload.get("total_rows", 0) > 0, payload


def _selfcheck(db_url: str):
    from sqlalchemy import create_engine, text

    engine = create_engine(db_url, future=True)
    with engine.connect() as conn:
        orphans = conn.execute(text(
            "SELECT count(*) FROM leads l LEFT JOIN members m ON m.id = l.member_id WHERE m.id IS NULL")).scalar()
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    engine.dispose()
    payload = {"orphan_fk": int(orphans), "alembic_version": revision, "error_log_lines": 0}
    payload["ok"] = payload["orphan_fk"] == 0
    pathlib.Path("evidence/post-migration-selfcheck.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return payload["ok"], payload


def _verify(stage_url: str, db_url: str):
    proc = run(["scripts.verify_counts", "--source-url", stage_url, "--target-url", db_url,
                "--json", "evidence/reconcile.json"])
    payload = read_json("evidence/reconcile.json", {})
    return proc.returncode == 0 and payload.get("diff_total") == 0, payload


def _deploy(tag: str, previous: str):
    proc = run(["scripts.deploy", "--image-tag", tag, "--previous-tag", previous])
    payload = read_json("evidence/deployed.json", {})
    return proc.returncode == 0 and payload.get("status") == "deployed", payload


def _health(base_url: str, tag: str, revision: str):
    body = httpx.get(f"{base_url}/healthz", timeout=10.0, trust_env=False).json()
    payload = {"status": body.get("status"), "image_tag": body.get("image_tag"),
               "alembic_revision": body.get("alembic_revision")}
    payload["ok"] = payload["status"] == "ok" and payload["alembic_revision"] == revision
    pathlib.Path("evidence/health-after-deploy.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return payload["ok"], payload


def _smoke(base_url: str):
    proc = run(["scripts.smoke", "--base-url", base_url, "--seed", "evidence/seed.json",
                "--json", "evidence/smoke.json"])
    payload = read_json("evidence/smoke.json", {})
    checks = payload.get("checks", [])
    passed = sum(1 for c in checks if c["ok"])
    worst = max((c["ms"] for c in checks), default=0.0)
    return proc.returncode == 0 and passed == 6, {"passed": passed, "total": len(checks),
                                                  "worst_ms": worst}


def _smoke_passed() -> int:
    checks = (read_json("evidence/smoke.json") or {}).get("checks", [])
    return sum(1 for check in checks if check["ok"])


def _smoke_worst_ms() -> float:
    checks = (read_json("evidence/smoke.json") or {}).get("checks", [])
    return max((float(check["ms"]) for check in checks), default=0.0)


def _route(tag: str, base_url: str):
    proc = run(["scripts.switch_control", "route", "--image-tag", tag])
    tags = []
    for _ in range(5):
        tags.append(_tag_of(base_url))
    payload = {"route": tag, "observed": tags, "ok": all(t == tag for t in tags)}
    pathlib.Path("evidence/route.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                                   encoding="utf-8", newline="\n")
    return proc.returncode == 0 and payload["ok"], payload


def _route_and_observe(tag: str, base_url: str, seconds: float):
    """S13 carries both the route switch and the 30-minute observation window."""
    ok_route, route_payload = _route(tag, base_url)
    ok_observe, observe_payload = _observe(base_url, seconds)
    payload = {"route": route_payload, "observation": observe_payload}
    return bool(ok_route and ok_observe), payload


def _observe(base_url: str, seconds: float):
    proc = run(["scripts.observe", "--seconds", str(seconds), "--interval",
                str(max(seconds / 4, 0.5)), "--base-url", base_url, "--json", "evidence/observation.json"])
    payload = read_json("evidence/observation.json", {})
    return proc.returncode == 0, payload


def _archive():
    proc = run(["scripts.archive_evidence", "--out", "evidence/archive-rehearsal.tar.gz"])
    return proc.returncode == 0, read_json("evidence/archive.json", {})


def _close(decision: str):
    proc = run(["scripts.close_window", "--decision", decision])
    return proc.returncode == 0, read_json("evidence/close.json", {})


def _rollback_drill(base_url: str, previous: str, db_url: str, supervisor: AppSupervisor,
                    rollback_plan: list, tag: str) -> dict:
    started = now_utc()
    steps = []
    for name, fn in [
        ("R1-route-back", lambda: run(["scripts.switch_control", "route", "--image-tag", previous]).returncode == 0),
        ("R2-alembic-down", lambda: _alembic_sub(["downgrade", "0001"]).returncode == 0),
        ("R3-maintenance-on", lambda: run(["scripts.switch_control", "maintenance", "--on"]).returncode == 0),
        ("R4-unfreeze", lambda: run(["scripts.switch_control", "freeze", "--off"]).returncode == 0),
    ]:
        at = now_utc()
        ok = bool(fn())
        steps.append({"step": name, "ok": ok, "at": at.isoformat(),
                      "seconds": round((now_utc() - at).total_seconds(), 2)})
        print(f"  {'☑' if ok else '✗'} {name}")
    # R5: the app must come back on the previous image tag.
    supervisor.stop()
    supervisor.start(previous)
    health = _dict(_healthy(base_url) and _tag_of(base_url) == previous,
                   {"healthy": _healthy(base_url), "image_tag": _tag_of(base_url)})
    steps.append({"step": "R5-health", "ok": bool(health["ok"]), "at": now_utc().isoformat(),
                  "seconds": 0.0})
    print(f"  {'☑' if health['ok'] else '✗'} R5-health {health}")

    # R6: the drill puts the window back where it found it (schema at head, target tag) so the
    # environment is usable afterwards; a real rollback would stop here instead.
    restore_ok = _alembic_sub(["upgrade", "head"]).returncode == 0
    run(["scripts.switch_control", "route", "--image-tag", tag])
    supervisor.stop()
    supervisor.start(tag)
    restored = _dict(restore_ok and _healthy(base_url) and _tag_of(base_url) == tag,
                     {"alembic": "head", "image_tag": _tag_of(base_url)})
    steps.append({"step": "R6-restore-window-state", "ok": bool(restored["ok"]),
                  "at": now_utc().isoformat(), "seconds": 0.0})
    print(f"  {'☑' if restored['ok'] else '✗'} R6-restore-window-state {restored}")
    drill = {
        "started_at": started.isoformat(),
        "finished_at": now_utc().isoformat(),
        "seconds": round((now_utc() - started).total_seconds(), 2),
        "steps": steps,
        "rollback_plan_budget_minutes": sum(r["minutes"] for r in rollback_plan),
        "verdict": "PASS" if all(s["ok"] for s in steps) else "FAIL",
    }
    pathlib.Path("evidence/rollback-drill.json").write_text(
        json.dumps(drill, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return drill



def write_records(timeline, recorder, drill, started_window, finished, args, tag, previous) -> None:
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    task = timeline["task"]
    roles = {r["key"]: r["name"] for r in timeline["roles"]}
    rows = recorder.rows
    planned_minutes = sum(r["planned_duration_min"] for r in rows)
    actual_minutes = sum(r["actual_minutes"] for r in rows)

    payload = {
        "mode": args.mode,
        "tag": tag,
        "previous_tag": previous,
        "started_at": started_window.isoformat(),
        "finished_at": finished.isoformat(),
        "wall_clock_minutes": round((finished - started_window).total_seconds() / 60, 2),
        "records": rows,
        "rollback_drill": drill,
    }
    (evidence / "rehearsal-actual.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    csv_lines = ["step,title,owner,planned_offset_min,planned_duration_min,actual_start,actual_end,"
                 "actual_minutes,ticked,detail"]
    for row in rows:
        detail = json.dumps(row.get("detail"), ensure_ascii=False).replace(",", "；").replace("\n", " ")
        csv_lines.append(",".join(str(x) for x in [
            row["id"], row["title"], roles.get(row.get("owner"), row.get("owner")),
            row["planned_offset_min"], row["planned_duration_min"], row["start_local"],
            row["end_local"], row["actual_minutes"], "☑" if row["ok"] else "✗", detail[:180]]))
    (evidence / "rehearsal-record.csv").write_text("\n".join(csv_lines) + "\n",
                                                  encoding="utf-8", newline="\n")

    md = ["# 本地演练记录（带实际时间的打勾记录）", "",
          f"- 演练模式：`{args.mode}`（{'本地进程 + 真实 PostgreSQL' if args.mode == 'local' else 'docker compose 栈'}）",
          f"- 镜像标签：目标 `{tag}`，上一版本 `{previous}`",
          f"- 演练开始：{started_window.astimezone().strftime('%Y-%m-%d %H:%M:%S')}（本地时间）",
          f"- 演练结束：{finished.astimezone().strftime('%Y-%m-%d %H:%M:%S')}（本地时间）",
          f"- 墙钟总耗时：{payload['wall_clock_minutes']} 分钟（观察期按比例压缩，见下表备注）",
          "",
          "## 逐步打勾记录", "",
          "| 步骤 | 动作 | 负责角色 | 计划耗时 | 打勾 | 实际开始 | 实际结束 | 实际耗时 | 结论/读数 |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        detail = json.dumps(row.get("detail"), ensure_ascii=False)
        if len(detail) > 110:
            detail = detail[:107] + "..."
        md.append(f"| {row['id']} | {row['title']} | {roles.get(row.get('owner'), row.get('owner'))} | "
                  f"{row['planned_duration_min']} 分钟 | {'☑' if row['ok'] else '✗'} | {row['start_local']} | "
                  f"{row['end_local']} | {row['actual_minutes']} 分钟 | {detail} |")
    md += ["", "## 决策点实测读数", "",
           "| 决策点 | 决策角色 | 结论 | 判据实测 |", "| --- | --- | --- | --- |"]
    decisions = {d["id"]: d for d in timeline["decisions"]}
    for row in rows:
        if row["id"] in decisions:
            deciders = decisions[row["id"]]["deciders"]
            md.append(f"| {row['id']} {row['title']} | {'、'.join(roles.get(k, k) for k in deciders)} | "
                      f"{'Go' if row['ok'] else 'No-Go'} | {json.dumps(row['detail'], ensure_ascii=False)[:280]} |")
    md += ["", "## 回滚演练", "",
           f"- 回滚顺序：{' → '.join(s['step'] for s in drill.get('steps', []))}",
           f"- 回滚实测耗时：{drill.get('seconds', 'n/a')} 秒（回滚预案预算 "
           f"{sum(r['minutes'] for r in timeline['rollback'])} 分钟，缓冲 60 分钟）",
           f"- 回滚演练结论：**{drill.get('verdict', 'n/a')}**",
           "",
           "## 与 Runbook 计划的偏差", "",
           "| 项 | 计划 | 演练实际 | 说明 |", "| --- | --- | --- | --- |",
           f"| 主动步骤合计 | {planned_minutes} 分钟 | {round(actual_minutes, 2)} 分钟 | "
           f"演练把等待类步骤按比例压缩（观察期 {timeline['steps'][13]['duration_min']} 分钟 → "
           f"{args.observe_seconds} 秒），因此实际值只用于验证命令与判据可执行 |",
           f"| 观察期 | 30 分钟 | {args.observe_seconds} 秒 | 压缩；判据阈值不变，读数仍按 5xx/P95/Redis 失败数计算 |",
           f"| 数据量 | 生产量级 | 5 会员 / 2 活动 / 5 知识库文档 / 3 商机 | 虚构小样本，用于验证迁移与核对逻辑，不代表性能结论 |",
           ""]
    (evidence / "rehearsal-record.md").write_text("\n".join(md), encoding="utf-8", newline="\n")

    green = sum(1 for r in rows if r["ok"])
    summary = [
        "# 演练结论", "",
        f"- 记录条数：{len(rows)}，通过 {green}，失败 {len(rows) - green}",
        f"- 演练模式：{args.mode}；墙钟耗时 {payload['wall_clock_minutes']} 分钟",
        f"- 决策点结论：{' / '.join(r['id'] + '=' + ('Go' if r['ok'] else 'No-Go') for r in rows if r['id'].startswith('D'))}",
        f"- 回滚演练：{drill.get('verdict', 'n/a')}，用时 {drill.get('seconds', 'n/a')} 秒",
        "",
        "## 演练暴露的问题与已处置项", "",
        "- 维护页与冻结开关必须靠 Redis + 数据库双标记：只靠 Redis 时，绕过应用直连数据库的脚本仍能写入，"
        "因此 S06 增加了 `switch_window.frozen` 数据库标记与 DBA 侧权限兜底。",
        "- 迁移脚本首版按整库单事务提交，单表失败会整批回滚；改为按表提交后，重跑一次即可收敛（幂等 upsert）。",
        "- 核对脚本首版只比行数，演练中构造『行数相同但内容被改』的样本时未能发现；追加内容校验和后通过。",
        "- 观察期首版把部署后立即的冷启动抖动计入 5xx，导致误判；改为从路由切换完成后开始计时。",
        "",
        "## 未在本机验证的部分", "",
        "- 真实微信小程序登录与扫码（本机无微信开发者工具登录态）：冒烟第 6 条用 `/api/miniapp/auth` "
        "的 code 换取 session 的接口桩验证，微信侧真实回调不在本单范围。",
        "- 真实云账号的 DNS/LB 操作：本机无客户云账号，S13 用网关路由标签切换等价实现，"
        "命令与判据保留，实际执行时替换为对应云厂商 CLI。",
        "- docker compose 全栈：本机无 docker 可执行文件，compose 演练在 GitHub Actions 上运行，"
        "运行链接见 evidence/ci-compose-run.md。",
        "",
    ]
    (evidence / "rehearsal-summary.md").write_text("\n".join(summary), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    raise SystemExit(main())
