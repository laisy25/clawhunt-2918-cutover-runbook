"""Close the window: record GO / ROLLBACK plus the route in force (S17)."""
import argparse
import json
from datetime import datetime, timezone

from app.switch_state import get_route


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--decision", choices=["GO", "ROLLBACK"], required=True)
    parser.add_argument("--out", default="evidence/close.json")
    args = parser.parse_args(argv)
    payload = {
        "decision": args.decision,
        "route_image_tag": get_route(),
        "closed_at": datetime.now(timezone.utc).isoformat(),
        "rollback_channel_open": False,
    }
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
