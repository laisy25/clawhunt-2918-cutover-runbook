"""Probe the freeze guard from both sides.

  python -m scripts.freeze_probe --role stage --expect frozen
  python -m scripts.freeze_probe --role prod  --expect writable

Exit code 0 only when the guard behaves as declared: the staged role must be refused with
423 while the cutover freeze is on, and the production role must keep accepting writes.
"""
import argparse
import json

from fastapi import HTTPException

from app.main import _guard_write


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=["stage", "prod"], default="stage")
    parser.add_argument("--expect", choices=["frozen", "writable"], required=True)
    args = parser.parse_args(argv)

    status, detail = "writable", None
    try:
        _guard_write(role=args.role)
    except HTTPException as exc:
        status, detail = ("frozen" if exc.status_code == 423 else "error"), exc.detail

    ok = status == args.expect
    payload = {"role": args.role, "expected": args.expect, "observed": status,
               "detail": detail, "ok": ok}
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
