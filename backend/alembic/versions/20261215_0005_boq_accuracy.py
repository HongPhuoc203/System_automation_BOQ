"""Protect CAD BOQ keys and identify duplicate drawing uploads."""

from alembic import op
import sqlalchemy as sa


revision = "20261215_0005"
down_revision = "20261213_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("LOCK TABLE projects, drawings, boq_items IN SHARE ROW EXCLUSIVE MODE")
    op.add_column("drawings", sa.Column("content_sha256", sa.String(64), nullable=True))
    op.add_column("boq_items", sa.Column("user_modified_quantity", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("boq_items", sa.Column("user_set_unit_price", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("""
        UPDATE boq_items SET user_modified_quantity = true
        WHERE coalesce(calculation_formula, '') LIKE 'Chỉnh tay%'
           OR total_qty <> horizontal_qty + vertical_qty
    """)
    op.execute("""
        UPDATE boq_items SET user_set_unit_price = true
        WHERE material_unit_price IS NOT NULL OR labor_unit_price IS NOT NULL
           OR market_material_price <> 0 OR market_labor_price <> 0
    """)

    op.execute("""
        CREATE TEMP TABLE phase3_boq_links ON COMMIT DROP AS
        SELECT DISTINCT cad.item_id
        FROM projects AS p
        CROSS JOIN LATERAL jsonb_array_elements(
            CASE WHEN jsonb_typeof(p.work_list) = 'array' THEN p.work_list ELSE '[]'::jsonb END
        ) AS entry(data)
        CROSS JOIN LATERAL jsonb_array_elements_text(
            CASE WHEN jsonb_typeof(entry.data #> '{decision,cad_ids}') = 'array'
                 THEN entry.data #> '{decision,cad_ids}' ELSE '[]'::jsonb END
        ) AS cad(item_id)
    """)
    op.execute("""
        CREATE TEMP TABLE phase3_boq_rank ON COMMIT DROP AS
        WITH candidates AS (
            SELECT b.id, b.drawing_id, b.layer_name, b.block_name, b.created_at, b.updated_at,
                   links.item_id IS NOT NULL AS linked,
                   (b.user_modified_quantity OR b.user_set_unit_price OR b.is_approved
                    OR b.mapping_source IN ('MANUAL', 'HISTORICAL_KB')
                    OR b.specification IS NOT NULL OR b.brand_origin IS NOT NULL) AS protected,
                   jsonb_build_object(
                       'quantity', CASE WHEN b.user_modified_quantity THEN b.total_qty END,
                       'override_prices', CASE WHEN b.user_set_unit_price THEN jsonb_build_array(
                           b.material_unit_price, b.labor_unit_price, b.market_material_price, b.market_labor_price) END,
                       'approval', CASE WHEN b.is_approved THEN jsonb_build_array(b.approved_by, b.norm_code) END,
                       'manual_mapping', CASE WHEN b.mapping_source IN ('MANUAL', 'HISTORICAL_KB') THEN jsonb_build_array(
                           b.mapping_source, b.norm_id, b.source_kb_item_id, b.description, b.unit) END,
                       'specification', b.specification, 'brand_origin', b.brand_origin
                   ) AS protected_values
            FROM boq_items AS b
            LEFT JOIN phase3_boq_links AS links ON links.item_id = b.id::text
        )
        SELECT id, drawing_id, layer_name, block_name, linked, protected, protected_values,
               first_value(id) OVER (
                   PARTITION BY drawing_id, layer_name, block_name
                   ORDER BY protected DESC, linked DESC, updated_at DESC NULLS LAST, created_at DESC, id
               ) AS survivor_id
        FROM candidates
    """)
    op.execute("""
        DO $preflight$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM phase3_boq_rank WHERE protected
                GROUP BY drawing_id, layer_name, block_name
                HAVING count(DISTINCT protected_values) > 1
            ) THEN
                RAISE EXCEPTION 'Duplicate BOQ rows have conflicting protected values. Review those groups before migration.';
            END IF;
            IF EXISTS (SELECT 1 FROM phase3_boq_rank WHERE linked AND id <> survivor_id) THEN
                RAISE EXCEPTION 'A duplicate BOQ row is linked from a work list. Resolve or relink it before migration.';
            END IF;
        END; $preflight$
    """)
    op.execute("""
        CREATE TABLE boq_removed_duplicates_0005 (
            id uuid PRIMARY KEY,
            survivor_id uuid NOT NULL,
            row_data jsonb NOT NULL
        )
    """)
    op.execute("""
        INSERT INTO boq_removed_duplicates_0005 (id, survivor_id, row_data)
        SELECT b.id, ranks.survivor_id, to_jsonb(b)
        FROM boq_items AS b JOIN phase3_boq_rank AS ranks ON ranks.id = b.id
        WHERE ranks.id <> ranks.survivor_id
    """)
    op.execute("""
        DELETE FROM boq_items AS b USING boq_removed_duplicates_0005 AS archived
        WHERE b.id = archived.id
    """)

    op.create_unique_constraint("uq_boq_drawing_layer_block", "boq_items", ["drawing_id", "layer_name", "block_name"],
                                postgresql_nulls_not_distinct=True)
    op.create_unique_constraint("uq_drawings_project_content", "drawings", ["project_id", "content_sha256"])


def downgrade() -> None:
    op.drop_constraint("uq_drawings_project_content", "drawings", type_="unique")
    op.drop_constraint("uq_boq_drawing_layer_block", "boq_items", type_="unique")
    op.execute("""
        INSERT INTO boq_items
        SELECT (jsonb_populate_record(NULL::boq_items, archived.row_data)).*
        FROM boq_removed_duplicates_0005 AS archived
    """)
    op.drop_table("boq_removed_duplicates_0005")
    op.drop_column("boq_items", "user_set_unit_price")
    op.drop_column("boq_items", "user_modified_quantity")
    op.drop_column("drawings", "content_sha256")
