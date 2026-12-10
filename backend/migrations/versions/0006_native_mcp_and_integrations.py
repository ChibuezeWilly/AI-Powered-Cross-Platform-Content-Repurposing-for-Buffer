"""Add McpToolExecution and PublishingJob tables."""
import sqlalchemy as sa
from alembic import op

revision = "0006_native_mcp_and_integrations"
down_revision = "0005_content_radar_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_tool_executions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tool_name", sa.String(120), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False, server_default="content_radar"),
        sa.Column("arguments_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="succeeded"),
        sa.Column("result_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_mcp_exec_ws_created", "mcp_tool_executions", ["workspace_id", "created_at"])
    op.create_index("ix_mcp_tool_executions_tool_name", "mcp_tool_executions", ["tool_name"])

    op.create_table(
        "publishing_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(48), nullable=False, server_default="buffer"),
        sa.Column("idea_id", sa.String(36), sa.ForeignKey("content_ideas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("buffer_channels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("idempotency_key", sa.String(120), nullable=False, unique=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("provider_post_id", sa.String(160), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pub_jobs_ws_created", "publishing_jobs", ["workspace_id", "created_at"])


def downgrade() -> None:
    op.drop_table("publishing_jobs")
    op.drop_table("mcp_tool_executions")
