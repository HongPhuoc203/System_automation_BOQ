-- RC checkout 3a73324ba70ab44d2bf4f39782e82946ffff5d68
-- Application bfc722a62277a1e7ad766a9d0e8acc26406aff46
-- Alembic runtime mande-backend sha256:9ee1abfb68ead4726e4131b5d78601423ebcbf6321cfbc9775793f1e483e5f3c
-- Offline preview. Recheck destination revision before applying.

BEGIN;

-- Running upgrade 20261210_0003 -> 20261213_0004

ALTER TABLE drawings ADD COLUMN units_confirmed INTEGER;

ALTER TABLE drawings ADD COLUMN warnings JSONB DEFAULT '[]'::jsonb NOT NULL;

CREATE TABLE cad_export_overrides (
    id UUID NOT NULL,
    project_id UUID NOT NULL,
    export_kind VARCHAR(32) NOT NULL,
    confirmed_by VARCHAR(128) NOT NULL,
    warnings JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_cad_export_overrides_project_id ON cad_export_overrides (project_id);

UPDATE alembic_version SET version_num='20261213_0004' WHERE alembic_version.version_num = '20261210_0003';

-- Running upgrade 20261213_0004 -> 20261215_0005

LOCK TABLE projects, drawings, boq_items IN SHARE ROW EXCLUSIVE MODE;

ALTER TABLE drawings ADD COLUMN content_sha256 VARCHAR(64);

ALTER TABLE boq_items ADD COLUMN user_modified_quantity BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE boq_items ADD COLUMN user_set_unit_price BOOLEAN DEFAULT false NOT NULL;

UPDATE boq_items SET user_modified_quantity = true
        WHERE coalesce(calculation_formula, '') LIKE 'Chỉnh tay%'
           OR total_qty <> horizontal_qty + vertical_qty;

UPDATE boq_items SET user_set_unit_price = true
        WHERE material_unit_price IS NOT NULL OR labor_unit_price IS NOT NULL
           OR market_material_price <> 0 OR market_labor_price <> 0;

CREATE TEMP TABLE phase3_boq_links ON COMMIT DROP AS
        SELECT DISTINCT cad.item_id
        FROM projects AS p
        CROSS JOIN LATERAL jsonb_array_elements(
            CASE WHEN jsonb_typeof(p.work_list) = 'array' THEN p.work_list ELSE '[]'::jsonb END
        ) AS entry(data)
        CROSS JOIN LATERAL jsonb_array_elements_text(
            CASE WHEN jsonb_typeof(entry.data #> '{decision,cad_ids}') = 'array'
                 THEN entry.data #> '{decision,cad_ids}' ELSE '[]'::jsonb END
        ) AS cad(item_id);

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
        FROM candidates;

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
        END; $preflight$;

CREATE TABLE boq_removed_duplicates_0005 (
            id uuid PRIMARY KEY,
            survivor_id uuid NOT NULL,
            row_data jsonb NOT NULL
        );

INSERT INTO boq_removed_duplicates_0005 (id, survivor_id, row_data)
        SELECT b.id, ranks.survivor_id, to_jsonb(b)
        FROM boq_items AS b JOIN phase3_boq_rank AS ranks ON ranks.id = b.id
        WHERE ranks.id <> ranks.survivor_id;

DELETE FROM boq_items AS b USING boq_removed_duplicates_0005 AS archived
        WHERE b.id = archived.id;

ALTER TABLE boq_items ADD CONSTRAINT uq_boq_drawing_layer_block UNIQUE NULLS NOT DISTINCT (drawing_id, layer_name, block_name);

ALTER TABLE drawings ADD CONSTRAINT uq_drawings_project_content UNIQUE (project_id, content_sha256);

UPDATE alembic_version SET version_num='20261215_0005' WHERE alembic_version.version_num = '20261213_0004';

-- Running upgrade 20261215_0005 -> 20261216_0006

CREATE TABLE cad_sheets (
    id UUID NOT NULL,
    drawing_id UUID NOT NULL,
    label VARCHAR(80) NOT NULL,
    caption TEXT NOT NULL,
    bounds JSONB NOT NULL,
    frame_handles JSONB DEFAULT '[]'::jsonb NOT NULL,
    type_guess VARCHAR(24) NOT NULL,
    discipline_guess VARCHAR(120),
    floor_guess VARCHAR(120),
    workshop_guess VARCHAR(120),
    scale_text VARCHAR(80),
    included BOOLEAN NOT NULL,
    confirmed BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(drawing_id) REFERENCES drawings (id) ON DELETE CASCADE
);

CREATE INDEX ix_cad_sheets_drawing_id ON cad_sheets (drawing_id);

ALTER TABLE boq_items ADD COLUMN sheet_id UUID;

ALTER TABLE boq_items ADD CONSTRAINT fk_boq_items_cad_sheet FOREIGN KEY(sheet_id) REFERENCES cad_sheets (id) ON DELETE SET NULL;

ALTER TABLE boq_items ADD COLUMN sheet_breakdown JSONB DEFAULT '[]'::jsonb NOT NULL;

ALTER TABLE boq_items ADD COLUMN sheet_excluded BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE boq_items ADD COLUMN cad_rule_previous_description TEXT;

ALTER TABLE mapping_memories ADD COLUMN cad_block_rule JSONB;

ALTER TABLE mapping_memories ALTER COLUMN norm_id DROP NOT NULL;

ALTER TABLE mapping_memories ADD CONSTRAINT ck_mapping_memory_norm_or_block_rule CHECK (norm_id IS NOT NULL OR cad_block_rule IS NOT NULL);

CREATE UNIQUE INDEX uq_mapping_memory_cad_block_rule ON mapping_memories (project_id, block_name) NULLS NOT DISTINCT WHERE cad_block_rule IS NOT NULL;

UPDATE alembic_version SET version_num='20261216_0006' WHERE alembic_version.version_num = '20261215_0005';

-- Running upgrade 20261216_0006 -> 20261216_0007

ALTER TABLE cad_sheets ADD COLUMN scale_denominator INTEGER;

ALTER TABLE cad_sheets ADD COLUMN floor_inferred BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE cad_sheets ADD COLUMN detail_scale_denominators JSONB DEFAULT '[]'::jsonb NOT NULL;

ALTER TABLE cad_sheets ADD COLUMN frame_corners JSONB DEFAULT '[]'::jsonb NOT NULL;

UPDATE alembic_version SET version_num='20261216_0007' WHERE alembic_version.version_num = '20261216_0006';

-- Running upgrade 20261216_0007 -> 20261216_0008

ALTER TABLE projects ADD COLUMN cad_merged_route_layers JSONB DEFAULT '[]'::jsonb NOT NULL;

CREATE TABLE cad_quantity_audits (
    id UUID NOT NULL,
    project_id UUID NOT NULL,
    action VARCHAR(32) NOT NULL,
    confirmed_by VARCHAR(128) NOT NULL,
    details JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id)
);

CREATE INDEX ix_cad_quantity_audits_project_id ON cad_quantity_audits (project_id);

UPDATE alembic_version SET version_num='20261216_0008' WHERE alembic_version.version_num = '20261216_0007';

-- Running upgrade 20261216_0008 -> 20261216_0009

ALTER TABLE cad_sheets ADD COLUMN schedules JSONB DEFAULT '[]'::jsonb NOT NULL;

ALTER TABLE boq_items ADD COLUMN cad_schedule_reference JSONB;

UPDATE alembic_version SET version_num='20261216_0009' WHERE alembic_version.version_num = '20261216_0008';

-- Running upgrade 20261216_0009 -> 20261216_0010

CREATE TABLE cad_outline_rules (
    id UUID NOT NULL,
    project_id UUID,
    target_kind VARCHAR(8) NOT NULL,
    name VARCHAR(255) NOT NULL,
    enabled BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_cad_outline_rule UNIQUE NULLS NOT DISTINCT (project_id, target_kind, name),
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

UPDATE alembic_version SET version_num='20261216_0010' WHERE alembic_version.version_num = '20261216_0009';

-- Running upgrade 20261216_0010 -> 20261217_0011

ALTER TABLE drawings ADD COLUMN discipline_override VARCHAR(12);

ALTER TABLE drawings ADD CONSTRAINT ck_drawings_discipline_override CHECK (discipline_override IN ('electrical', 'plumbing', 'hvac', 'other'));

ALTER TABLE projects ADD COLUMN cad_repeat_decisions JSONB;

UPDATE alembic_version SET version_num='20261217_0011' WHERE alembic_version.version_num = '20261216_0010';

-- Running upgrade 20261217_0011 -> 20261218_0012

CREATE TABLE work_list_mapping_memories (
    key VARCHAR(64) NOT NULL,
    cad_signature TEXT NOT NULL,
    line_signature TEXT NOT NULL,
    unit VARCHAR(64) NOT NULL,
    project_evidence JSONB NOT NULL,
    last_project VARCHAR(255) NOT NULL,
    PRIMARY KEY (key)
);

CREATE INDEX ix_work_list_mapping_memories_cad_signature ON work_list_mapping_memories (cad_signature);

UPDATE alembic_version SET version_num='20261218_0012' WHERE alembic_version.version_num = '20261217_0011';

COMMIT;
