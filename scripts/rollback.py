"""Rollback drill: image tag back, schema down one revision, freeze off, health check.

Every action is idempotent so a partially executed rollback can simply be re-run.
Exit code 0 only when the service answers /healthz with the previous tag.
"""
import argparse
import json
import os
import subprocess
import sys
import time

import httpx

from app.switch_state import FREEZE, MAINTENANCE, ROUTE, set_flag, set_route


def _health(base_url: str, expect_tag: str | None) -> tuple[bool, dict]:
    try:
        r = httpx.get(f"{base_url}/healthz", timeout=10.0, trust_env=False)
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        ok = r.status_code == 200 and (expect_tag is None or body.get("image_tag") == expect_tag)
        return ok, {"http": r.status_code, **body}
    except Exception as exc:
        return False, {"error": str(exc)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--target-tag", required=True)
    parser.add_argument("--alembic-down", default="0001")
    parser.add_argument("--report", default="evidence/rollback.json")
    parser.add_argument("--skip-alembic", action="store_true")
    args = parser.parse_args(argv)

    steps = []

    def step(name, fn):
        started = time.time()
        try:
            ok, detail = fn()
        except Exception as exc:
            ok, detail = False, {"error": str(exc)}
        steps.append({"step": name, "ok": ok, "detail": detail,
                      "seconds": round(time.time() - started, 2)})
        print(f"  {'PASS' if ok else 'FAIL'}  {name}  {json.dumps(detail, ensure_ascii=False)[:160]}")
        return ok

    def downgrade():
        if args.skip_alembic:
            return True, {"skipped": True}
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "downgrade", args.alembic_down],
            capture_output=True, text=True, timeout=300,
        )
        return proc.returncode == 0, {"exit_code": proc.returncode,
                                      "tail": (proc.stdout + proc.stderr).strip().splitlines()[-4:]}

    def route_back():
        set_route(args.target_tag)
        return True, {"route": args.target_tag}

    def unfreeze():
        set_flag(MAINTENANCE, False)
        set_flag(FREEZE, False)
        return True, {"freeze": False, "maintenance": False}

    def health():
        ok, detail = _health(args.base_url, args.target_tag)
        return ok, detail

    # Order: stop writes -> schema -> traffic -> health. Two health attempts, 5s apart,
    # because the sample service needs a moment to reconnect after the schema rollback.
    step("1-maintenance-on", lambda: (set_flag(MAINTENANCE, True) or True, {"maintenance": True}))
    step("2-alembic-downgrade", downgrade)
    step("3-route-to-previous-tag", route_back)
    step("4-unfreeze", unfreeze)
    step("5-healthz", health)
    if not steps[-1]["ok"]:
        time.sleep(5)
        step("5b-healthz-retry", health)

    report = {"target_tag": args.target_tag, "steps": steps,
              "verdict": "PASS" if all(s["ok"] for s in steps) else "FAIL"}
    os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
    with open(args.report, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps({"verdict": report["verdict"]}, ensure_ascii=False))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
