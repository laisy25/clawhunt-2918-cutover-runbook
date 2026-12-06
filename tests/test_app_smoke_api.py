"""The six smoke endpoints against a real PostgreSQL 16 instance."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

import app.main as main_module

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
SITE = uuid.UUID("22222222-2222-2222-2222-222222222222")


@pytest.fixture
def client(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SERVICE_ROLE", "prod")
    import app.db as db_module

    db_module._ENGINE = None
    return TestClient(main_module.app)


@pytest.fixture
def seed(database_url):
    engine = create_engine(database_url, future=True)
    ref = "SMOKE-" + uuid.uuid4().hex[:8]
    with engine.begin() as conn:
        member_id = conn.execute(text(
            "INSERT INTO members (org_id, site_id, external_ref, display_name, tier, created_by) "
            "VALUES (:o, :s, :r, '示例冒烟会员', 'gold', 'pytest') RETURNING id"),
            {"o": str(ORG), "s": str(SITE), "r": ref}).scalar()
        activity_id = conn.execute(text(
            "INSERT INTO activities (org_id, site_id, title, capacity, created_by) "
            "VALUES (:o, :s, :t, 5, 'pytest') RETURNING id"),
            {"o": str(ORG), "s": str(SITE), "t": "冒烟活动-" + ref}).scalar()
        lead_id = conn.execute(text(
            "INSERT INTO leads (org_id, site_id, member_id, stage, amount_cents, created_by) "
            "VALUES (:o, :s, :m, 'new', 100000, 'pytest') RETURNING id"),
            {"o": str(ORG), "s": str(SITE), "m": str(member_id)}).scalar()
        conn.execute(text(
            "INSERT INTO kb_docs (org_id, site_id, title, body, created_by) "
            "VALUES (:o, :s, :t, '招商话术与异议处理', 'pytest')"),
            {"o": str(ORG), "s": str(SITE), "t": "冒烟知识库-" + ref})
    engine.dispose()
    return {"member_id": str(member_id), "activity_id": str(activity_id), "lead_id": str(lead_id)}


def test_six_smoke_endpoints_against_real_postgres(client, seed):
    assert client.post("/api/login", json={"username": "duty", "password": "pw"}).status_code == 200
    member = client.get(f"/api/members/{seed['member_id']}")
    assert member.status_code == 200 and member.json()["display_name"] == "示例冒烟会员"
    signup = client.post(f"/api/activities/{seed['activity_id']}/signups",
                         json={"member_id": seed["member_id"]})
    assert signup.status_code in (200, 201)
    lead = client.post(f"/api/leads/{seed['lead_id']}/transition", json={"stage": "qualified"})
    assert lead.status_code == 200 and lead.json()["to"] == "qualified"
    search = client.get("/api/kb/search", params={"q": "招商"})
    assert search.status_code == 200 and search.json()["count"] >= 1
    miniapp = client.post("/api/miniapp/auth", json={"code": "wx-code-pytest"})
    assert miniapp.status_code == 200 and miniapp.json()["session"]


def test_healthz_reports_revision_and_tag(client):
    response = client.get("/healthz")
    assert response.status_code in (200, 503)
    body = response.json()
    assert "alembic_revision" in body and body["alembic_revision"]
    assert body["checks"]["db"] is True
