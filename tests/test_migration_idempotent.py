"""Real PostgreSQL: the terminal incremental migration must converge when re-run."""
import uuid

import pytest
from sqlalchemy import create_engine, text

from scripts.incremental_migrate import main as migrate_main
from scripts.verify_counts import snapshot

ORG = "11111111-1111-1111-1111-111111111111"
SITE = "22222222-2222-2222-2222-222222222222"


def test_second_migration_run_adds_no_rows(database_url, stage_url, tmp_path, capsys):
    engine = create_engine(database_url, future=True)
    ref = "PYTEST-" + uuid.uuid4().hex[:10]
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO members (org_id, site_id, external_ref, display_name, tier, created_by) "
            "VALUES (:o, :s, :r, '示例会员测试', 'basic', 'pytest')"),
            {"o": ORG, "s": SITE, "r": ref})
        stage_member_id = conn.execute(text(
            "SELECT id FROM members WHERE external_ref = :r"), {"r": ref}).scalar()
    engine.dispose()

    out = tmp_path / "migration.json"
    assert migrate_main(["--source-url", database_url, "--target-url", stage_url,
                         "--output", str(out)]) == 0
    first = int(__import__("json").loads(capsys.readouterr().out.strip().splitlines()[-1])["total_rows"])
    assert migrate_main(["--source-url", database_url, "--target-url", stage_url,
                         "--output", str(out)]) == 0
    second = int(__import__("json").loads(capsys.readouterr().out.strip().splitlines()[-1])["total_rows"])

    # The second pass re-upserts the same rows (identical values) instead of duplicating them.
    target = create_engine(stage_url, future=True)
    with target.connect() as conn:
        duplicated = conn.execute(text(
            "SELECT count(*) FROM members WHERE external_ref = :r"), {"r": ref}).scalar()
    target.dispose()
    assert duplicated == 1, f"migration duplicated the member row ({first}/{second} rows touched)"
    assert first >= 1 and second >= 1


def test_reconcile_snapshot_reads_every_business_table(database_url):
    """The reconciliation really queries PostgreSQL (not a stub) for all six tables."""
    snap = snapshot(database_url)
    assert set(snap) == {"members", "activities", "signups", "leads", "kb_docs", "miniapp_users"}
    for table, item in snap.items():
        assert item["rows"] >= 0, table
        assert isinstance(item["checksum"], str)
