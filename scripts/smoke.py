"""Six smoke checks (T+65). Exit code 0 only when all six pass.

  1 login  2 member file  3 signup  4 lead transition  5 kb search  6 miniapp auth
"""
import argparse
import json
import os
import sys

import httpx

RESULTS = []


def record(name: str, ok: bool, detail: str, ms: float) -> None:
    RESULTS.append({"check": name, "ok": ok, "detail": detail, "ms": round(ms, 1)})


def run(base_url: str, seed: dict) -> list[dict]:
    RESULTS.clear()
    client = httpx.Client(base_url=base_url, timeout=10.0, trust_env=False)
    import time

    # 1. login
    t0 = time.perf_counter()
    r = client.post("/api/login", json={"username": "duty-operator", "password": "rehearsal-only"})
    record("1-login", r.status_code == 200 and "token" in r.json(), f"http {r.status_code}",
           (time.perf_counter() - t0) * 1000)

    # 2. member file (read the migrated row to prove the data arrived)
    t0 = time.perf_counter()
    r = client.get(f"/api/members/{seed['member_id']}")
    ok = r.status_code == 200 and r.json().get("display_name") == seed["member_name"]
    record("2-member-file", ok, f"http {r.status_code}", (time.perf_counter() - t0) * 1000)

    # 3. activity signup
    t0 = time.perf_counter()
    r = client.post(f"/api/activities/{seed['activity_id']}/signups", json={"member_id": seed["member_id"]})
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    ok = r.status_code in (201, 200) and body.get("status") in ("confirmed", "already-signed-up")
    record("3-signup", ok, f"http {r.status_code} status={body.get('status')}",
           (time.perf_counter() - t0) * 1000)

    # 4. lead stage transition
    t0 = time.perf_counter()
    r = client.post(f"/api/leads/{seed['lead_id']}/transition", json={"stage": "qualified"})
    ok = r.status_code == 200 and r.json().get("to") == "qualified"
    record("4-lead-flow", ok, f"http {r.status_code}", (time.perf_counter() - t0) * 1000)

    # 5. knowledge base search (Chinese substring; ILIKE with escaped wildcards)
    t0 = time.perf_counter()
    r = client.get("/api/kb/search", params={"q": "招商"})
    ok = r.status_code == 200 and r.json().get("count", 0) >= 1
    record("5-kb-search", ok, f"http {r.status_code} hits={r.json().get('count') if r.status_code == 200 else '-'}",
           (time.perf_counter() - t0) * 1000)

    # 6. miniprogram auth
    t0 = time.perf_counter()
    r = client.post("/api/miniapp/auth", json={"code": "wx-code-rehearsal-0001"})
    ok = r.status_code == 200 and bool(r.json().get("session"))
    record("6-miniapp-auth", ok, f"http {r.status_code}", (time.perf_counter() - t0) * 1000)

    client.close()
    return list(RESULTS)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--seed", default="evidence/seed.json")
    parser.add_argument("--json", default="evidence/smoke.json")
    args = parser.parse_args(argv)

    with open(args.seed, encoding="utf-8") as handle:
        seed = json.load(handle)
    rows = run(args.base_url, seed)
    os.makedirs(os.path.dirname(args.json) or ".", exist_ok=True)
    with open(args.json, "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"base_url": args.base_url, "checks": rows}, handle, ensure_ascii=False, indent=2)

    passed = sum(1 for row in rows if row["ok"])
    for row in rows:
        print(f"  {'PASS' if row['ok'] else 'FAIL'}  {row['check']:<15} {row['detail']} ({row['ms']} ms)")
    print(f"{passed}/{len(rows)} smoke checks passed")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
