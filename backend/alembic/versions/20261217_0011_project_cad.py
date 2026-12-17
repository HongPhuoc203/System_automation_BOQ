"""Store explicit drawing disciplines and project duplicate review decisions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261217_0011"
down_revision = "20261216_0010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("drawings", sa.Column("discipline_override", sa.String(12)))
    op.create_check_constraint("ck_drawings_discipline_override", "drawings",
                               "discipline_override IN ('electrical', 'plumbing', 'hvac', 'other')")
    op.add_column("projects", sa.Column("cad_repeat_decisions", JSONB))


def downgrade():
    op.drop_column("projects", "cad_repeat_decisions")
    op.drop_constraint("ck_drawings_discipline_override", "drawings", type_="check")
    op.drop_column("drawings", "discipline_override")
