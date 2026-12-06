"""Observation window: sample latency, 5xx, Redis failures and queue backlog.

  python -m scripts.observe --minutes 30 --interval 300 --base-url http://127.0.0.1:8000
  python -m scripts.observe --seconds 10 --interval 2      # rehearsal, time-compressed

The rehearsal uses --seconds so the 30-minute production window does not have to be waited
out; the report records both the production window and the wall-clock time actually spent.
"""
import argparse
import json
import os
import statistics
import time

import httpx

from app.switch_state import redis_client


def percentile(values, q):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return round(ordered[index], 1)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--seconds", type=float, default=None)
    parser.add_argument("--interval", type=float, default=300.0)
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--seed", default="evidence/seed.json")
    parser.add_argument("--json", default="evidence/observation.json")
    args = parser.parse_args(argv)

    with open(args.seed, encoding="utf-8") as handle:
        seed = json.load(handle)

    budget = args.seconds if args.seconds is not None else args.minutes * 60
    interval = min(args.interval, max(budget / 5, 0.5))
    deadline = time.time() + budget
    client = httpx.Client(base_url=args.base_url, timeout=10.0, trust_env=False)

    latencies, codes, redis_failures, samples = [], [], 0, 0
    first_error_at = None
    while time.time() < deadline:
        for path in ("/api/members/" + seed["member_id"], "/api/kb/search?q=招商", "/healthz"):
            started = time.perf_counter()
            try:
                response = client.get(path)
                latencies.append((time.perf_counter() - started) * 1000)
                codes.append(response.status_code)
                if response.status_code == 503 and first_error_at is None:
                    first_error_at = time.time()
                if path == "/healthz" and response.status_code == 200:
                    body = response.json()
                    if not body.get("checks", {}).get("redis"):
                        redis_failures += 1
            except Exception:
                codes.append(0)
        samples += 1
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        time.sleep(min(interval, remaining))
    client.close()

    try:
        backlog = int(redis_client().get("queue:pending") or 0)
    except Exception:
        backlog = 0

    five_xx = sum(1 for c in codes if 500 <= c < 600)
    total = len(codes) or 1
    payload = {
        "production_window_minutes": args.minutes,
        "wall_clock_seconds": round(budget, 1),
        "samples": samples,
        "requests": total,
        "p50_ms": percentile(latencies, 0.50),
        "p95_ms": percentile(latencies, 0.95),
        "five_xx": five_xx,
        "five_xx_pct": round(100.0 * five_xx / total, 3),
        "redis_failures": redis_failures,
        "queue_backlog": backlog,
        "first_error_at": first_error_at,
        "success_rate_pct": round(100.0 * (total - five_xx - sum(1 for c in codes if c == 0)) / total, 2),
    }
    payload["ok"] = (five_xx == 0 and payload["redis_failures"] == 0 and backlog == 0
                     and payload["p95_ms"] <= 1000 and payload["success_rate_pct"] >= 99.5)
    with open(args.json, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
