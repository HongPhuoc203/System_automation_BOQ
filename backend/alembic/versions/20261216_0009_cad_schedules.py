"""Store framed CAD schedules and explicit BOQ cell links."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261216_0009"
down_revision = "20261216_0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cad_sheets", sa.Column("schedules", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("boq_items", sa.Column("cad_schedule_reference", JSONB()))


def downgrade():
    op.drop_column("boq_items", "cad_schedule_reference")
    op.drop_column("cad_sheets", "schedules")
