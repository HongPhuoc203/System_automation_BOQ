"""Persist rotated frames, scale details and floor inference provenance."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261216_0007"
down_revision = "20261216_0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cad_sheets", sa.Column("scale_denominator", sa.Integer()))
    op.add_column("cad_sheets", sa.Column("floor_inferred", sa.Boolean(), server_default=sa.false(), nullable=False))
    for column in ("detail_scale_denominators", "frame_corners"):
        op.add_column("cad_sheets", sa.Column(column, JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))


def downgrade():
    for column in ("frame_corners", "detail_scale_denominators", "floor_inferred", "scale_denominator"):
        op.drop_column("cad_sheets", column)
