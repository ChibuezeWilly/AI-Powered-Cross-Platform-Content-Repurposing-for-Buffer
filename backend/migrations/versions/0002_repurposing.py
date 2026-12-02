"""Add voice_profiles, repurpose_sessions, and repurposed_variants tables."""
from alembic import op

from app import models  # noqa: F401
from app.database import Base

revision = "0002_repurposing"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for table_name in ("voice_profiles", "repurpose_sessions", "repurposed_variants"):
        table = Base.metadata.tables[table_name]
        table.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in ("repurposed_variants", "repurpose_sessions", "voice_profiles"):
        table = Base.metadata.tables[table_name]
        table.drop(bind=bind, checkfirst=True)
