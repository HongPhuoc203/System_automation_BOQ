from __future__ import annotations

import json
import logging
import tempfile
import uuid
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Optional
from uuid import UUID

import ezdxf
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.db.models import BoqItem, CadFileFormat, CadOutlineRule, CadQuantityAudit, Drawing, DrawingStatus, EntityType, MappingMemory, NormCatalog, Project, QuoteType
from app.db.session import get_async_db
from app.schemas.boq import (
    DrawingStatusRead,
    DrawingDisciplineUpdate,
    CadBlockRuleEdit,
    CadOutlineRuleEdit,
    CadOutlineRuleRead,
    CadRouteRuleEdit,
    DrawingUnitsUpdate,
    ElevationConfigUpdate,
    ProjectCreate,
    ProjectModeUpdate,
    ProjectRead,
    SheetConfirmation,
    SheetEdit,
    SheetRead,
)
from app.services.cad_confirmation import parse_confirmed_drawing, update_confirmed_quantities
from app.services.cad_input import CAD_INPUT_ERRORS, CAD_INPUT_ERROR_MESSAGE
from app.services.cad_parser import CadParserService
from app.services.cad_schedule_reference import schedules_by_sheet
from app.services.cad_sheet_store import (effective_outline_rules, effective_rules, outline_rule_query, refresh_stored_sheet_metadata,
                                          rule_query, sheet_query, sheet_region)
from app.services.cad_sheets import scale_denominator
from app.services.calculator import BoqCalculatorService
from app.services.dwg_converter import convert_dwg_to_dxf
from app.services.storage import storage_service
from app.workers.tasks import map_and_calculate_boq_task, process_cad_drawing_task

router = APIRouter(tags=["Projects & Drawings"])
logger = logging.getLogger(__name__)


def open_uploaded_cad(filename: str, content: bytes, workspace: Path) -> Path:
    path = workspace / filename
    path.write_bytes(content)
    if path.suffix.lower() == ".dwg":
        return convert_dwg_to_dxf(path, workspace / "converted")
    return path


def validate_uploaded_cad(filename: str, content: bytes, workspace: Path) -> Path:
    path = open_uploaded_cad(filename, content, workspace)
    ezdxf.readfile(path)
    return path


async def reject_duplicate_drawing(db: AsyncSession, project_id: UUID, digest: str) -> None:
    duplicate = await db.scalar(select(Drawing).where(Drawing.project_id == project_id, Drawing.content_sha256 == digest))
    if duplicate is not None:
        raise HTTPException(409, f"Tệp này đã được tải lên dự án với tên {duplicate.filename}.")

    legacy = await db.scalars(select(Drawing).where(Drawing.project_id == project_id, Drawing.content_sha256.is_(None))
                              .order_by(Drawing.created_at, Drawing.id))
    for drawing in legacy:
        try:
            raw = await run_in_threadpool(storage_service.get_bytes, drawing.raw_s3_key)
        except Exception as exc:
            logger.exception("Could not verify the source file for drawing %s", drawing.id)
            raise HTTPException(503, "Không đọc được bản vẽ đã lưu để kiểm tra tệp trùng. Vui lòng thử lại.") from exc
        existing_digest = sha256(raw).hexdigest()
        if existing_digest == digest:
            raise HTTPException(409, f"Tệp này đã được tải lên dự án với tên {drawing.filename}.")


@router.post(
    "/projects",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
    summary="Tạo dự án mới (chọn chế độ STATE - Nhà nước hoặc PRIVATE - Tư nhân)",
)
async def create_project(
    payload: ProjectCreate,
    db: AsyncSession = Depends(get_async_db),
):
    if payload.quote_type == QuoteType.STATE and (
        "province_code" not in payload.model_fields_set
        or not payload.province_code.strip()
        or payload.pricing_date is None
    ):
        raise HTTPException(status_code=422, detail="Chọn mã tỉnh và ngày áp giá cho dự án Nhà nước.")
    existing = await db.execute(select(Project).where(Project.code == payload.code))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail=f"Project code '{payload.code}' already exists.")

    data = payload.model_dump(exclude_none=True, exclude_unset=True)
    if "province_code" in data:
        data["province_code"] = data["province_code"].strip()
    project = Project(**data)
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


@router.get("/projects", response_model=list[ProjectRead])
async def list_projects(
    quote_type: Optional[QuoteType] = Query(default=None),
    db: AsyncSession = Depends(get_async_db),
):
    stmt = select(Project)
    if quote_type is not None:
        stmt = stmt.where(Project.quote_type == quote_type)
    result = await db.execute(stmt.order_by(Project.created_at.desc()))
    return list(result.scalars().all())


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: UUID, db: AsyncSession = Depends(get_async_db)) -> Response:
    # Foreign keys cascade to drawings, BOQ and project-scoped mappings.
    await db.execute(delete(Project).where(Project.id == project_id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/projects/{project_id}", response_model=ProjectRead)
async def update_project_mode(
    project_id: UUID, payload: ProjectModeUpdate, db: AsyncSession = Depends(get_async_db)
):
    project = await db.get(Project, project_id, with_for_update=True)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    province = payload.province_code.strip() if payload.province_code is not None else project.province_code
    pricing_date = payload.pricing_date or project.pricing_date
    if not province or (payload.quote_type == QuoteType.STATE and not pricing_date):
        raise HTTPException(status_code=422, detail="Chọn mã tỉnh và ngày áp giá cho dự án Nhà nước.")

    context_changed = province != project.province_code or pricing_date != project.pricing_date
    items = await db.scalars(
        select(BoqItem).join(Drawing).where(Drawing.project_id == project_id).with_for_update(of=BoqItem)
    )
    for item in items:
        if context_changed and item.norm_id is not None:
            norm = await db.scalar(
                select(NormCatalog)
                .where(
                    NormCatalog.norm_code == item.norm_code,
                    NormCatalog.unit == (item.norm_unit or item.unit),
                    NormCatalog.effective_from <= pricing_date,
                    or_(NormCatalog.effective_to.is_(None), NormCatalog.effective_to >= pricing_date),
                    or_(NormCatalog.province_code.is_(None), NormCatalog.province_code == province),
                )
                .order_by(NormCatalog.province_code.is_(None), NormCatalog.effective_from.desc())
                .limit(1)
            )
            item.norm_id = norm.id if norm is not None else None
            item.norm_unit = norm.unit if norm is not None else None
            if norm is None:
                item.is_approved = False
                item.approved_by = None
                item.approved_at = None
            item.material_unit_price = None
            item.labor_unit_price = None
            cost = await db.run_sync(
                BoqCalculatorService.calculate_norm_costs,
                norm=norm,
                total_qty=item.total_qty,
                province_code=province,
                pricing_date=pricing_date,
            )
            BoqCalculatorService.store_state_cost(item, cost)
        BoqCalculatorService.apply_quote_mode(item, payload.quote_type)

    project.quote_type = payload.quote_type
    project.province_code = province
    project.pricing_date = pricing_date
    await db.commit()
    await db.refresh(project)
    return project


@router.get("/projects/{project_id}/drawings", response_model=list[DrawingStatusRead])
async def list_project_drawings(project_id: UUID, db: AsyncSession = Depends(get_async_db)):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    stmt = (
        select(Drawing)
        .where(Drawing.project_id == project_id)
        .order_by(Drawing.created_at.desc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post("/drawings/parse-preview", summary="Bóc tách thử file DWG hoặc DXF (không cần Celery/MinIO)")
async def parse_dxf_preview(
    file: UploadFile = File(..., description="File .dwg hoặc .dxf để bóc tách thử nghiệm"),
    unit_scale_override: Optional[float] = Query(
        default=None, gt=0, allow_inf_nan=False, description="Ghi đè hệ số đổi ra mét (VD: 0.001 nếu vẽ mm)"
    ),
):
    if not file.filename or Path(file.filename).suffix.lower() not in {".dxf", ".dwg"}:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file .dwg hoặc .dxf.")

    content = await file.read()
    try:
        with tempfile.TemporaryDirectory(prefix="cad_preview_") as tmpdir:
            tmp_path = await run_in_threadpool(open_uploaded_cad, Path(file.filename).name, content, Path(tmpdir))
            parsed = await run_in_threadpool(CadParserService().parse_dxf_file, tmp_path, unit_scale_override)
    except CAD_INPUT_ERRORS as exc:
        logger.exception("CAD preview failed for %s", file.filename)
        raise HTTPException(422, CAD_INPUT_ERROR_MESSAGE) from exc

    return {
        "filename": file.filename,
        "insunits": parsed.insunits,
        "unit_scale_to_m": parsed.unit_scale_to_m,
        "layers_found": parsed.layers_found,
        "stats": parsed.stats,
        "warnings": parsed.warnings,
        "sheets": parsed.sheets,
        "blocks": [
            {
                "layer_name": b.layer_name,
                "block_name": b.block_name,
                "quantity_count": b.quantity_count,
                "nearest_text": b.nearest_text,
                "nearest_text_distance_m": b.nearest_text_distance_m,
                "attributes": b.attributes,
            }
            for b in parsed.block_aggregates
        ],
        "polylines": [
            {
                "layer_name": p.layer_name,
                "segment_count": p.segment_count,
                "total_length_m": float(p.total_length_m),
                "nearest_text": p.nearest_text,
                "nearest_text_distance_m": p.nearest_text_distance_m,
                "bbox_m": p.bbox_m,
            }
            for p in parsed.polyline_aggregates
        ],
        "render_json_preview": {
            "bounds_m": parsed.render_json["bounds_m"],
            "blocks_count": len(parsed.render_json["blocks"]),
            "polylines_count": len(parsed.render_json["polylines"]),
            "texts_count": len(parsed.render_json["texts"]),
        },
    }


@router.post("/drawings/upload", response_model=DrawingStatusRead, status_code=status.HTTP_202_ACCEPTED)
async def upload_drawing(
    project_id: UUID = Form(...),
    floor_name: str = Form(default="Tầng 1"),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_async_db),
):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")

    ext = Path(file.filename).suffix.lower()
    if ext not in {".dxf", ".dwg"}:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file .dwg hoặc .dxf.")

    file_format = CadFileFormat.DWG if ext == ".dwg" else CadFileFormat.DXF
    drawing_id = uuid.uuid4()
    raw_bytes = await file.read()
    digest = sha256(raw_bytes).hexdigest()
    raw_s3_key = f"drawings/{drawing_id}/raw/{Path(file.filename).name}"
    dxf_s3_key = raw_s3_key
    with tempfile.TemporaryDirectory(prefix="cad_upload_") as tmpdir:
        try:
            dxf_path = await run_in_threadpool(validate_uploaded_cad, Path(file.filename).name, raw_bytes, Path(tmpdir))
        except CAD_INPUT_ERRORS as exc:
            logger.exception("CAD upload rejected for %s", file.filename)
            raise HTTPException(422, CAD_INPUT_ERROR_MESSAGE) from exc

        project = await db.get(Project, project_id, with_for_update=True, populate_existing=True)
        if project is None:
            raise HTTPException(404, "Project not found.")
        await reject_duplicate_drawing(db, project_id, digest)
        await run_in_threadpool(storage_service.upload_bytes, raw_s3_key, raw_bytes)
        if file_format == CadFileFormat.DWG:
            dxf_s3_key = f"drawings/{drawing_id}/converted/{dxf_path.name}"
            await run_in_threadpool(storage_service.upload_file, dxf_s3_key, dxf_path, content_type="application/dxf")

    drawing = Drawing(
        id=drawing_id,
        project_id=project.id,
        floor_name=floor_name,
        filename=Path(file.filename).name,
        file_format=file_format,
        raw_s3_key=raw_s3_key,
        content_sha256=digest,
        dxf_s3_key=dxf_s3_key,
        status=DrawingStatus.PENDING,
        elevation_config={
            "ceiling_height_m": str(project.default_ceiling_height_m),
            "fixture_mounting_height_m": "2.800",
            "switch_height_m": str(project.default_switch_height_m),
            "socket_height_m": str(project.default_socket_height_m),
            "panel_height_m": str(project.default_panel_height_m),
        },
    )
    db.add(drawing)
    await db.commit()

    task = process_cad_drawing_task.delay(str(drawing.id))
    drawing.celery_task_id = task.id
    await db.commit()
    await db.refresh(drawing)
    return drawing


@router.get("/drawings/{drawing_id}/status", response_model=DrawingStatusRead)
async def get_drawing_status(drawing_id: UUID, db: AsyncSession = Depends(get_async_db)):
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=404, detail="Drawing not found.")
    return drawing


@router.patch("/drawings/{drawing_id}/discipline", response_model=DrawingStatusRead)
async def update_drawing_discipline(drawing_id: UUID, payload: DrawingDisciplineUpdate, db: AsyncSession = Depends(get_async_db)):
    project = await db.scalar(select(Project).join(Drawing).where(Drawing.id == drawing_id).with_for_update(of=Project))
    drawing = await db.get(Drawing, drawing_id, with_for_update=True) if project is not None else None
    if drawing is None:
        raise HTTPException(404, "Drawing not found.")
    drawing.discipline_override = payload.discipline
    await db.commit()
    await db.refresh(drawing)
    return drawing


@router.patch("/drawings/{drawing_id}/units", response_model=DrawingStatusRead)
async def confirm_drawing_units(
    drawing_id: UUID, payload: DrawingUnitsUpdate, db: AsyncSession = Depends(get_async_db),
):
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(404, "Không tìm thấy bản vẽ.")
    project = await db.get(Project, drawing.project_id, with_for_update=True)
    drawing = await db.get(Drawing, drawing_id, with_for_update=True, populate_existing=True)
    if project is None or drawing is None:
        raise HTTPException(404, "Không tìm thấy bản vẽ.")
    if drawing.status != DrawingStatus.CALCULATED:
        raise HTTPException(409, "Chờ bản vẽ tính xong trước khi xác nhận đơn vị.")
    if drawing.units_confirmed == payload.units_confirmed:
        return drawing
    dxf_key = drawing.dxf_s3_key or (drawing.raw_s3_key if drawing.file_format == CadFileFormat.DXF else None)
    if not dxf_key:
        raise HTTPException(409, "Không tìm thấy DXF đã chuyển đổi để tính lại khối lượng.")

    try:
        refresh_metadata = not (drawing.parse_summary or {}).get("sheet_metadata_checked")
        if (drawing.parse_summary or {}).get("sheet_takeoff"):
            stored_sheets = list(await db.scalars(sheet_query(drawing.id)))
            rules = effective_rules(await db.scalars(rule_query(project.id)))
            outlines = effective_outline_rules(await db.scalars(outline_rule_query(project.id)))
        else:
            stored_sheets, rules, outlines = [], {}, {}
        parsed = await run_in_threadpool(parse_confirmed_drawing, dxf_key, payload.units_confirmed,
                                         sheets=[sheet_region(sheet) for sheet in stored_sheets], block_rules=rules,
                                         refresh_sheet_metadata=refresh_metadata,
                                         merged_route_layers=set(project.cad_merged_route_layers or []), outline_rules=outlines)
    except CAD_INPUT_ERRORS as exc:
        logger.exception("Could not remeasure drawing %s", drawing_id)
        raise HTTPException(422, CAD_INPUT_ERROR_MESSAGE) from exc
    try:
        await update_confirmed_quantities(db, drawing, project, parsed)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if refresh_metadata:
        refresh_stored_sheet_metadata(stored_sheets, parsed.sheets)
    schedules = schedules_by_sheet(parsed.schedules)
    for sheet in stored_sheets:
        sheet.schedules = schedules[str(sheet.id)]

    render_key = f"drawings/{drawing.id}/render-units-{payload.units_confirmed}.json"
    await run_in_threadpool(storage_service.upload_json, render_key, parsed.render_json)
    drawing.render_json_s3_key = render_key
    drawing.insunits = parsed.insunits
    drawing.units_confirmed = payload.units_confirmed
    drawing.unit_scale_to_m = Decimal(str(parsed.unit_scale_to_m))
    drawing.parse_summary = parsed.stats
    drawing.warnings = parsed.warnings
    await db.commit()
    await db.refresh(drawing)
    return drawing


@router.get("/drawings/{drawing_id}/cad-schedules", response_model=list[dict])
async def list_cad_schedules(drawing_id: UUID, db: AsyncSession = Depends(get_async_db)):
    if await db.get(Drawing, drawing_id) is None:
        raise HTTPException(404, "Không tìm thấy bản vẽ.")
    return [table for sheet in await db.scalars(sheet_query(drawing_id)) for table in sheet.schedules]


@router.get("/drawings/{drawing_id}/sheets", response_model=list[SheetRead])
async def list_sheets(drawing_id: UUID, db: AsyncSession = Depends(get_async_db)):
    if await db.get(Drawing, drawing_id) is None:
        raise HTTPException(404, "Không tìm thấy bản vẽ.")
    return list(await db.scalars(sheet_query(drawing_id)))


@router.post("/drawings/{drawing_id}/sheets/confirm", response_model=list[SheetRead])
async def confirm_sheets(drawing_id: UUID, payload: SheetConfirmation, db: AsyncSession = Depends(get_async_db)):
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(404, "Không tìm thấy bản vẽ.")
    await db.get(Project, drawing.project_id, with_for_update=True)
    drawing = await db.get(Drawing, drawing_id, with_for_update=True, populate_existing=True)
    if drawing is None:
        raise HTTPException(404, "Không tìm thấy bản vẽ.")
    if drawing.status != DrawingStatus.CALCULATED:
        raise HTTPException(409, "Chờ tính xong bản vẽ trước khi xác nhận tờ.")
    sheets = list(await db.scalars(sheet_query(drawing_id)))
    selected = [sheet for sheet in sheets if (sheet.included if payload.all_included else sheet.id == payload.sheet_id)]
    if not payload.all_included and not selected:
        raise HTTPException(404, "Không tìm thấy tờ bản vẽ.")
    for sheet in selected:
        sheet.confirmed = True
    await db.commit()
    return sheets


@router.patch("/drawings/{drawing_id}/sheets", response_model=DrawingStatusRead)
async def update_sheets(drawing_id: UUID, edits: list[SheetEdit], db: AsyncSession = Depends(get_async_db)):
    drawing = await db.get(Drawing, drawing_id, with_for_update=True)
    if drawing is None:
        raise HTTPException(404, "Không tìm thấy bản vẽ.")
    if drawing.status not in {DrawingStatus.CALCULATED, DrawingStatus.FAILED}:
        raise HTTPException(409, "Chờ bản vẽ xử lý xong trước khi tính lại theo tờ.")
    sheets = {sheet.id: sheet for sheet in await db.scalars(sheet_query(drawing_id))}
    if len({edit.id for edit in edits}) != len(edits) or any(edit.id not in sheets for edit in edits):
        raise HTTPException(422, "Có mã tờ trùng hoặc không thuộc bản vẽ.")
    for edit in edits:
        sheet = sheets[edit.id]
        if list(sheet.bounds) != list(edit.bounds):
            sheet.frame_corners = []
        if sheet.floor_guess != edit.floor_guess:
            sheet.floor_inferred = False
        if (tuple(sheet.bounds), sheet.floor_guess, sheet.workshop_guess, sheet.scale_text) != (
            edit.bounds, edit.floor_guess, edit.workshop_guess, edit.scale_text
        ):
            sheet.confirmed = False
        for name, value in edit.model_dump(exclude={"id", "confirmed"}, mode="json").items():
            setattr(sheet, name, value)
        sheet.scale_denominator = scale_denominator(edit.scale_text)
    drawing.status = DrawingStatus.PENDING
    drawing.error_message = None
    drawing.parse_summary = {**(drawing.parse_summary or {}), "sheet_recount_pending": True}
    await db.commit()
    try:
        drawing.celery_task_id = process_cad_drawing_task.delay(str(drawing_id)).id
    except Exception as exc:
        logger.exception("Could not enqueue sheet takeoff for %s", drawing_id)
        drawing.status = DrawingStatus.FAILED
        drawing.error_message = "Không thể đưa bản vẽ vào hàng chờ. Vui lòng thử tính lại."
        await db.commit()
        raise HTTPException(503, drawing.error_message) from exc
    await db.commit()
    await db.refresh(drawing)
    return drawing


@router.get("/projects/{project_id}/cad-route-rules", response_model=list[str])
async def list_cad_route_rules(project_id: UUID, db: AsyncSession = Depends(get_async_db)):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Không tìm thấy dự án.")
    return project.cad_merged_route_layers


@router.put("/projects/{project_id}/cad-route-rules", response_model=list[DrawingStatusRead])
async def save_cad_route_rule(project_id: UUID, payload: CadRouteRuleEdit, db: AsyncSession = Depends(get_async_db)):
    project = await db.get(Project, project_id, with_for_update=True)
    if project is None:
        raise HTTPException(404, "Không tìm thấy dự án.")
    layer = payload.layer_name
    if not layer.strip():
        raise HTTPException(422, "Cần chọn lớp tuyến CAD.")
    selected = set(project.cad_merged_route_layers or [])
    previous = layer in selected
    if previous == payload.use_merged:
        return []
    drawings = list(await db.scalars(select(Drawing).where(Drawing.project_id == project_id).order_by(Drawing.id).with_for_update()))
    if payload.use_merged:
        selected.add(layer)
    else:
        selected.discard(layer)
    project.cad_merged_route_layers = sorted(selected)
    db.add(CadQuantityAudit(project_id=project_id, action="route_length_rule", confirmed_by=payload.confirmed_by.strip(),
                            details={"layer": layer, "previous_use_merged": previous, "use_merged": payload.use_merged}))
    return await recount_quantity_rules(db, drawings)


async def recount_quantity_rules(db, drawings):
    if any(drawing.status not in {DrawingStatus.CALCULATED, DrawingStatus.FAILED} for drawing in drawings):
        raise HTTPException(409, "Chờ các bản vẽ xử lý xong trước khi đổi quy tắc chiều dài.")
    for drawing in drawings:
        drawing.status = DrawingStatus.PENDING
        drawing.error_message = None
        drawing.parse_summary = {**(drawing.parse_summary or {}), "sheet_recount_pending": True}
    await db.commit()
    for drawing in drawings:
        try:
            drawing.celery_task_id = process_cad_drawing_task.delay(str(drawing.id)).id
        except Exception:
            logger.exception("Could not enqueue quantity-rule recount for %s", drawing.id)
            drawing.status = DrawingStatus.FAILED
            drawing.error_message = "Không thể đưa bản vẽ vào hàng chờ. Vui lòng tính lại."
    await db.commit()
    for drawing in drawings:
        await db.refresh(drawing)
    return drawings


@router.get("/projects/{project_id}/cad-outline-rules", response_model=list[CadOutlineRuleRead])
async def list_cad_outline_rules(project_id: UUID, db: AsyncSession = Depends(get_async_db)):
    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Không tìm thấy dự án.")
    return [CadOutlineRuleRead(target_kind=row.target_kind, name=row.name, enabled=row.enabled,
                               scope="project" if row.project_id else "global") for row in await db.scalars(outline_rule_query(project_id))]


@router.put("/projects/{project_id}/cad-outline-rules", response_model=list[DrawingStatusRead])
async def save_cad_outline_rule(project_id: UUID, payload: CadOutlineRuleEdit, db: AsyncSession = Depends(get_async_db)):
    scope = project_id if payload.scope == "project" else None
    query = select(Project.id).order_by(Project.id).with_for_update()
    project_ids = list(await db.scalars(query.where(Project.id == scope) if scope else query))
    if project_id not in project_ids:
        raise HTTPException(404, "Không tìm thấy dự án.")
    name = payload.name.strip().casefold()
    rules = await db.scalars(outline_rule_query(project_id))
    previous = next((rule.enabled for rule in rules if rule.project_id == scope and rule.target_kind == payload.target_kind
                     and rule.name == name), None)
    if previous is payload.enabled:
        return []
    # A project rule overrides the global setting for the same target.
    overridden = select(CadOutlineRule.project_id).where(CadOutlineRule.project_id.is_not(None),
                    CadOutlineRule.target_kind == payload.target_kind, CadOutlineRule.name == name)
    affected = select(Drawing).where(Drawing.project_id.in_(project_ids))
    if scope is None:
        affected = affected.where(Drawing.project_id.not_in(overridden))
    drawings = list(await db.scalars(affected.order_by(Drawing.id).with_for_update()))
    stmt = insert(CadOutlineRule).values(project_id=scope, target_kind=payload.target_kind, name=name, enabled=payload.enabled)
    await db.execute(stmt.on_conflict_do_update(constraint="uq_cad_outline_rule", set_={"enabled": payload.enabled}))
    db.add(CadQuantityAudit(project_id=project_id, action="block_outline_rule", confirmed_by=payload.confirmed_by.strip(),
                            details={"scope": payload.scope, "target_kind": payload.target_kind, "name": name,
                                     "previous_enabled": previous, "enabled": payload.enabled}))
    return await recount_quantity_rules(db, drawings)


@router.get("/projects/{project_id}/cad-block-rules", response_model=list[CadBlockRuleEdit])
async def list_cad_block_rules(project_id: UUID, db: AsyncSession = Depends(get_async_db)):
    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Không tìm thấy dự án.")
    return [CadBlockRuleEdit(block_name=row.block_name, scope="global" if row.project_id is None else "project",
                             **row.cad_block_rule) for row in await db.scalars(rule_query(project_id))]


@router.put("/projects/{project_id}/cad-block-rules", response_model=CadBlockRuleEdit)
async def save_cad_block_rule(project_id: UUID, payload: CadBlockRuleEdit, db: AsyncSession = Depends(get_async_db)):
    if await db.get(Project, project_id, with_for_update=True) is None:
        raise HTTPException(404, "Không tìm thấy dự án.")
    rule = payload.model_dump(exclude={"block_name", "scope"}, exclude_none=True)
    if payload.action != "map":
        rule.pop("item_name", None)
    else:
        rule["item_name"] = payload.item_name.strip()
    stmt = insert(MappingMemory).values(
        project_id=project_id if payload.scope == "project" else None,
        entity_type=EntityType.BLOCK, layer_name="", block_name=payload.block_name.strip().casefold(),
        norm_code="", cad_block_rule=rule,
    ).on_conflict_do_update(index_elements=[MappingMemory.project_id, MappingMemory.block_name],
                            index_where=MappingMemory.cad_block_rule.is_not(None), set_={"cad_block_rule": rule})
    await db.execute(stmt)
    await db.commit()
    return payload


@router.patch("/drawings/{drawing_id}/elevations", response_model=DrawingStatusRead)
async def update_drawing_elevations(
    drawing_id: UUID,
    payload: ElevationConfigUpdate,
    db: AsyncSession = Depends(get_async_db),
):
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=404, detail="Drawing not found.")

    drawing.elevation_config = {
        "ceiling_height_m": str(payload.ceiling_height_m),
        "fixture_mounting_height_m": str(payload.fixture_mounting_height_m),
        "switch_height_m": str(payload.switch_height_m),
        "socket_height_m": str(payload.socket_height_m),
        "panel_height_m": str(payload.panel_height_m),
    }
    recalculate = payload.recalculate_immediately and drawing.status in {
        DrawingStatus.PARSED,
        DrawingStatus.MAPPED,
        DrawingStatus.CALCULATED,
    }
    if recalculate:
        drawing.status = DrawingStatus.MAPPING
    await db.commit()

    if recalculate:
        task = map_and_calculate_boq_task.delay(str(drawing.id))
        drawing.celery_task_id = task.id
        await db.commit()

    await db.refresh(drawing)
    return drawing


@router.get("/drawings/{drawing_id}/render-json")
async def get_drawing_render_json(drawing_id: UUID, db: AsyncSession = Depends(get_async_db)):
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=404, detail="Drawing not found.")
    if not drawing.render_json_s3_key:
        raise HTTPException(status_code=409, detail="Render JSON is not ready yet.")

    raw = storage_service.get_bytes(drawing.render_json_s3_key)
    payload = json.loads(raw.decode("utf-8"))
    payload["warnings"] = drawing.warnings
    return payload
