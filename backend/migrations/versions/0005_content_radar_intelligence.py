"""Add brand-agnostic fields, first-party sources, brand content, signals, themes, and rich-text studio fields."""
import sqlalchemy as sa
from alembic import op

revision = "0005_content_radar_intelligence"
down_revision = "0004_mcp_oauth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("brand_profiles", sa.Column("brand_type", sa.String(48), nullable=False, server_default="business"))
    op.add_column("brand_profiles", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("brand_voice_settings", sa.Column("writing_style", sa.Text(), nullable=False, server_default=""))

    op.create_table(
        "first_party_sources",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brand_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("source_kind", sa.String(48), nullable=False, server_default="csv_feedback"),
        sa.Column("filename", sa.String(300), nullable=False, server_default=""),
        sa.Column("raw_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("entries", sa.JSON(), nullable=False),
        sa.Column("entry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_first_party_sources_workspace_id", "first_party_sources", ["workspace_id"])
    op.create_index("ix_first_party_sources_brand_id", "first_party_sources", ["brand_id"])

    op.create_table(
        "brand_content_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brand_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("url", sa.String(2000), nullable=False, server_default=""),
        sa.Column("source_kind", sa.String(48), nullable=False, server_default="imported"),
        sa.Column("platform", sa.String(48), nullable=False, server_default="website"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_brand_content_items_workspace_id", "brand_content_items", ["workspace_id"])
    op.create_index("ix_brand_content_items_brand_id", "brand_content_items", ["brand_id"])

    op.create_table(
        "audience_signals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("research_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brand_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("signal_type", sa.String(32), nullable=False, server_default="discussion"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_id", sa.String(36), sa.ForeignKey("research_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("first_party_source_id", sa.String(36), sa.ForeignKey("first_party_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_title", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_url", sa.String(2000), nullable=False, server_default=""),
        sa.Column("source_excerpt", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="web"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audience_signals_run_id", "audience_signals", ["run_id"])
    op.create_index("ix_audience_signals_workspace_id", "audience_signals", ["workspace_id"])
    op.create_index("ix_audience_signals_brand_id", "audience_signals", ["brand_id"])

    op.create_table(
        "conversation_themes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("research_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brand_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("problem_statement", sa.Text(), nullable=False, server_default=""),
        sa.Column("why_it_matters", sa.Text(), nullable=False, server_default=""),
        sa.Column("audience_segment", sa.String(300), nullable=False, server_default=""),
        sa.Column("recurrence", sa.String(32), nullable=False, server_default="isolated"),
        sa.Column("signal_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("independent_source_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("coverage_status", sa.String(48), nullable=False, server_default="insufficient_evidence"),
        sa.Column("coverage_explanation", sa.Text(), nullable=False, server_default=""),
        sa.Column("matched_brand_content", sa.JSON(), nullable=False),
        sa.Column("signal_ids", sa.JSON(), nullable=False),
        sa.Column("source_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_conversation_themes_run_id", "conversation_themes", ["run_id"])
    op.create_index("ix_conversation_themes_workspace_id", "conversation_themes", ["workspace_id"])
    op.create_index("ix_conversation_themes_brand_id", "conversation_themes", ["brand_id"])

    op.add_column(
        "content_opportunities",
        sa.Column("theme_id", sa.String(36), sa.ForeignKey("conversation_themes.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("content_opportunities", sa.Column("coverage_status", sa.String(48), nullable=False, server_default="insufficient_evidence"))
    op.add_column("content_opportunities", sa.Column("coverage_explanation", sa.Text(), nullable=False, server_default=""))
    op.add_column("content_opportunities", sa.Column("missing_angle", sa.Text(), nullable=False, server_default=""))
    op.add_column("content_opportunities", sa.Column("confidence", sa.String(32), nullable=False, server_default="moderate"))
    op.add_column("content_opportunities", sa.Column("limitations", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("content_opportunities", sa.Column("matched_brand_content", sa.JSON(), nullable=False, server_default="[]"))

    op.add_column("content_ideas", sa.Column("rich_content", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("content_ideas", sa.Column("brief", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("content_ideas", "brief")
    op.drop_column("content_ideas", "rich_content")
    op.drop_column("content_opportunities", "matched_brand_content")
    op.drop_column("content_opportunities", "limitations")
    op.drop_column("content_opportunities", "confidence")
    op.drop_column("content_opportunities", "missing_angle")
    op.drop_column("content_opportunities", "coverage_explanation")
    op.drop_column("content_opportunities", "coverage_status")
    op.drop_column("content_opportunities", "theme_id")
    op.drop_table("conversation_themes")
    op.drop_table("audience_signals")
    op.drop_table("brand_content_items")
    op.drop_table("first_party_sources")
    op.drop_column("brand_voice_settings", "writing_style")
    op.drop_column("brand_profiles", "is_demo")
    op.drop_column("brand_profiles", "brand_type")
