"""Remove the obsolete brand preference column left by older deployments."""
import sqlalchemy as sa
from alembic import op

revision = "0003_brand_schema_cleanup"
down_revision = "0002_repurposing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("research_preferences")}
    if "enable_reddit" in columns:
        op.drop_column("research_preferences", "enable_reddit")


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("research_preferences")}
    if "enable_reddit" not in columns:
        op.add_column(
            "research_preferences",
            sa.Column("enable_reddit", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.alter_column("research_preferences", "enable_reddit", server_default=None)
