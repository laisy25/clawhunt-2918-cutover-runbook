"""Sample member-space service used by the cutover rehearsal.

Endpoints map 1:1 to the six smoke checks in the runbook:
  1. login        POST /api/login
  2. member file  GET  /api/members/{member_id}
  3. signup       POST /api/activities/{activity_id}/signups
  4. lead flow    POST /api/leads/{lead_id}/transition
  5. kb search    GET  /api/kb/search?q=
  6. miniapp auth POST /api/miniapp/auth
"""
import hashlib
import os
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import db
from app.switch_state import MAINTENANCE, is_on

app = FastAPI(title="member-space rehearsal service", version="1.0.0")
IMAGE_TAG = os.environ.get("IMAGE_TAG", "rehearsal-local")
ORG_ID = os.environ.get("DEFAULT_ORG_ID", "11111111-1111-1111-1111-111111111111")
SITE_ID = os.environ.get("DEFAULT_SITE_ID", "22222222-2222-2222-2222-222222222222")


SERVICE_ROLE = os.environ.get("SERVICE_ROLE", "prod")


def _guard_write(role: str | None = None) -> None:
    """The staged environment stops accepting writes while the cutover freeze is on.

    The role scope matters: freezing the trial-run environment must not block the production
    smoke tests that run 40 minutes later against the same code path.
    """
    from app.switch_state import FREEZE

    if (role or SERVICE_ROLE) == "stage" and is_on(FREEZE):
        raise HTTPException(status_code=423, detail="environment frozen for cutover")


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class MemberIn(BaseModel):
    external_ref: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=128)
    tier: str = "basic"


class SignupIn(BaseModel):
    member_id: uuid.UUID


class TransitionIn(BaseModel):
    stage: str = Field(pattern="^(new|qualified|proposal|won|lost)$")


@app.get("/healthz")
def healthz():
    checks = {"db": False, "redis": False}
    revision = None
    try:
        with db.connect() as conn:
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            checks["db"] = True
    except Exception:
        pass
    try:
        from app.switch_state import redis_client

        checks["redis"] = bool(redis_client().ping())
    except Exception:
        pass
    healthy = all(checks.values())
    body = {
        "status": "ok" if healthy else "degraded",
        "image_tag": IMAGE_TAG,
        "alembic_revision": revision,
        "checks": checks,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    return Response(
        content=__import__("json").dumps(body),
        status_code=200 if healthy else 503,
        media_type="application/json",
    )


@app.get("/")
def workbench_entry():
    """The workbench entry point serves the maintenance page while the flag is on."""
    if is_on(MAINTENANCE):
        return Response(
            content="<!doctype html><title>系统维护中</title>"
                    "<h1>平台升级维护中</h1><p>预计 06:30 前恢复，请稍后刷新。</p>",
            status_code=503,
            media_type="text/html",
            headers={"Retry-After": "300"},
        )
    return {"service": "member-space", "image_tag": IMAGE_TAG, "state": "normal"}


@app.post("/api/login")
def login(payload: LoginIn):
    if payload.username == "" or payload.password == "":
        raise HTTPException(status_code=400, detail="credentials required")
    token = hashlib.sha256(f"{payload.username}:{payload.password}".encode()).hexdigest()[:32]
    return {"token": token, "expires_in": 7200, "image_tag": IMAGE_TAG}


@app.post("/api/members", status_code=201)
def create_member(payload: MemberIn):
    _guard_write()
    with db.connect() as conn:
        row = conn.execute(
            text(
                "INSERT INTO members (org_id, site_id, external_ref, display_name, tier, created_by) "
                "VALUES (:org, :site, :ref, :name, :tier, 'api') "
                "ON CONFLICT (org_id, external_ref) DO UPDATE SET display_name = EXCLUDED.display_name, "
                "updated_at = now() RETURNING id, external_ref, display_name, tier, updated_at"
            ),
            {
                "org": ORG_ID,
                "site": SITE_ID,
                "ref": payload.external_ref,
                "name": payload.display_name,
                "tier": payload.tier,
            },
        ).first()
    return dict(row._mapping)


@app.get("/api/members/{member_id}")
def get_member(member_id: uuid.UUID):
    with db.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, external_ref, display_name, tier, updated_at FROM members "
                "WHERE id = :id AND deleted_at IS NULL"
            ),
            {"id": str(member_id)},
        ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="member not found")
    return dict(row._mapping)


@app.post("/api/activities/{activity_id}/signups", status_code=201)
def signup(activity_id: uuid.UUID, payload: SignupIn):
    _guard_write()
    with db.connect() as conn:
        activity = conn.execute(
            text("SELECT id, capacity FROM activities WHERE id = :id AND deleted_at IS NULL"),
            {"id": str(activity_id)},
        ).first()
        if activity is None:
            raise HTTPException(status_code=404, detail="activity not found")
        taken = conn.execute(
            text("SELECT count(*) FROM signups WHERE activity_id = :id AND deleted_at IS NULL"),
            {"id": str(activity_id)},
        ).scalar()
        if int(taken) >= int(activity._mapping["capacity"]):
            raise HTTPException(status_code=409, detail="activity is full")
        row = conn.execute(
            text(
                "INSERT INTO signups (org_id, site_id, activity_id, member_id, created_by) "
                "VALUES (:org, :site, :act, :mem, 'api') "
                "ON CONFLICT (activity_id, member_id) DO NOTHING "
                "RETURNING id, status, created_at"
            ),
            {"org": ORG_ID, "site": SITE_ID, "act": str(activity_id), "mem": str(payload.member_id)},
        ).first()
    if row is None:
        return {"status": "already-signed-up"}
    return dict(row._mapping)


@app.post("/api/leads/{lead_id}/transition")
def transition_lead(lead_id: uuid.UUID, payload: TransitionIn):
    _guard_write()
    with db.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, stage FROM leads WHERE id = :id AND deleted_at IS NULL FOR UPDATE"
            ),
            {"id": str(lead_id)},
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="lead not found")
        previous = row._mapping["stage"]
        conn.execute(
            text(
                "UPDATE leads SET stage = :stage, updated_at = now(), stage_changed_at = now() "
                "WHERE id = :id"
            ),
            {"stage": payload.stage, "id": str(lead_id)},
        )
    return {"id": str(lead_id), "from": previous, "to": payload.stage}


@app.get("/api/kb/search")
def kb_search(q: str = Query(min_length=1, max_length=64), limit: int = 10):
    pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with db.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, title FROM kb_docs WHERE deleted_at IS NULL AND title ILIKE :p "
                "ORDER BY updated_at DESC LIMIT :lim"
            ),
            {"p": pattern, "lim": max(1, min(limit, 50))},
        ).all()
    return {"query": q, "count": len(rows), "items": [dict(r._mapping) for r in rows]}


@app.post("/api/miniapp/auth")
def miniapp_auth(payload: dict):
    code = str(payload.get("code", ""))
    if not code:
        raise HTTPException(status_code=400, detail="code required")
    openid = "openid-" + hashlib.sha256(code.encode()).hexdigest()[:16]
    with db.connect() as conn:
        row = conn.execute(
            text(
                "INSERT INTO miniapp_users (org_id, site_id, openid, created_by) "
                "VALUES (:org, :site, :openid, 'miniapp') "
                "ON CONFLICT (org_id, openid) DO UPDATE SET updated_at = now() "
                "RETURNING id, openid"
            ),
            {"org": ORG_ID, "site": SITE_ID, "openid": openid},
        ).first()
    return {"session": hashlib.sha256(openid.encode()).hexdigest()[:24], "openid": row._mapping["openid"]}
