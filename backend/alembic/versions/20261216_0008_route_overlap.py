"""Store explicit merged-route choices and audit quantity rule changes."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "20261216_0008"
down_revision = "20261216_0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("cad_merged_route_layers", JSONB(), nullable=False,
                                        server_default=sa.text("'[]'::jsonb")))
    op.create_table("cad_quantity_audits",
                    sa.Column("id", UUID(as_uuid=True), primary_key=True),
                    sa.Column("project_id", UUID(as_uuid=True), nullable=False),
                    sa.Column("action", sa.String(32), nullable=False),
                    sa.Column("confirmed_by", sa.String(128), nullable=False),
                    sa.Column("details", JSONB(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_cad_quantity_audits_project_id", "cad_quantity_audits", ["project_id"])


def downgrade():
    op.drop_index("ix_cad_quantity_audits_project_id", table_name="cad_quantity_audits")
    op.drop_table("cad_quantity_audits")
    op.drop_column("projects", "cad_merged_route_layers")
