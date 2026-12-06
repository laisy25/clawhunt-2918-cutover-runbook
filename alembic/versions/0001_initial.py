"""initial schema for the member-space rehearsal (0001)

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = ("members", "activities", "signups", "leads", "kb_docs", "miniapp_users")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        """
        CREATE TABLE members (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL,
            site_id uuid NOT NULL,
            external_ref text NOT NULL,
            display_name text NOT NULL,
            tier text NOT NULL DEFAULT 'basic',
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL DEFAULT 'system',
            updated_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz,
            CONSTRAINT uq_members_external_ref UNIQUE (org_id, external_ref)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE activities (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL,
            site_id uuid NOT NULL,
            title text NOT NULL,
            capacity integer NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL DEFAULT 'system',
            updated_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz
        )
        """
    )
    op.execute(
        """
        CREATE TABLE signups (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL,
            site_id uuid NOT NULL,
            activity_id uuid NOT NULL REFERENCES activities (id),
            member_id uuid NOT NULL REFERENCES members (id),
            status text NOT NULL DEFAULT 'confirmed',
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL DEFAULT 'system',
            updated_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz,
            CONSTRAINT uq_signups_activity_member UNIQUE (activity_id, member_id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE leads (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL,
            site_id uuid NOT NULL,
            member_id uuid NOT NULL REFERENCES members (id),
            stage text NOT NULL DEFAULT 'new',
            amount_cents integer NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL DEFAULT 'system',
            updated_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz
        )
        """
    )
    op.execute(
        """
        CREATE TABLE kb_docs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL,
            site_id uuid NOT NULL,
            title text NOT NULL,
            body text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL DEFAULT 'system',
            updated_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz
        )
        """
    )
    op.execute(
        """
        CREATE TABLE miniapp_users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL,
            site_id uuid NOT NULL,
            openid text NOT NULL,
            member_id uuid REFERENCES members (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL DEFAULT 'system',
            updated_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz,
            CONSTRAINT uq_miniapp_openid UNIQUE (org_id, openid)
        )
        """
    )
    for table in TABLES:
        op.execute(f"CREATE INDEX idx_{table}_updated_at ON {table} (updated_at)")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP INDEX IF EXISTS idx_{table}_updated_at")
        op.execute(f"DROP TABLE IF EXISTS {table}")
