"""Persist CAD warnings, explicit units and export confirmations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID


revision = "20261213_0004"
down_revision = "20261210_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("drawings", sa.Column("units_confirmed", sa.Integer(), nullable=True))
    op.add_column("drawings", sa.Column("warnings", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.create_table(
        "cad_export_overrides",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", UUID(as_uuid=True), nullable=False),
        sa.Column("export_kind", sa.String(32), nullable=False),
        sa.Column("confirmed_by", sa.String(128), nullable=False),
        sa.Column("warnings", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_cad_export_overrides_project_id", "cad_export_overrides", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_cad_export_overrides_project_id", table_name="cad_export_overrides")
    op.drop_table("cad_export_overrides")
    op.drop_column("drawings", "warnings")
    op.drop_column("drawings", "units_confirmed")
