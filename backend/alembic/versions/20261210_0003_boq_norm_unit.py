"""Separate CAD quantity units from norm pricing units."""

from alembic import op
import sqlalchemy as sa


revision = "20261210_0003"
down_revision = "20261209_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("boq_items", sa.Column("norm_unit", sa.String(64), nullable=True))
    op.execute("""
        UPDATE boq_items AS b SET norm_unit = n.unit
        FROM norm_catalogs AS n WHERE b.norm_id = n.id
    """)

    op.execute("""
        WITH invalid AS (
            SELECT b.id, p.quote_type, e.entity_type,
                (b.material_unit_price IS NULL AND b.labor_unit_price IS NULL
                 AND NOT jsonb_path_exists(b.resource_breakdown,
                    '$.*[*].code ? (@ starts with "KB-")')) AS catalog_cost
            FROM boq_items AS b
            JOIN extracted_entities AS e ON e.id = b.extracted_entity_id
            JOIN drawings AS d ON d.id = b.drawing_id
            JOIN projects AS p ON p.id = d.project_id
            WHERE b.norm_id IS NOT NULL AND (
                (e.entity_type <> 'BLOCK' AND lower(btrim(b.norm_unit)) !~
                    '^([1-9][0-9]*[[:space:]]*)?(m|mét|met|md|m[.]d|m dài|mét dài)$')
                OR
                (e.entity_type = 'BLOCK' AND lower(btrim(b.norm_unit)) ~
                    '^([0-9]+[[:space:]]*)?(m|mét|met|md|m[.]d|m dài|mét dài|km|cm|mm|m[23²³]|kg)$')
            )
        )
        UPDATE boq_items AS b
        SET resource_breakdown =
                (CASE WHEN i.catalog_cost THEN '{"materials":[],"labor":[],"machines":[]}'::jsonb
                      ELSE b.resource_breakdown END)
                || jsonb_build_object('previous_unit_mapping', jsonb_build_object(
                    'norm_id', b.norm_id, 'norm_code', b.norm_code, 'norm_unit', b.norm_unit,
                    'quantity_unit', b.unit,
                    'approved', b.is_approved, 'approved_by', b.approved_by, 'approved_at', b.approved_at,
                    'mapping_source', b.mapping_source, 'ai_reason', b.ai_reason, 'ai_confidence', b.ai_confidence,
                    'resource_breakdown', b.resource_breakdown,
                    'material_cost', b.material_cost_state, 'labor_cost', b.labor_cost_state,
                    'machine_cost', b.machine_cost_state,
                    'active_material_cost', b.material_cost, 'active_labor_cost', b.labor_cost,
                    'active_machine_cost', b.machine_cost, 'active_total_cost', b.total_cost
                )),
            ai_reason = concat('Cần ghép lại: ', b.norm_code, ' (', b.norm_unit,
                              ') không phù hợp với loại đối tượng CAD.'),
            norm_id = NULL, norm_unit = NULL, norm_code = 'UNMAPPED', mapping_source = 'UNMAPPED',
            ai_confidence = 0, is_approved = false, approved_at = NULL, approved_by = NULL,
            unit = CASE WHEN i.entity_type = 'BLOCK' THEN 'cái' ELSE 'm' END,
            material_cost_state = CASE WHEN i.catalog_cost THEN 0 ELSE b.material_cost_state END,
            labor_cost_state = CASE WHEN i.catalog_cost THEN 0 ELSE b.labor_cost_state END,
            machine_cost_state = CASE WHEN i.catalog_cost THEN 0 ELSE b.machine_cost_state END,
            material_cost = CASE WHEN i.catalog_cost AND i.quote_type = 'STATE' THEN 0 ELSE b.material_cost END,
            labor_cost = CASE WHEN i.catalog_cost AND i.quote_type = 'STATE' THEN 0 ELSE b.labor_cost END,
            machine_cost = CASE WHEN i.catalog_cost AND i.quote_type = 'STATE' THEN 0 ELSE b.machine_cost END,
            total_cost = CASE WHEN i.catalog_cost AND i.quote_type = 'STATE' THEN 0 ELSE b.total_cost END
        FROM invalid AS i WHERE i.id = b.id
    """)

    # Values produced by the CAD worker are already metres or block counts.
    op.execute("""
        UPDATE boq_items AS b
        SET unit = CASE WHEN e.entity_type = 'BLOCK'
            THEN regexp_replace(btrim(b.unit), '^[0-9]+[[:space:]]*', '')
            ELSE 'm' END
        FROM extracted_entities AS e
        WHERE b.extracted_entity_id = e.id AND b.norm_id IS NOT NULL
          AND (e.entity_type <> 'BLOCK'
               OR b.unit ~ '^[[:space:]]*[1-9][0-9]*[[:space:]]*[^0-9[:space:]]')
    """)


def downgrade() -> None:
    op.drop_column("boq_items", "norm_unit")
