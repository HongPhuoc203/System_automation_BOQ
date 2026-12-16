from __future__ import annotations

import logging
import tempfile
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select

from app.core.config import settings
from app.db.models import (
    BoqItem,
    CadFileFormat,
    Drawing,
    DrawingStatus,
    EntityType,
    ExtractedEntity,
    Project,
    Sheet,
)
from app.db.session import SyncSessionLocal
from app.services.ai_mapper import AiNormMapperService
from app.services.cad_confirmation import parse_confirmed_drawing
from app.services.cad_input import CAD_INPUT_ERRORS, CAD_INPUT_ERROR_MESSAGE
from app.services.cad_parser import CadParserService
from app.services.cad_schedule_reference import check_schedule_reference, schedules_by_sheet
from app.services.cad_sheet_store import (
    apply_sheet_breakdown, effective_outline_rules, effective_rules, outline_rule_query, refresh_stored_sheet_metadata, rule_query, sheet_query, sheet_region,
    unconfirmed_repeat_labels,
)
from app.services.cad_vertical import drawing_drop_points
from app.services.calculator import BoqCalculatorService, ElevationConfig
from app.services.dwg_converter import convert_dwg_to_dxf
from app.services.storage import storage_service
from app.services.units import cad_quantity_unit
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, name="app.workers.tasks.process_cad_drawing_task", queue="cad_queue")
def process_cad_drawing_task(self, drawing_id: str) -> dict:
    """
    Queue 1 (cad_queue):
      1. Download raw DWG/DXF from MinIO
      2. Convert DWG -> DXF via ODA File Converter if needed
      3. Parse DXF using pure-Python CadParserService (ezdxf + shapely + rtree)
      4. Persist ExtractedEntity rows & upload lightweight render_json to MinIO
      5. Trigger Queue 2 (ai_queue) for semantic mapping & BOQ calculation
    """
    drawing_uuid = UUID(drawing_id)
    with SyncSessionLocal() as db:
        drawing = db.get(Drawing, drawing_uuid)
        if drawing is None:
            return {"status": "NOT_FOUND", "drawing_id": drawing_id}

        try:
            with tempfile.TemporaryDirectory(prefix="cad_job_") as tmpdir:
                tmp_path = Path(tmpdir)
                if drawing.dxf_s3_key:
                    dxf_local = tmp_path / "drawing.dxf"
                    storage_service.download_to_file(drawing.dxf_s3_key, dxf_local)
                elif drawing.file_format == CadFileFormat.DWG:
                    raw_local = tmp_path / drawing.filename
                    storage_service.download_to_file(drawing.raw_s3_key, raw_local)
                    drawing.status = DrawingStatus.CONVERTING
                    db.commit()
                    dxf_local = convert_dwg_to_dxf(raw_local, tmp_path / "dxf_out")
                    dxf_s3_key = f"drawings/{drawing.id}/converted/{dxf_local.name}"
                    storage_service.upload_file(dxf_s3_key, dxf_local, content_type="application/dxf")
                    drawing.dxf_s3_key = dxf_s3_key
                else:
                    dxf_local = tmp_path / drawing.filename
                    storage_service.download_to_file(drawing.raw_s3_key, dxf_local)
                    drawing.dxf_s3_key = drawing.raw_s3_key

                drawing.status = DrawingStatus.PARSING
                db.commit()

                parser = CadParserService()
                stored_sheets = list(db.scalars(sheet_query(drawing.id)))
                block_rules = effective_rules(db.scalars(rule_query(drawing.project_id)))
                outlines = effective_outline_rules(db.scalars(outline_rule_query(drawing.project_id)))
                project = db.get(Project, drawing.project_id)
                refresh_metadata = not (drawing.parse_summary or {}).get("sheet_metadata_checked")
                parsed = parser.parse_dxf_file(dxf_local, confirmed_units=drawing.units_confirmed,
                                               sheets=[sheet_region(sheet) for sheet in stored_sheets] or None,
                                               block_rules=block_rules, drawing_id=drawing.id,
                                               refresh_sheet_metadata=refresh_metadata,
                                               merged_route_layers=set(project.cad_merged_route_layers or []), outline_rules=outlines)
                schedules = schedules_by_sheet(parsed.schedules)
                if not stored_sheets:
                    for region in parsed.sheets:
                        db.add(Sheet(drawing_id=drawing.id, schedules=schedules[str(region.id)], **asdict(region)))
                elif refresh_metadata:
                    refresh_stored_sheet_metadata(stored_sheets, parsed.sheets)
                for sheet in stored_sheets:
                    sheet.schedules = schedules[str(sheet.id)]

                # Upload lightweight render JSON for Frontend
                render_key = f"drawings/{drawing.id}/render.json"
                storage_service.upload_json(render_key, parsed.render_json)
                drawing.render_json_s3_key = render_key
                drawing.insunits = parsed.insunits
                drawing.unit_scale_to_m = Decimal(str(parsed.unit_scale_to_m))
                if (drawing.parse_summary or {}).get("sheet_recount_pending"):
                    parsed.stats["sheet_recount_pending"] = True
                drawing.parse_summary = parsed.stats
                drawing.warnings = parsed.warnings
                drawing.error_message = None

                # Clear previous entities on re-run
                db.execute(delete(ExtractedEntity).where(ExtractedEntity.drawing_id == drawing.id))

                for blk in parsed.block_aggregates:
                    db.add(
                        ExtractedEntity(
                            drawing_id=drawing.id,
                            entity_type=EntityType.BLOCK,
                            layer_name=blk.layer_name,
                            block_name=blk.block_name,
                            quantity_count=blk.quantity_count,
                            length_m=Decimal("0.0000"),
                            nearest_text=blk.nearest_text,
                            nearest_text_distance_m=blk.nearest_text_distance_m,
                            attributes=blk.attributes,
                            geometry_meta={"sample_points_m": blk.sample_points_m,
                                           "vertical_layer_counts": blk.vertical_layer_counts,
                                           "vertical_tolerance_m": settings.CAD_VERTICAL_ASSOCIATION_TOLERANCE_M,
                                           "sheet_breakdown": blk.sheet_breakdown, "mapped_item": blk.mapped_item},
                        )
                    )

                for poly in parsed.polyline_aggregates:
                    db.add(
                        ExtractedEntity(
                            drawing_id=drawing.id,
                            entity_type=EntityType.POLYLINE,
                            layer_name=poly.layer_name,
                            block_name=poly.block_name,
                            quantity_count=poly.segment_count,
                            length_m=poly.total_length_m,
                            nearest_text=poly.nearest_text,
                            nearest_text_distance_m=poly.nearest_text_distance_m,
                            attributes={"segment_count": poly.segment_count},
                            geometry_meta={"bbox_m": poly.bbox_m, "sheet_breakdown": poly.sheet_breakdown,
                                           "mapped_item": f"Chiều dài theo đường viền block {poly.sheet_breakdown[0]['outline_source_block']}"
                                           if poly.block_name else None},
                        )
                    )

                drawing.status = DrawingStatus.PARSED
                db.commit()

            # Dispatch Queue 2 (ai_queue)
            next_task = map_and_calculate_boq_task.delay(str(drawing.id))
            drawing.celery_task_id = next_task.id
            db.commit()

            return {
                "status": "PARSED",
                "drawing_id": drawing_id,
                "next_task_id": next_task.id,
                "stats": parsed.stats,
                "warnings": parsed.warnings,
            }
        except Exception as exc:
            logger.exception("CAD processing failed for drawing %s", drawing_id)
            db.rollback()
            drawing.status = DrawingStatus.FAILED
            drawing.error_message = CAD_INPUT_ERROR_MESSAGE if isinstance(exc, CAD_INPUT_ERRORS) else str(exc)
            db.commit()
            raise


@celery_app.task(bind=True, name="app.workers.tasks.map_and_calculate_boq_task", queue="ai_queue")
def map_and_calculate_boq_task(self, drawing_id: str) -> dict:
    """
    Queue 2 (ai_queue):
      1. Match ExtractedEntities via MappingMemory -> pgvector RAG -> LiteLLM Structured Output
      2. Compute vertical drops (using manual elevation_config) & VL/NC/M costs in pure Python
      3. Save BoqItem rows
    """
    drawing_uuid = UUID(drawing_id)
    with SyncSessionLocal() as db:
        drawing = db.get(Drawing, drawing_uuid)
        if drawing is None:
            return {"status": "NOT_FOUND", "drawing_id": drawing_id}

        # Keep the same Project -> Drawing lock order as unit confirmation and BOQ edits.
        project = db.get(Project, drawing.project_id, with_for_update=True)
        if project is None:
            return {"status": "PROJECT_NOT_FOUND", "drawing_id": drawing_id}
        drawing = db.get(Drawing, drawing_uuid, with_for_update=True, populate_existing=True)
        if drawing is None:
            return {"status": "NOT_FOUND", "drawing_id": drawing_id}
        if drawing.status in {DrawingStatus.PENDING, DrawingStatus.CONVERTING, DrawingStatus.PARSING}:
            return {"status": drawing.status.value, "drawing_id": drawing_id}

        try:
            drawing.status = DrawingStatus.MAPPING
            entities = list(db.scalars(select(ExtractedEntity).where(ExtractedEntity.drawing_id == drawing.id)))
            existing_rows = list(db.scalars(
                select(BoqItem).where(BoqItem.drawing_id == drawing.id)
            ))
            items = {(item.layer_name, item.block_name): item for item in existing_rows}
            previously_deduplicated = {item.id for item in existing_rows
                                       if any(part.get("saved_count") for part in item.sheet_breakdown or [])}
            entity_keys = {(entity.layer_name, entity.block_name) for entity in entities}
            missing = items.keys() - entity_keys
            sheet_takeoff = (drawing.parse_summary or {}).get("sheet_takeoff", False)
            if len(items) != len(existing_rows) or len(entity_keys) != len(entities) or (missing and not sheet_takeoff):
                raise ValueError("Đối tượng CAD đã thay đổi hoặc trùng khóa. Cần kiểm tra các dòng BOQ trước khi tính lại.")
            for key in missing:
                items[key].sheet_excluded = True
                apply_sheet_breakdown(items[key], [])

            elevations = ElevationConfig.for_drawing(drawing, project)

            mapper = AiNormMapperService()
            for entity in entities:
                key = (entity.layer_name, entity.block_name)
                item = items.get(key)
                metadata = entity.geometry_meta or {}
                mapped_item = metadata.get("mapped_item")
                if item is None:
                    norm, norm_code, source, system, confidence, reason = mapper.map_entity(
                        db=db, entity=entity, project_id=project.id, pricing_date=project.pricing_date,
                        province_code=project.province_code,
                    )
                    item = BoqItem(
                        drawing_id=drawing.id, system_category=system, layer_name=entity.layer_name,
                        block_name=entity.block_name,
                        description=norm.name if norm is not None else (
                            f"{entity.layer_name} | {entity.block_name or 'Dây/Ống'} | {entity.nearest_text or ''}".strip(" |")
                        ),
                        norm_id=norm.id if norm is not None else None, norm_unit=norm.unit if norm is not None else None,
                        norm_code=norm_code, mapping_source=source, ai_confidence=confidence, ai_reason=reason,
                        unit=cad_quantity_unit(entity.entity_type, norm.unit if norm is not None else None),
                    )
                    db.add(item)
                    items[key] = item
                if mapped_item:
                    if item.cad_rule_previous_description is None:
                        item.cad_rule_previous_description = item.description
                    item.description = mapped_item
                elif item.cad_rule_previous_description is not None:
                    item.description = item.cad_rule_previous_description
                    item.cad_rule_previous_description = None
                item.sheet_excluded = False
                apply_sheet_breakdown(item, metadata.get("sheet_breakdown", []))
                entity.system_category = item.system_category
                item.extracted_entity_id = entity.id

            _load_missing_vertical_associations(drawing, entities)
            drop_points, vertical_warnings = drawing_drop_points(entities)
            drawing.warnings = [warning for warning in drawing.warnings or []
                                if warning["code"] != "VERTICAL_UNDETERMINED"] + vertical_warnings
            needs_sheets = any(item.cad_schedule_reference for item in items.values()) or any(
                warning["code"] == "REPEATED_ACROSS_SHEETS" for warning in drawing.warnings)
            review_sheets = list(db.scalars(sheet_query(drawing.id))) if needs_sheets else []
            tables = [table for sheet in review_sheets for table in sheet.schedules or []]

            for entity in entities:
                item = items[entity.layer_name, entity.block_name]
                qty_res = BoqCalculatorService.calculate_vertical_and_total(
                    entity_type=entity.entity_type.value,
                    system_category=item.system_category,
                    quantity_count=entity.quantity_count,
                    horizontal_length_m=entity.length_m,
                    elevations=elevations,
                    drop_points_count=drop_points[entity.layer_name] if entity.block_name is None else 0,
                    layer_name=entity.layer_name,
                    nearest_text=entity.nearest_text,
                )
                stale_schedule = check_schedule_reference(item, tables)
                if item.is_approved and not item.has_manual_quantity and (stale_schedule or (
                    item.total_qty != qty_res.total_qty
                    and (item.id in previously_deduplicated or unconfirmed_repeat_labels(item, drawing, review_sheets))
                )):
                    item.is_approved = False
                    item.approved_by = None
                    item.approved_at = None
                BoqCalculatorService.refresh_boq_quantities(db, item, project, qty_res)

            drawing.status = DrawingStatus.CALCULATED
            if (drawing.parse_summary or {}).get("sheet_recount_pending"):
                drawing.parse_summary = {key: value for key, value in drawing.parse_summary.items() if key != "sheet_recount_pending"}
            drawing.error_message = None
            db.commit()
            return {"status": "CALCULATED", "drawing_id": drawing_id, "items": len(entities)}
        except Exception as exc:
            logger.exception("AI mapping & calculation failed for drawing %s", drawing_id)
            db.rollback()
            drawing = db.get(Drawing, drawing_uuid, with_for_update=True, populate_existing=True)
            if drawing is not None and drawing.status in {DrawingStatus.PARSED, DrawingStatus.MAPPING, DrawingStatus.MAPPED}:
                drawing.status = DrawingStatus.FAILED
                drawing.error_message = str(exc)
                db.commit()
            raise


def _load_missing_vertical_associations(drawing: Drawing, entities: list[ExtractedEntity]) -> None:
    tolerance = settings.CAD_VERTICAL_ASSOCIATION_TOLERANCE_M
    missing = [entity for entity in entities if entity.entity_type == EntityType.BLOCK
               and (entity.geometry_meta or {}).get("vertical_tolerance_m") != tolerance]
    if not missing or not drawing.dxf_s3_key or (drawing.parse_summary or {}).get("sheet_takeoff"):
        return
    try:
        parsed = parse_confirmed_drawing(drawing.dxf_s3_key, drawing.units_confirmed)
    except Exception:
        logger.exception("Could not recover vertical geometry for drawing %s", drawing.id)
        return
    if Decimal(str(parsed.unit_scale_to_m)) != drawing.unit_scale_to_m:
        return
    blocks = {(block.layer_name, block.block_name): block for block in parsed.block_aggregates}
    for entity in missing:
        block = blocks.get((entity.layer_name, entity.block_name))
        if block is not None and block.quantity_count == entity.quantity_count:
            entity.geometry_meta = {**(entity.geometry_meta or {}), "vertical_layer_counts": block.vertical_layer_counts,
                                    "vertical_tolerance_m": tolerance}


@celery_app.task(bind=True, name="app.workers.tasks.ingest_historical_quote_task", queue="ai_queue")
def ingest_historical_quote_task(self, quote_id: str) -> dict:
    """
    Queue (ai_queue):
      1. Download historical Excel quote from MinIO
      2. Run QuoteKbService.ingest_historical_excel with quote.quote_type
      3. Store parsed HistoricalQuoteItem rows in PostgreSQL + pgvector
    """
    from app.db.models import HistoricalQuote
    from app.services.quote_kb_service import HistoricalQuoteMetadata, quote_kb_service

    quote_uuid = UUID(quote_id)
    with SyncSessionLocal() as db:
        quote = db.get(HistoricalQuote, quote_uuid)
        if quote is None:
            return {"status": "NOT_FOUND", "quote_id": quote_id}

        filename = Path(quote.file_path).name
        meta = HistoricalQuoteMetadata(
            project_name=quote.project_name,
            province_code=quote.province_code,
            quote_date=quote.quote_date,
            status=quote.status,
            quote_type=quote.quote_type,
            file_path=quote.file_path,
        )
        with tempfile.TemporaryDirectory(prefix="kb_quote_") as tmpdir:
            local_excel = Path(tmpdir) / filename
            storage_service.download_to_file(quote.file_path, local_excel)
            updated_quote = quote_kb_service.ingest_historical_excel(
                file_path=local_excel,
                quote_type=quote.quote_type,
                metadata=meta,
                db=db,
                quote_id=quote.id,
            )

        return {
            "status": updated_quote.ingest_status.value,
            "quote_id": quote_id,
            "quote_type": quote.quote_type.value,
        }
