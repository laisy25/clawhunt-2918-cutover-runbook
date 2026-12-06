"""Production deploy step (T+45): pin the image tag and run alembic upgrade head.

Order matters: the schema migration runs before traffic moves, and the tag is only
recorded once alembic reports head, so a failed upgrade cannot be reported as deployed.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone


def alembic_upgrade(target: str = "head") -> tuple[int, str]:
    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", target],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image-tag", required=True)
    parser.add_argument("--previous-tag", default="prod-2026-11-prev")
    parser.add_argument("--state", default="evidence/deployed.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    record = {
        "image_tag": args.image_tag,
        "previous_tag": args.previous_tag,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "alembic": None,
        "status": "pending",
    }
    if args.dry_run:
        record["status"] = "dry-run"
    else:
        code, output = alembic_upgrade("head")
        record["alembic"] = {"exit_code": code, "tail": output.strip().splitlines()[-6:]}
        record["status"] = "deployed" if code == 0 else "failed"
    record["finished_at"] = datetime.now(timezone.utc).isoformat()

    os.makedirs(os.path.dirname(args.state) or ".", exist_ok=True)
    with open(args.state, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
    print(json.dumps(record, ensure_ascii=False))
    return 0 if record["status"] in ("deployed", "dry-run") else 1


if __name__ == "__main__":
    raise SystemExit(main())
