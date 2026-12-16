"""Store project and global rules for measuring geometry inside blocks."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "20261216_0010"
down_revision = "20261216_0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("cad_outline_rules",
                    sa.Column("id", UUID(as_uuid=True), primary_key=True),
                    sa.Column("project_id", UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE")),
                    sa.Column("target_kind", sa.String(8), nullable=False),
                    sa.Column("name", sa.String(255), nullable=False),
                    sa.Column("enabled", sa.Boolean(), nullable=False),
                    sa.UniqueConstraint("project_id", "target_kind", "name", name="uq_cad_outline_rule",
                                        postgresql_nulls_not_distinct=True))


def downgrade():
    op.drop_table("cad_outline_rules")
