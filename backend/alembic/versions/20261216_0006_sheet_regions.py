"""Store CAD sheets, per-sheet takeoff evidence, and block rules."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "20261216_0006"
down_revision = "20261215_0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cad_sheets",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("drawing_id", UUID(as_uuid=True), sa.ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("bounds", JSONB(), nullable=False),
        sa.Column("frame_handles", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("type_guess", sa.String(24), nullable=False),
        sa.Column("discipline_guess", sa.String(120)),
        sa.Column("floor_guess", sa.String(120)),
        sa.Column("workshop_guess", sa.String(120)),
        sa.Column("scale_text", sa.String(80)),
        sa.Column("included", sa.Boolean(), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_cad_sheets_drawing_id", "cad_sheets", ["drawing_id"])
    op.add_column("boq_items", sa.Column("sheet_id", UUID(as_uuid=True)))
    op.create_foreign_key("fk_boq_items_cad_sheet", "boq_items", "cad_sheets", ["sheet_id"], ["id"], ondelete="SET NULL")
    op.add_column("boq_items", sa.Column("sheet_breakdown", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("boq_items", sa.Column("sheet_excluded", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("boq_items", sa.Column("cad_rule_previous_description", sa.Text()))
    op.add_column("mapping_memories", sa.Column("cad_block_rule", JSONB()))
    op.alter_column("mapping_memories", "norm_id", nullable=True)
    op.create_check_constraint("ck_mapping_memory_norm_or_block_rule", "mapping_memories",
                               "norm_id IS NOT NULL OR cad_block_rule IS NOT NULL")
    op.create_index("uq_mapping_memory_cad_block_rule", "mapping_memories", ["project_id", "block_name"],
                    unique=True, postgresql_nulls_not_distinct=True, postgresql_where=sa.text("cad_block_rule IS NOT NULL"))


def downgrade():
    op.drop_index("uq_mapping_memory_cad_block_rule", table_name="mapping_memories")
    op.drop_constraint("ck_mapping_memory_norm_or_block_rule", "mapping_memories", type_="check")
    op.execute("DELETE FROM mapping_memories WHERE cad_block_rule IS NOT NULL")
    op.alter_column("mapping_memories", "norm_id", nullable=False)
    op.drop_column("mapping_memories", "cad_block_rule")
    op.drop_constraint("fk_boq_items_cad_sheet", "boq_items", type_="foreignkey")
    op.execute("UPDATE boq_items SET description = cad_rule_previous_description WHERE cad_rule_previous_description IS NOT NULL")
    for column in ("sheet_id", "sheet_breakdown", "sheet_excluded", "cad_rule_previous_description"):
        op.drop_column("boq_items", column)
    op.drop_index("ix_cad_sheets_drawing_id", table_name="cad_sheets")
    op.drop_table("cad_sheets")
