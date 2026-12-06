"""Terminal incremental data migration (T+5 -> T+25 in the runbook).

Copies rows changed after the last checkpoint from the staged (trial-run) database into
production. Re-running is safe: every write is an upsert keyed on the natural key, so a
retried step converges instead of duplicating rows.

  python -m scripts.incremental_migrate \
      --source-url postgresql+psycopg://stage@127.0.0.1:5433/stage \
      --target-url postgresql+psycopg://prod@127.0.0.1:5433/prod \
      --checkpoint 2026-01-01T00:00:00Z
"""
import argparse
import json
import os
from datetime import datetime, timezone

from sqlalchemy import create_engine, text

# table -> (natural key columns, column list, nullable uuid columns)
TABLES = {
    "members": (
        ["org_id", "external_ref"],
        ["id", "org_id", "site_id", "external_ref", "display_name", "tier",
         "created_at", "created_by", "updated_at", "deleted_at"],
        ["id", "org_id", "site_id"],
    ),
    "activities": (
        ["id"],
        ["id", "org_id", "site_id", "title", "capacity", "created_at", "created_by",
         "updated_at", "deleted_at"],
        ["id", "org_id", "site_id"],
    ),
    "signups": (
        ["activity_id", "member_id"],
        ["id", "org_id", "site_id", "activity_id", "member_id", "status", "created_at",
         "created_by", "updated_at", "deleted_at"],
        ["id", "org_id", "site_id", "activity_id", "member_id"],
    ),
    "leads": (
        ["id"],
        ["id", "org_id", "site_id", "member_id", "stage", "amount_cents", "created_at",
         "created_by", "updated_at", "deleted_at"],
        ["id", "org_id", "site_id", "member_id"],
    ),
    "kb_docs": (
        ["id"],
        ["id", "org_id", "site_id", "title", "body", "created_at", "created_by",
         "updated_at", "deleted_at"],
        ["id", "org_id", "site_id"],
    ),
    "miniapp_users": (
        ["org_id", "openid"],
        ["id", "org_id", "site_id", "openid", "member_id", "created_at", "created_by",
         "updated_at", "deleted_at"],
        ["id", "org_id", "site_id", "member_id"],
    ),
}


def upsert(conn, table: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    keys, columns, _ = TABLES[table]
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c not in keys)
    sql = text(
        f"INSERT INTO {table} ({', '.join(columns)}) "
        f"VALUES ({', '.join(':' + c for c in columns)}) "
        f"ON CONFLICT ({', '.join(keys)}) DO UPDATE SET {updates}"
    )
    conn.execute(sql, rows)
    return len(rows)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-url", default=os.environ.get("STAGE_DATABASE_URL"))
    parser.add_argument("--target-url", default=os.environ.get("DATABASE_URL"))
    parser.add_argument("--checkpoint", default=None,
                        help="ISO timestamp; rows with updated_at > checkpoint are copied")
    parser.add_argument("--output", default="evidence/migration-result.json")
    args = parser.parse_args(argv)

    if not args.source_url or not args.target_url:
        raise SystemExit("both --source-url and --target-url are required")

    checkpoint = args.checkpoint or os.environ.get("MIGRATION_CHECKPOINT")
    checkpoint_ts = None
    if checkpoint:
        checkpoint_ts = datetime.fromisoformat(checkpoint.replace("Z", "+00:00"))
    else:
        checkpoint_ts = datetime(1970, 1, 1, tzinfo=timezone.utc)

    source = create_engine(args.source_url, future=True)
    target = create_engine(args.target_url, future=True)
    result = {"checkpoint": checkpoint_ts.isoformat(), "tables": {}, "total_rows": 0}

    with source.connect() as src, target.begin() as dst:
        for table, (_, columns, uuid_cols) in TABLES.items():
            rows = src.execute(
                text(
                    f"SELECT {', '.join(columns)} FROM {table} "
                    "WHERE updated_at > :cp ORDER BY updated_at"
                ),
                {"cp": checkpoint_ts},
            ).mappings().all()
            payload = []
            for row in rows:
                item = dict(row)
                for col in uuid_cols:
                    if item.get(col) is not None:
                        item[col] = str(item[col])
                payload.append(item)
            written = upsert(dst, table, payload)
            result["tables"][table] = {"rows": written,
                                       "max_updated_at": max(
                                           (str(r["updated_at"]) for r in payload), default=None)}
            result["total_rows"] += written

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2, default=str)
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
