"""lead stage history + search index (0002)

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE leads ADD COLUMN IF NOT EXISTS stage_changed_at timestamptz")
    op.execute(
        """
        UPDATE leads SET stage_changed_at = updated_at WHERE stage_changed_at IS NULL
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_leads_stage_changed_at ON leads (stage_changed_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_members_display_name_trgm "
        "ON members USING gin (display_name gin_trgm_ops)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_kb_docs_title ON kb_docs (title)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_kb_docs_title")
    op.execute("DROP INDEX IF EXISTS idx_members_display_name_trgm")
    op.execute("DROP INDEX IF EXISTS idx_leads_stage_changed_at")
    op.execute("ALTER TABLE leads DROP COLUMN IF EXISTS stage_changed_at")
