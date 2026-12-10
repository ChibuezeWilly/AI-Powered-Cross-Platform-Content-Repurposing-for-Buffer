"""Repair conversation_themes.audience_segment truncation and add research stages, findings, BYOK, and AI chat tables."""
import sqlalchemy as sa
from alembic import op

revision = "0007_research_byok_chat"
down_revision = "0006_native_mcp_and_integrations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("conversation_themes", "audience_segment", type_=sa.Text(), existing_type=sa.String(300))

    for col_name, col_type in [
        ("title", sa.String(300)),
        ("research_type", sa.String(48)),
    ]:
        op.add_column("research_runs", sa.Column(col_name, col_type, nullable=False, server_default=""))
    for col_name in [
        "sources_discovered",
        "sources_fetched",
        "sources_processed",
        "sources_rejected",
        "insights_extracted",
        "opportunities_generated",
        "retry_count",
    ]:
        op.add_column("research_runs", sa.Column(col_name, sa.Integer(), nullable=False, server_default="0"))

    op.create_table(
        "research_stages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("research_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("input_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("run_id", "stage_name", name="uq_research_stage_name"),
    )
    op.create_index("ix_research_stages_run_id", "research_stages", ["run_id"])

    op.create_table(
        "research_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("research_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brand_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_type", sa.String(48), nullable=False, server_default="discussion"),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_ids", sa.JSON(), nullable=False),
        sa.Column("excerpts", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(32), nullable=False, server_default="moderate"),
        sa.Column("first_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_findings_brand_type", "research_findings", ["brand_id", "finding_type"])
    op.create_index("ix_research_findings_run_id", "research_findings", ["run_id"])

    op.create_table(
        "ai_provider_connections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("label", sa.String(200), nullable=False, server_default=""),
        sa.Column("secret_blob", sa.Text(), nullable=False, server_default=""),
        sa.Column("selected_model", sa.String(200), nullable=False, server_default=""),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_prov_ws_user", "ai_provider_connections", ["workspace_id", "user_id"])

    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brand_profiles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(300), nullable=False, server_default="New research chat"),
        sa.Column("context_type", sa.String(48), nullable=False, server_default="general"),
        sa.Column("context_id", sa.String(64), nullable=True),
        sa.Column("provider_connection_id", sa.String(36), sa.ForeignKey("ai_provider_connections.id", ondelete="SET NULL"), nullable=True),
        sa.Column("model", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_conv_ws_user", "ai_conversations", ["workspace_id", "user_id"])

    op.create_table(
        "ai_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("citations", sa.JSON(), nullable=False),
        sa.Column("tool_calls", sa.JSON(), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False, server_default=""),
        sa.Column("model", sa.String(200), nullable=False, server_default=""),
        sa.Column("usage", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_msg_conv_created", "ai_messages", ["conversation_id", "created_at"])

    op.create_table(
        "ai_tool_executions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tool_name", sa.String(120), nullable=False),
        sa.Column("arguments_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="succeeded"),
        sa.Column("result_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_tool_exec_conv", "ai_tool_executions", ["conversation_id", "created_at"])


def downgrade() -> None:
    op.drop_table("ai_tool_executions")
    op.drop_table("ai_messages")
    op.drop_table("ai_conversations")
    op.drop_table("ai_provider_connections")
    op.drop_table("research_findings")
    op.drop_table("research_stages")
    for col_name in [
        "retry_count",
        "opportunities_generated",
        "insights_extracted",
        "sources_rejected",
        "sources_processed",
        "sources_fetched",
        "sources_discovered",
        "research_type",
        "title",
    ]:
        op.drop_column("research_runs", col_name)
    op.alter_column("conversation_themes", "audience_segment", type_=sa.String(300), existing_type=sa.Text())
