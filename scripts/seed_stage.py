"""Create the fictional staged dataset used by the rehearsal (no real people or companies)."""
import argparse
import os
import uuid

from sqlalchemy import create_engine, text

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
SITE = uuid.UUID("22222222-2222-2222-2222-222222222222")

MEMBERS = [
    ("M-0001", "示例会员一号", "gold"),
    ("M-0002", "示例会员二号", "basic"),
    ("M-0003", "示例会员三号", "silver"),
    ("M-0004", "示例会员四号", "gold"),
    ("M-0005", "示例会员五号", "basic"),
]
ACTIVITIES = [("示例沙龙·产业对接", 2), ("示例路演·供应链", 30)]
KB = [
    ("招商话术手册 v2", "招商过程中的开场、异议处理与跟进节奏"),
    ("招商政策汇编", "会员权益与场地折扣口径"),
    ("工单流转规范", "商机从新建到赢单的状态机"),
    ("活动执行 SOP", "签到、物料、复盘"),
    ("会员建档规范", "字段口径与去重规则"),
]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("STAGE_DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.url:
        raise SystemExit("--url or STAGE_DATABASE_URL is required")

    engine = create_engine(args.url, future=True)
    with engine.begin() as conn:
        member_ids = []
        for ref, name, tier in MEMBERS:
            row = conn.execute(
                text(
                    "INSERT INTO members (org_id, site_id, external_ref, display_name, tier, created_by) "
                    "VALUES (:o, :s, :r, :n, :t, 'seed') "
                    "ON CONFLICT (org_id, external_ref) DO UPDATE SET display_name = EXCLUDED.display_name "
                    "RETURNING id"
                ),
                {"o": str(ORG), "s": str(SITE), "r": ref, "n": name, "t": tier},
            ).scalar()
            member_ids.append(str(row))

        activity_ids = []
        for title, capacity in ACTIVITIES:
            row = conn.execute(
                text(
                    "INSERT INTO activities (org_id, site_id, title, capacity, created_by) "
                    "VALUES (:o, :s, :t, :c, 'seed') RETURNING id"
                ),
                {"o": str(ORG), "s": str(SITE), "t": title, "c": capacity},
            ).scalar() if not conn.execute(
                text("SELECT 1 FROM activities WHERE title = :t"), {"t": title}
            ).first() else conn.execute(
                text("SELECT id FROM activities WHERE title = :t"), {"t": title}
            ).scalar()
            activity_ids.append(str(row))

        for title, body in KB:
            if not conn.execute(text("SELECT 1 FROM kb_docs WHERE title = :t"), {"t": title}).first():
                conn.execute(
                    text(
                        "INSERT INTO kb_docs (org_id, site_id, title, body, created_by) "
                        "VALUES (:o, :s, :t, :b, 'seed')"
                    ),
                    {"o": str(ORG), "s": str(SITE), "t": title, "b": body},
                )

        lead_ids = []
        for idx, member_id in enumerate(member_ids[:3]):
            existing = conn.execute(
                text("SELECT id FROM leads WHERE member_id = :m"), {"m": member_id}
            ).scalar()
            if existing is None:
                existing = conn.execute(
                    text(
                        "INSERT INTO leads (org_id, site_id, member_id, stage, amount_cents, created_by) "
                        "VALUES (:o, :s, :m, :stage, :amt, 'seed') RETURNING id"
                    ),
                    {"o": str(ORG), "s": str(SITE), "m": member_id,
                     "stage": "new", "amt": 120000 + idx * 1000},
                ).scalar()
            lead_ids.append(str(existing))

        for idx, activity_id in enumerate(activity_ids):
            conn.execute(
                text(
                    "INSERT INTO signups (org_id, site_id, activity_id, member_id, created_by) "
                    "VALUES (:o, :s, :a, :m, 'seed') ON CONFLICT (activity_id, member_id) DO NOTHING"
                ),
                {"o": str(ORG), "s": str(SITE), "a": activity_id, "m": member_ids[idx % len(member_ids)]},
            )

    seed = {
        "org_id": str(ORG),
        "site_id": str(SITE),
        "member_id": member_ids[0],
        "member_name": MEMBERS[0][1],
        "activity_id": activity_ids[0],
        "lead_id": lead_ids[0],
    }
    os.makedirs("evidence", exist_ok=True)
    import json

    with open("evidence/seed.json", "w", encoding="utf-8", newline="\n") as handle:
        json.dump(seed, handle, ensure_ascii=False, indent=2)
    print(json.dumps(seed, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
