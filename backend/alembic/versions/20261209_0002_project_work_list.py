"""Store imported work-list rows and CAD links per project."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261209_0002"
down_revision = "20261207_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("work_list", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "work_list")
