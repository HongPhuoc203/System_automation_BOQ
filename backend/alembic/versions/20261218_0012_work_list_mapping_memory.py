"""Store project confirmations for Work List suggestion memory."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261218_0012"
down_revision = "20261217_0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "work_list_mapping_memories",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("cad_signature", sa.Text(), nullable=False),
        sa.Column("line_signature", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(64), nullable=False),
        sa.Column("project_evidence", JSONB(), nullable=False),
        sa.Column("last_project", sa.String(255), nullable=False),
    )
    op.create_index("ix_work_list_mapping_memories_cad_signature", "work_list_mapping_memories", ["cad_signature"])


def downgrade():
    op.drop_table("work_list_mapping_memories")
