"""column map workbench

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schemas",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(240), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "mappings",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("schema_id", sa.String(32), sa.ForeignKey("schemas.id"), nullable=False),
        sa.Column("source_name", sa.String(160), nullable=False),
        sa.Column("source_headers", sa.JSON(), nullable=False),
        sa.Column("sample_text", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "mapping_revisions",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("mapping_id", sa.String(32), sa.ForeignKey("mappings.id"), nullable=False, index=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("note", sa.String(240), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("mapping_id", "revision", name="uq_mapping_revision"),
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("mapping_id", sa.String(32), sa.ForeignKey("mappings.id"), nullable=False, index=True),
        sa.Column("mapping_revision", sa.Integer(), nullable=False),
        sa.Column("schema_id", sa.String(32), nullable=False),
        sa.Column("source_name", sa.String(160), nullable=False),
        sa.Column("source_text", sa.String(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("pass_count", sa.Integer(), nullable=False),
        sa.Column("issue_count", sa.Integer(), nullable=False),
        sa.Column("output_csv", sa.String(), nullable=False),
        sa.Column("output_sha256", sa.String(64), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "run_rows",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("run_id", sa.String(32), sa.ForeignKey("runs.id"), nullable=False, index=True),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
    )
    op.create_table(
        "row_issues",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("run_id", sa.String(32), sa.ForeignKey("runs.id"), nullable=False, index=True),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("target_field", sa.String(60), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("message", sa.String(240), nullable=False),
        sa.Column("raw_value", sa.String(160), nullable=False),
    )
    op.create_table(
        "assistant_drafts",
        sa.Column("id", sa.String(24), primary_key=True),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("assistant_drafts")
    op.drop_table("row_issues")
    op.drop_table("run_rows")
    op.drop_table("runs")
    op.drop_table("mapping_revisions")
    op.drop_table("mappings")
    op.drop_table("schemas")
