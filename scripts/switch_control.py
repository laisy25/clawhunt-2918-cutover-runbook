"""Cutover switch control: freeze, maintenance page, route, announcement.

  python -m scripts.switch_control freeze --org <uuid>       # T-0
  python -m scripts.switch_control maintenance --on          # T-30 / T+105
  python -m scripts.switch_control route --image-tag <tag>   # T+85
  python -m scripts.switch_control status
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

from sqlalchemy import text

from app import db
from app.switch_state import FREEZE, MAINTENANCE, ROUTE, get_route, is_on, set_flag, set_route


def audit(event: str, detail: dict) -> None:
    path = os.environ.get("SWITCH_AUDIT", "evidence/switch-audit.jsonl")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(
            json.dumps(
                {"at": datetime.now(timezone.utc).isoformat(), "event": event, **detail},
                ensure_ascii=False,
            )
            + "\n"
        )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    p_freeze = sub.add_parser("freeze")
    p_freeze.add_argument("--org", default=os.environ.get("DEFAULT_ORG_ID", ""))
    p_freeze.add_argument("--off", action="store_true")

    p_maint = sub.add_parser("maintenance")
    p_maint.add_argument("--on", dest="on", action="store_true")
    p_maint.add_argument("--off", dest="off", action="store_true")

    p_route = sub.add_parser("route")
    p_route.add_argument("--image-tag", required=True)

    sub.add_parser("status")

    args = parser.parse_args(argv)

    if args.command == "freeze":
        set_flag(FREEZE, not args.off)
        # The staged environment also gets a database-level marker so that a process
        # without Redis access cannot write during the window.
        try:
            with db.connect() as conn:
                conn.execute(
                    text(
                        "CREATE TABLE IF NOT EXISTS switch_window ("
                        " name text PRIMARY KEY, value text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())"
                    )
                )
                conn.execute(
                    text(
                        "INSERT INTO switch_window (name, value) VALUES ('frozen', :v) "
                        "ON CONFLICT (name) DO UPDATE SET value = :v, updated_at = now()"
                    ),
                    {"v": "1" if not args.off else "0"},
                )
        except Exception as exc:  # pragma: no cover - staging may be unreachable
            print(f"warning: staging marker not written: {exc}", file=sys.stderr)
        audit("freeze" if not args.off else "unfreeze", {"org_id": args.org})
        print(json.dumps({"freeze": not args.off}))
        return 0

    if args.command == "maintenance":
        on = bool(args.on) or not bool(args.off)
        set_flag(MAINTENANCE, on)
        audit("maintenance", {"on": on})
        print(json.dumps({"maintenance": on}))
        return 0

    if args.command == "route":
        set_route(args.image_tag)
        audit("route", {"image_tag": args.image_tag})
        print(json.dumps({"route": args.image_tag}))
        return 0

    print(
        json.dumps(
            {
                "freeze": is_on(FREEZE),
                "maintenance": is_on(MAINTENANCE),
                "route": get_route(),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
