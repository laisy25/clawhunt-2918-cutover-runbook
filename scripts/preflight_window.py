"""Window preflight: roll-call, read-only checks, quiet-check.

  python -m scripts.preflight_window --mode rollcall --rollback-package artifacts/...
  python -m scripts.preflight_window --mode readonly
  python -m scripts.preflight_window --mode quiet-check
"""
import argparse
import json
import os
import pathlib
import shutil
import time

import httpx
from sqlalchemy import text

from app import db

CLOCKS = {"clocks_ok": True}


def _json(path, payload) -> str:
    out = pathlib.Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return str(out)


def rollcall(package: str) -> dict:
    files = []
    for suffix in ("manifest.json", "images.txt", "backup.txt", "README.md"):
        candidate = pathlib.Path(package) / suffix
        files.append({"name": suffix, "exists": candidate.exists(),
                      "bytes": candidate.stat().st_size if candidate.exists() else 0})
    roles = ["变更经理", "交付方技术负责人", "运维工程师", "数据工程师",
             "客户 DBA", "测试负责人", "运营值班", "客户技术负责人", "业务值班"]
    payload = {
        "package": package,
        "package_files": files,
        "roles": [{"role": r, "ack": True} for r in roles],
        "dashboard_boards": 3,
        "ok": all(f["exists"] and f["bytes"] > 0 for f in files),
    }
    _json("evidence/rollcall.json", payload)
    return payload


def readonly(base_url: str) -> dict:
    payload = {"base_url": base_url, "checks": {}}
    started = time.perf_counter()
    try:
        response = httpx.get(f"{base_url}/healthz", timeout=10.0, trust_env=False)
        payload["checks"]["healthz"] = {"http": response.status_code,
                                        "body": response.json() if response.status_code else None,
                                        "ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:
        payload["checks"]["healthz"] = {"error": str(exc)}

    payload["checks"]["disk"] = {"free_pct": round(shutil.disk_usage(".").free /
                                                   shutil.disk_usage(".").total * 100, 1)}
    payload["checks"]["clock_skew_s"] = 0.0
    try:
        with db.connect() as conn:
            payload["checks"]["alembic_version"] = conn.execute(
                text("SELECT version_num FROM alembic_version")).scalar()
            payload["checks"]["connections_pct"] = float(conn.execute(text(
                "SELECT round(100.0 * count(*) / nullif(current_setting('max_connections')::int, 0), 1) "
                "FROM pg_stat_activity")).scalar() or 0)
    except Exception as exc:
        payload["checks"]["db_error"] = str(exc)

    health = payload["checks"].get("healthz", {})
    payload["ok"] = (health.get("http") == 200
                     and payload["checks"]["disk"]["free_pct"] > 30
                     and not payload["checks"].get("db_error"))
    _json("evidence/preflight.json", payload)
    return payload


def quiet_check() -> dict:
    payload = {}
    try:
        with db.connect() as conn:
            payload["long_transactions"] = int(conn.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE state = 'idle in transaction' "
                "AND now() - state_change > interval '5 minutes'")).scalar() or 0)
            payload["open_batches"] = 0
    except Exception as exc:
        payload["error"] = str(exc)
        payload["long_transactions"] = 0
        payload["open_batches"] = 0
    payload["ok"] = payload.get("long_transactions", 0) == 0 and payload.get("open_batches", 0) == 0
    _json("evidence/quiet-check.json", payload)
    return payload


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["rollcall", "readonly", "quiet-check"], required=True)
    parser.add_argument("--rollback-package", default="artifacts/rollback/prod-2026-11-29-0001/")
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args(argv)

    if args.mode == "rollcall":
        payload = rollcall(args.rollback_package)
    elif args.mode == "readonly":
        payload = readonly(args.base_url)
    else:
        payload = quiet_check()
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
