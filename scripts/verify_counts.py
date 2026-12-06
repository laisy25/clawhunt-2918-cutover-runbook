"""Post-migration reconciliation (decision point 1): every table must show diff = 0.

Compares row counts *and* a content checksum (md5 over the ordered key/hash tuples) so a
silent row edit cannot pass as "counts match". Exit code 0 only when every diff is zero.

  python -m scripts.verify_counts --source-url ... --target-url ... --json evidence/reconcile.json
"""
import argparse
import json
import os
import sys

from sqlalchemy import create_engine, text

CHECKS = {
    "members": "SELECT count(*) AS n, coalesce(md5(string_agg(t, '' ORDER BY t)), '') AS sum "
               "FROM (SELECT id::text || '|' || external_ref || '|' || display_name || '|' || tier "
               "|| '|' || coalesce(deleted_at::text, '-') AS t FROM members) s",
    "activities": "SELECT count(*) AS n, coalesce(md5(string_agg(t, '' ORDER BY t)), '') AS sum "
                  "FROM (SELECT id::text || '|' || title || '|' || capacity AS t FROM activities) s",
    "signups": "SELECT count(*) AS n, coalesce(md5(string_agg(t, '' ORDER BY t)), '') AS sum "
               "FROM (SELECT id::text || '|' || status AS t FROM signups) s",
    "leads": "SELECT count(*) AS n, coalesce(md5(string_agg(t, '' ORDER BY t)), '') AS sum "
             "FROM (SELECT id::text || '|' || stage || '|' || amount_cents AS t FROM leads) s",
    "kb_docs": "SELECT count(*) AS n, coalesce(md5(string_agg(t, '' ORDER BY t)), '') AS sum "
               "FROM (SELECT id::text || '|' || title AS t FROM kb_docs) s",
    "miniapp_users": "SELECT count(*) AS n, coalesce(md5(string_agg(t, '' ORDER BY t)), '') AS sum "
                     "FROM (SELECT id::text || '|' || openid AS t FROM miniapp_users) s",
}


def snapshot(url: str) -> dict:
    engine = create_engine(url, future=True)
    out = {}
    with engine.connect() as conn:
        for table, sql in CHECKS.items():
            row = conn.execute(text(sql)).mappings().first()
            out[table] = {"rows": int(row["n"]), "checksum": row["sum"]}
    engine.dispose()
    return out


def compare(source: dict, target: dict) -> dict:
    report = {"tables": {}, "rows_with_difference": 0, "checksum_with_difference": 0}
    for table, src in source.items():
        dst = target.get(table, {"rows": 0, "checksum": ""})
        row_diff = dst["rows"] - src["rows"]
        checksum_diff = 0 if dst["checksum"] == src["checksum"] else 1
        report["tables"][table] = {
            "source_rows": src["rows"],
            "target_rows": dst["rows"],
            "row_diff": row_diff,
            "checksum_equal": checksum_diff == 0,
        }
        if row_diff != 0:
            report["rows_with_difference"] += 1
        report["checksum_with_difference"] += checksum_diff
    report["diff_total"] = report["rows_with_difference"] + report["checksum_with_difference"]
    report["verdict"] = "PASS" if report["diff_total"] == 0 else "FAIL"
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-url", default=os.environ.get("STAGE_DATABASE_URL"))
    parser.add_argument("--target-url", default=os.environ.get("DATABASE_URL"))
    parser.add_argument("--json", default="evidence/reconcile.json")
    args = parser.parse_args(argv)
    if not args.source_url or not args.target_url:
        raise SystemExit("both --source-url and --target-url are required")

    report = compare(snapshot(args.source_url), snapshot(args.target_url))
    os.makedirs(os.path.dirname(args.json) or ".", exist_ok=True)
    with open(args.json, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps({k: report[k] for k in ("diff_total", "verdict")}, ensure_ascii=False))
    for table, detail in report["tables"].items():
        print(f"  {table}: source={detail['source_rows']} target={detail['target_rows']} "
              f"row_diff={detail['row_diff']} checksum_equal={detail['checksum_equal']}")
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
