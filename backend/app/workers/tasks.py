from __future__ import annotations

import logging
import tempfile
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select

from app.db.models import (
    BoqItem,
    CadFileFormat,
    Drawing,
    DrawingStatus,
    EntityType,
    ExtractedEntity,
    Project,
)
from app.db.session import SyncSessionLocal
from app.services.ai_mapper import AiNormMapperService
from app.services.cad_input import CAD_INPUT_ERRORS, CAD_INPUT_ERROR_MESSAGE
from app.services.cad_parser import CadParserService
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
                parsed = parser.parse_dxf_file(dxf_local, confirmed_units=drawing.units_confirmed)

                # Upload lightweight render JSON for Frontend
                render_key = f"drawings/{drawing.id}/render.json"
                storage_service.upload_json(render_key, parsed.render_json)
                drawing.render_json_s3_key = render_key
                drawing.insunits = parsed.insunits
                drawing.unit_scale_to_m = Decimal(str(parsed.unit_scale_to_m))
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
                            geometry_meta={"sample_points_m": blk.sample_points_m},
                        )
                    )

                for poly in parsed.polyline_aggregates:
                    db.add(
                        ExtractedEntity(
                            drawing_id=drawing.id,
                            entity_type=EntityType.POLYLINE,
                            layer_name=poly.layer_name,
                            block_name=None,
                            quantity_count=poly.segment_count,
                            length_m=poly.total_length_m,
                            nearest_text=poly.nearest_text,
                            nearest_text_distance_m=poly.nearest_text_distance_m,
                            attributes={"segment_count": poly.segment_count},
                            geometry_meta={"bbox_m": poly.bbox_m},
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

        project = db.get(Project, drawing.project_id)
        if project is None:
            return {"status": "PROJECT_NOT_FOUND", "drawing_id": drawing_id}

        try:
            drawing.status = DrawingStatus.MAPPING
            db.commit()
            db.refresh(project, with_for_update=True)

            entities = list(
                db.execute(
                    select(ExtractedEntity).where(ExtractedEntity.drawing_id == drawing.id)
                )
                .scalars()
                .all()
            )

            elevations = ElevationConfig.from_dict(
                drawing.elevation_config
                or {
                    "ceiling_height_m": str(project.default_ceiling_height_m),
                    "switch_height_m": str(project.default_switch_height_m),
                    "socket_height_m": str(project.default_socket_height_m),
                    "panel_height_m": str(project.default_panel_height_m),
                }
            )

            mapper = AiNormMapperService()
            db.execute(delete(BoqItem).where(BoqItem.drawing_id == drawing.id))

            # Estimate drop point count from lighting/socket block counts for linear wiring
            total_lighting_blocks = sum(
                e.quantity_count
                for e in entities
                if e.entity_type == EntityType.BLOCK
                and any(
                    k in f"{e.layer_name} {e.block_name or ''}".lower()
                    for k in ("light", "den", "chieu_sang", "chieu sang", "switch", "cong_tac", "cong tac", "công tắc", "ct")
                )
            )
            total_socket_blocks = sum(
                e.quantity_count
                for e in entities
                if e.entity_type == EntityType.BLOCK
                and any(k in f"{e.layer_name} {e.block_name or ''}".lower() for k in ("socket", "power", "o_cam", "o cam", "oc"))
            )

            for entity in entities:
                norm, norm_code, source, sys_cat, confidence, reason = mapper.map_entity(
                    db=db,
                    entity=entity,
                    project_id=project.id,
                    pricing_date=project.pricing_date,
                    province_code=project.province_code,
                )
                entity.system_category = sys_cat

                drop_points = 0
                if entity.entity_type != EntityType.BLOCK:
                    if sys_cat.value == "POWER_SOCKET":
                        drop_points = total_socket_blocks
                    elif sys_cat.value == "LIGHTING":
                        drop_points = total_lighting_blocks

                qty_res = BoqCalculatorService.calculate_vertical_and_total(
                    entity_type=entity.entity_type.value,
                    system_category=sys_cat,
                    quantity_count=entity.quantity_count,
                    horizontal_length_m=entity.length_m,
                    elevations=elevations,
                    drop_points_count=drop_points,
                    layer_name=entity.layer_name,
                    nearest_text=entity.nearest_text,
                )

                cost_res = BoqCalculatorService.calculate_norm_costs(
                    db=db,
                    norm=norm,
                    total_qty=qty_res.total_qty,
                    province_code=project.province_code,
                    pricing_date=project.pricing_date,
                )

                desc = (
                    norm.name
                    if norm is not None
                    else f"{entity.layer_name} | {entity.block_name or 'Dây/Ống'} | {entity.nearest_text or ''}".strip(" |")
                )
                norm_unit = norm.unit if norm is not None else None
                unit = cad_quantity_unit(entity.entity_type, norm_unit)

                item = BoqItem(
                    drawing_id=drawing.id,
                    extracted_entity_id=entity.id,
                    system_category=sys_cat,
                    layer_name=entity.layer_name,
                    block_name=entity.block_name,
                    description=desc,
                    norm_id=norm.id if norm else None,
                    norm_unit=norm_unit,
                    norm_code=norm_code,
                    mapping_source=source,
                    ai_confidence=confidence,
                    ai_reason=reason,
                    unit=unit,
                    horizontal_qty=qty_res.horizontal_qty,
                    vertical_qty=qty_res.vertical_qty,
                    total_qty=qty_res.total_qty,
                    calculation_formula=qty_res.formula,
                    material_cost_state=cost_res.material_cost,
                    labor_cost_state=cost_res.labor_cost,
                    machine_cost_state=cost_res.machine_cost,
                    resource_breakdown=cost_res.resource_breakdown,
                )
                BoqCalculatorService.apply_quote_mode(item, project.quote_type)
                db.add(item)

            drawing.status = DrawingStatus.CALCULATED
            db.commit()
            return {"status": "CALCULATED", "drawing_id": drawing_id, "items": len(entities)}
        except Exception as exc:
            logger.exception("AI mapping & calculation failed for drawing %s", drawing_id)
            db.rollback()
            drawing.status = DrawingStatus.FAILED
            drawing.error_message = str(exc)
            db.commit()
            raise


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
