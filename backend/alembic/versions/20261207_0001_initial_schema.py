"""Initial schema with State/Private quote types and Historical Quote Knowledge Base

Revision ID: 20261207_0001
Revises:
Create Date: 2026-12-07 13:45:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "20261207_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # 1. projects
    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("quote_type", sa.String(length=16), nullable=False, server_default="STATE"),
        sa.Column("province_code", sa.String(length=16), nullable=False, server_default="79"),
        sa.Column("pricing_date", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False),
        sa.Column("default_ceiling_height_m", sa.Numeric(precision=8, scale=3), nullable=False, server_default="3.200"),
        sa.Column("default_switch_height_m", sa.Numeric(precision=8, scale=3), nullable=False, server_default="1.400"),
        sa.Column("default_socket_height_m", sa.Numeric(precision=8, scale=3), nullable=False, server_default="0.400"),
        sa.Column("default_panel_height_m", sa.Numeric(precision=8, scale=3), nullable=False, server_default="1.600"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_projects_code", "projects", ["code"], unique=True)
    op.create_index("ix_projects_quote_type", "projects", ["quote_type"], unique=False)
    op.create_index("ix_projects_province_code", "projects", ["province_code"], unique=False)

    # 2. drawings
    op.create_table(
        "drawings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("floor_name", sa.String(length=128), nullable=False, server_default="Tầng 1"),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=16), nullable=False),
        sa.Column("raw_s3_key", sa.String(length=512), nullable=False),
        sa.Column("dxf_s3_key", sa.String(length=512), nullable=True),
        sa.Column("render_json_s3_key", sa.String(length=512), nullable=True),
        sa.Column("excel_s3_key", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("insunits", sa.Integer(), nullable=True),
        sa.Column("unit_scale_to_m", sa.Numeric(precision=12, scale=6), nullable=False, server_default="0.001000"),
        sa.Column("elevation_config", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("parse_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drawings_project_id", "drawings", ["project_id"], unique=False)
    op.create_index("ix_drawings_status", "drawings", ["status"], unique=False)

    # 3. extracted_entities
    op.create_table(
        "extracted_entities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("drawing_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("layer_name", sa.String(length=255), nullable=False),
        sa.Column("block_name", sa.String(length=255), nullable=True),
        sa.Column("system_category", sa.String(length=32), nullable=False, server_default="UNKNOWN"),
        sa.Column("region_label", sa.String(length=128), nullable=True),
        sa.Column("quantity_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("length_m", sa.Numeric(precision=14, scale=4), nullable=False, server_default="0.0000"),
        sa.Column("nearest_text", sa.Text(), nullable=True),
        sa.Column("nearest_text_distance_m", sa.Float(), nullable=True),
        sa.Column("attributes", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("geometry_meta", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["drawing_id"], ["drawings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_extracted_entities_drawing_id", "extracted_entities", ["drawing_id"], unique=False)
    op.create_index("ix_extracted_entities_entity_type", "extracted_entities", ["entity_type"], unique=False)
    op.create_index("ix_extracted_entities_layer_name", "extracted_entities", ["layer_name"], unique=False)
    op.create_index("ix_extracted_entities_block_name", "extracted_entities", ["block_name"], unique=False)

    # 4. norm_catalogs
    op.create_table(
        "norm_catalogs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("norm_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(length=64), nullable=False),
        sa.Column("appendix_ref", sa.String(length=128), nullable=False),
        sa.Column("category", sa.String(length=128), nullable=False),
        sa.Column("work_content", sa.Text(), nullable=True),
        sa.Column("material_norms", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("labor_norms", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("machine_norms", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("province_code", sa.String(length=16), nullable=True),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True),
        sa.Column("embedding", Vector(1536), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("norm_code", "effective_from", "province_code", name="uq_norm_code_effective_province"),
    )
    op.create_index("ix_norm_catalogs_norm_code", "norm_catalogs", ["norm_code"], unique=False)
    op.create_index("ix_norm_catalogs_appendix_ref", "norm_catalogs", ["appendix_ref"], unique=False)
    op.create_index("ix_norm_catalogs_category", "norm_catalogs", ["category"], unique=False)
    op.create_index("ix_norm_catalog_validity", "norm_catalogs", ["effective_from", "effective_to", "province_code"], unique=False)
    op.create_index("ix_norm_catalog_search_vector", "norm_catalogs", ["search_vector"], unique=False, postgresql_using="gin")
    op.create_index(
        "ix_norm_catalog_embedding_hnsw",
        "norm_catalogs",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    # 5. unit_prices
    op.create_table(
        "unit_prices",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_code", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=16), nullable=False),
        sa.Column("resource_name", sa.String(length=255), nullable=False),
        sa.Column("unit", sa.String(length=64), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("province_code", sa.String(length=16), nullable=False),
        sa.Column("price_source", sa.String(length=255), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resource_code", "province_code", "effective_from", name="uq_unit_price_resource_province_effective"),
    )
    op.create_index("ix_unit_prices_resource_code", "unit_prices", ["resource_code"], unique=False)
    op.create_index("ix_unit_prices_resource_type", "unit_prices", ["resource_type"], unique=False)
    op.create_index("ix_unit_prices_province_code", "unit_prices", ["province_code"], unique=False)
    op.create_index("ix_unit_price_lookup", "unit_prices", ["resource_code", "province_code", "effective_from", "effective_to"], unique=False)

    # 6. historical_quotes & historical_quote_items
    op.create_table(
        "historical_quotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_name", sa.String(length=255), nullable=False),
        sa.Column("province_code", sa.String(length=16), nullable=False, server_default="79"),
        sa.Column("quote_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="REFERENCE"),
        sa.Column("quote_type", sa.String(length=16), nullable=False, server_default="PRIVATE"),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("ingest_status", sa.String(length=24), nullable=False, server_default="PENDING"),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_historical_quotes_project_name", "historical_quotes", ["project_name"], unique=False)
    op.create_index("ix_historical_quotes_province_code", "historical_quotes", ["province_code"], unique=False)
    op.create_index("ix_historical_quotes_quote_date", "historical_quotes", ["quote_date"], unique=False)
    op.create_index("ix_historical_quotes_status", "historical_quotes", ["status"], unique=False)
    op.create_index("ix_historical_quotes_quote_type", "historical_quotes", ["quote_type"], unique=False)
    op.create_index("ix_historical_quotes_ingest_status", "historical_quotes", ["ingest_status"], unique=False)

    op.create_table(
        "historical_quote_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("quote_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("system_type", sa.String(length=128), nullable=True),
        sa.Column("norm_code", sa.String(length=64), nullable=True),
        sa.Column("item_name", sa.Text(), nullable=False),
        sa.Column("specification", sa.Text(), nullable=True),
        sa.Column("brand_origin", sa.String(length=255), nullable=True),
        sa.Column("unit", sa.String(length=64), nullable=True),
        sa.Column("material_unit_price", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("labor_unit_price", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("machine_unit_price", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True),
        sa.Column("embedding", Vector(1536), nullable=True),
        sa.Column("raw_row_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.ForeignKeyConstraint(["quote_id"], ["historical_quotes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_historical_quote_items_quote_id", "historical_quote_items", ["quote_id"], unique=False)
    op.create_index("ix_historical_quote_items_system_type", "historical_quote_items", ["system_type"], unique=False)
    op.create_index("ix_historical_quote_items_norm_code", "historical_quote_items", ["norm_code"], unique=False)
    op.create_index("ix_historical_quote_items_unit", "historical_quote_items", ["unit"], unique=False)
    op.create_index("ix_historical_quote_items_search_vector", "historical_quote_items", ["search_vector"], unique=False, postgresql_using="gin")
    op.create_index(
        "ix_historical_quote_items_embedding_hnsw",
        "historical_quote_items",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    # 7. boq_items
    op.create_table(
        "boq_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("drawing_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("extracted_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("system_category", sa.String(length=32), nullable=False, server_default="UNKNOWN"),
        sa.Column("layer_name", sa.String(length=255), nullable=False),
        sa.Column("block_name", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("specification", sa.Text(), nullable=True),
        sa.Column("brand_origin", sa.String(length=255), nullable=True),
        sa.Column("norm_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("norm_code", sa.String(length=64), nullable=False, server_default="UNMAPPED"),
        sa.Column("source_kb_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("mapping_source", sa.String(length=24), nullable=False, server_default="UNMAPPED"),
        sa.Column("ai_confidence", sa.Float(), nullable=True),
        sa.Column("ai_reason", sa.Text(), nullable=True),
        sa.Column("unit", sa.String(length=64), nullable=False, server_default="cái"),
        sa.Column("horizontal_qty", sa.Numeric(precision=14, scale=4), nullable=False, server_default="0.0000"),
        sa.Column("vertical_qty", sa.Numeric(precision=14, scale=4), nullable=False, server_default="0.0000"),
        sa.Column("total_qty", sa.Numeric(precision=14, scale=4), nullable=False, server_default="0.0000"),
        sa.Column("calculation_formula", sa.Text(), nullable=True),
        sa.Column("material_unit_price", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("labor_unit_price", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("market_material_price", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("market_labor_price", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("material_cost_state", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("labor_cost_state", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("machine_cost_state", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("material_cost", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("labor_cost", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("machine_cost", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("total_cost", sa.Numeric(precision=18, scale=2), nullable=False, server_default="0.00"),
        sa.Column("resource_breakdown", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("approved_by", sa.String(length=128), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["drawing_id"], ["drawings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["extracted_entity_id"], ["extracted_entities.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["norm_id"], ["norm_catalogs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_kb_item_id"], ["historical_quote_items.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_boq_items_drawing_id", "boq_items", ["drawing_id"], unique=False)
    op.create_index("ix_boq_items_norm_code", "boq_items", ["norm_code"], unique=False)

    # 8. mapping_memories
    op.create_table(
        "mapping_memories",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("layer_name", sa.String(length=255), nullable=False),
        sa.Column("block_name", sa.String(length=255), nullable=True),
        sa.Column("text_pattern", sa.String(length=255), nullable=True),
        sa.Column("norm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("norm_code", sa.String(length=64), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["norm_id"], ["norm_catalogs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mapping_memories_project_id", "mapping_memories", ["project_id"], unique=False)
    op.create_index("ix_mapping_memories_layer_name", "mapping_memories", ["layer_name"], unique=False)
    op.create_index("ix_mapping_memories_block_name", "mapping_memories", ["block_name"], unique=False)
    op.create_index("ix_mapping_memories_norm_code", "mapping_memories", ["norm_code"], unique=False)
    op.create_index("ix_mapping_memory_lookup", "mapping_memories", ["project_id", "entity_type", "layer_name", "block_name"], unique=False)


def downgrade() -> None:
    op.drop_table("mapping_memories")
    op.drop_table("boq_items")
    op.drop_table("historical_quote_items")
    op.drop_table("historical_quotes")
    op.drop_table("unit_prices")
    op.drop_table("norm_catalogs")
    op.drop_table("extracted_entities")
    op.drop_table("drawings")
    op.drop_table("projects")
