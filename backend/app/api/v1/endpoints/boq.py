from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    BoqItem,
    CadExportOverride,
    CadQuantityAudit,
    Drawing,
    DrawingStatus,
    ExtractedEntity,
    HistoricalQuoteItem,
    MappingMemory,
    MappingSource,
    NormCatalog,
    Project,
    QuoteType,
)
from app.db.session import get_async_db
from app.schemas.boq import ApproveBoqRequest, BoqItemRead, BoqItemUpdate, CadScheduleSelection, CommercialQuoteOptions, ProjectRepeatReview
from app.services.cad_schedule_reference import schedule_comparison, schedule_reference, schedule_review_reason
from app.services.cad_sheet_store import sheet_query, unconfirmed_repeat_labels
from app.services.cad_warnings import project_domain_warning, warning_applies
from app.services.calculator import BoqCalculatorService, QuantityCalcResult
from app.services.excel_exporter import excel_exporter_service
from app.services.project_cad import load_project_cad
from app.services.units import cad_quantity_unit, is_compatible_cad_unit, norm_quantity_divisor
from app.services.work_list import project_quote_rows, row_role

router = APIRouter(tags=["BOQ & Excel Export"])


async def get_boq_item_for_update(db: AsyncSession, item_id: UUID) -> tuple[BoqItem, Project]:
    project = await db.scalar(
        select(Project)
        .join(Drawing, Drawing.project_id == Project.id)
        .join(BoqItem, BoqItem.drawing_id == Drawing.id)
        .where(BoqItem.id == item_id)
        .with_for_update(of=Project)
    )
    item = await db.get(BoqItem, item_id, with_for_update=True) if project is not None else None
    if item is None or project is None:
        raise HTTPException(status_code=404, detail="BOQ item not found.")
    return item, project


def check_cad_unit(entity: ExtractedEntity | None, unit: str) -> None:
    if entity is not None and not is_compatible_cad_unit(entity.entity_type, unit):
        expected = cad_quantity_unit(entity.entity_type)
        raise HTTPException(422, f"Đơn vị {unit!r} không phù hợp với khối lượng CAD ({expected}).")


async def load_review_sheets(db, drawing):
    if drawing is not None and any(warning["code"] == "REPEATED_ACROSS_SHEETS" for warning in drawing.warnings or []):
        return list(await db.scalars(sheet_query(drawing.id)))
    return []


def sheet_review_message(labels):
    return f"Xác nhận tờ {', '.join(labels)} trước khi duyệt khối lượng đã gộp trùng."


def boq_with_cad_review(item: BoqItem, drawing: Drawing | None, sheets=()) -> BoqItemRead:
    output = BoqItemRead.model_validate(item)
    if item.sheet_breakdown:
        output.sheet_breakdown = [{key: value for key, value in part.items() if key != "count_positions_m"}
                                  for part in item.sheet_breakdown]
    if drawing is None:
        return output
    comparison = schedule_comparison(item)
    output = output.model_copy(update={"schedule_comparison": comparison}) if comparison else output
    reasons = []
    unconfirmed = unconfirmed_repeat_labels(item, drawing, sheets)
    if drawing.units_confirmed is None:
        reasons.append("Xác nhận đơn vị bản vẽ trước khi duyệt khối lượng CAD.")
    if unconfirmed:
        reasons.append(sheet_review_message(unconfirmed))
    if reasons:
        return output.model_copy(update={"is_approved": False, "approved_by": None, "cad_review_required": True,
                                         "cad_review_reasons": reasons})
    if not item.is_approved:
        reasons.extend(dict.fromkeys(warning["message"] for warning in drawing.warnings or []
                                     if warning_applies(warning, item.layer_name, item.block_name)))
        if reason := schedule_review_reason(comparison):
            reasons.append(reason)
    return output.model_copy(update={"cad_review_required": bool(reasons), "cad_review_reasons": reasons})


@router.get("/drawings/{drawing_id}/boq", response_model=list[BoqItemRead])
async def get_drawing_boq(drawing_id: UUID, db: AsyncSession = Depends(get_async_db)):
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=404, detail="Drawing not found.")

    project = await db.get(Project, drawing.project_id)
    drawings, items, reductions, reviews = await load_project_cad(db, project)
    return await project_boq_views(db, drawings, [item for item in items if item.drawing_id == drawing_id], reductions, reviews)


async def project_boq_views(db, drawings, items, reductions, reviews):
    reasons = {}
    for review in reviews:
        message = (f"Cần rà soát block {review['block']} lặp giữa các bản vẽ."
                   if review["code"] == "REPEATED_ACROSS_DRAWINGS"
                   else f"Cần tính lại các bản vẽ chứa block {review['block']} để đối chiếu vị trí.")
        for member in review["members"]:
            for row_id in member["row_ids"]:
                reasons.setdefault(row_id, []).append(message)
    sheets = {}
    output = []
    for item in items:
        drawing = drawings[item.drawing_id]
        if drawing.id not in sheets:
            sheets[drawing.id] = await load_review_sheets(db, drawing)
        view = boq_with_cad_review(item, drawing, sheets[drawing.id])
        view.project_suppressions = reductions.get(item.id, [])
        if str(item.id) in reasons:
            view.cad_review_required = True
            view.cad_review_reasons += reasons[str(item.id)]
            view.is_approved, view.approved_by = False, None
        output.append(view)
    return output


@router.get("/projects/{project_id}/boq", response_model=list[BoqItemRead])
async def get_project_boq(project_id: UUID, db: AsyncSession = Depends(get_async_db)):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    drawings, items, reductions, reviews = await load_project_cad(db, project)
    return await project_boq_views(db, drawings, items, reductions, reviews)


@router.get("/projects/{project_id}/cad-review")
async def get_project_cad_review(project_id: UUID, db: AsyncSession = Depends(get_async_db)):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    drawings, _, _, reviews = await load_project_cad(db, project)
    return {"repeats": reviews, "domain_warning": project_domain_warning(drawings.values())}


@router.post("/projects/{project_id}/cad-repeat-review", status_code=204)
async def review_project_repeat(project_id: UUID, payload: ProjectRepeatReview, db: AsyncSession = Depends(get_async_db)):
    project = await db.get(Project, project_id, with_for_update=True)
    if project is None:
        raise HTTPException(404, "Project not found.")
    _, _, _, reviews = await load_project_cad(db, project)
    review = next((entry for entry in reviews if entry.get("id") == payload.review_id), None)
    keep = str(payload.keep)
    decisions = project.cad_repeat_decisions or {}
    if review is None and decisions.get(payload.review_id) == keep:
        return Response(status_code=204)
    if review is None or (keep != "keep_both" and not any(member["drawing_id"] == keep for member in review["members"])):
        raise HTTPException(409, "Kết quả đối chiếu đã thay đổi. Tải lại trước khi xác nhận.")
    project.cad_repeat_decisions = {**decisions, payload.review_id: keep}
    db.add(CadQuantityAudit(project_id=project_id, action="cross_drawing_repeat", confirmed_by=payload.confirmed_by.strip(),
                            details={"review": review, "keep": keep}))
    await db.commit()
    return Response(status_code=204)


@router.put("/boq/{boq_item_id}/cad-schedule", response_model=BoqItemRead)
async def select_cad_schedule(boq_item_id: UUID, payload: CadScheduleSelection, db: AsyncSession = Depends(get_async_db)):
    item, project = await get_boq_item_for_update(db, boq_item_id)
    drawing = await db.get(Drawing, item.drawing_id, with_for_update=True)
    if drawing.status != DrawingStatus.CALCULATED or item.sheet_excluded:
        raise HTTPException(409, "Chờ bản vẽ tính xong và chọn dòng BOQ đang bốc tách.")
    sheets = list(await db.scalars(sheet_query(drawing.id)))
    previous = item.cad_schedule_reference
    plan_formula = (previous or {}).get("plan_formula") or item.calculation_formula or "Khối lượng mặt bằng"
    reference = None
    if payload.table_id is not None:
        reference = schedule_reference([table for sheet in sheets for table in sheet.schedules], str(payload.table_id),
                                       payload.row_id, payload.column, item)
        if reference is None:
            raise HTTPException(422, "Ô đã chọn không có số liệu chắc chắn trong bản vẽ này.")
        if payload.use_schedule and (not reference["compatible"] or item.has_manual_quantity):
            raise HTTPException(409, "Chỉ dùng ô có đơn vị phù hợp và dòng BOQ chưa chỉnh tay khối lượng.")
        reference.update(use_schedule=payload.use_schedule, plan_formula=plan_formula)
    if reference == previous:
        return boq_with_cad_review(item, drawing, sheets)

    item.cad_schedule_reference = reference
    previous_applied = bool((previous or {}).get("use_schedule"))
    if payload.use_schedule or previous_applied:
        quantities = QuantityCalcResult(item.horizontal_qty, item.vertical_qty, item.horizontal_qty + item.vertical_qty, plan_formula)
        await db.run_sync(BoqCalculatorService.refresh_boq_quantities, item=item, project=project, quantities=quantities)
    if payload.use_schedule or previous_applied or schedule_review_reason(schedule_comparison(item)):
        item.is_approved, item.approved_by, item.approved_at = False, None, None
    db.add(CadQuantityAudit(project_id=project.id, action="schedule_reference", confirmed_by=payload.confirmed_by.strip(),
                            details={"drawing_id": str(drawing.id), "boq_id": str(item.id), "previous": previous, "selection": reference}))
    await db.commit()
    await db.refresh(item)
    return boq_with_cad_review(item, drawing, sheets)


@router.post("/boq/{boq_item_id}/approve", response_model=BoqItemRead)
async def approve_boq_item(
    boq_item_id: UUID,
    payload: ApproveBoqRequest,
    db: AsyncSession = Depends(get_async_db),
):
    item, project = await get_boq_item_for_update(db, boq_item_id)
    drawing = await db.get(Drawing, item.drawing_id)
    if drawing is not None and drawing.units_confirmed is None:
        raise HTTPException(409, "Xác nhận đơn vị bản vẽ trước khi duyệt khối lượng CAD.")
    sheets = await load_review_sheets(db, drawing)
    unconfirmed = unconfirmed_repeat_labels(item, drawing, sheets) if drawing is not None else []
    if unconfirmed:
        raise HTTPException(409, {"code": "CAD_SHEETS_UNCONFIRMED", "message": sheet_review_message(unconfirmed),
                                  "sheets": unconfirmed})

    norm_res = await db.execute(
        select(NormCatalog)
        .where(NormCatalog.norm_code == payload.norm_code)
        .order_by(NormCatalog.effective_from.desc())
        .limit(1)
    )
    norm = norm_res.scalar_one_or_none()
    if norm is None:
        raise HTTPException(
            status_code=404, detail=f"Norm code '{payload.norm_code}' not found in NormCatalog."
        )

    entity = await db.get(ExtractedEntity, item.extracted_entity_id) if item.extracted_entity_id else None
    check_cad_unit(entity, norm.unit)
    item.norm_id = norm.id
    item.norm_unit = norm.unit
    item.norm_code = norm.norm_code
    item.description = norm.name
    item.unit = cad_quantity_unit(entity.entity_type, norm.unit) if entity else norm.unit
    item.mapping_source = MappingSource.MANUAL
    item.is_approved = True
    item.approved_by = payload.approved_by
    item.approved_at = datetime.now(timezone.utc)

    # Recalculate VL/NC/M cost deterministically in Python
    cost_res = await db.run_sync(
        BoqCalculatorService.calculate_norm_costs,
        norm=norm,
        total_qty=item.total_qty,
        province_code=project.province_code,
        pricing_date=project.pricing_date,
    )

    item.material_unit_price = None
    item.labor_unit_price = None
    BoqCalculatorService.store_state_cost(item, cost_res)
    BoqCalculatorService.apply_quote_mode(item, project.quote_type)

    if payload.save_to_memory and entity is not None:
        mem_project_id = project.id if payload.memory_scope_project_only else None
        existing_mem = await db.execute(
            select(MappingMemory).where(
                and_(
                    MappingMemory.project_id == mem_project_id,
                    MappingMemory.cad_block_rule.is_(None),
                    MappingMemory.entity_type == entity.entity_type,
                    MappingMemory.layer_name == entity.layer_name,
                    MappingMemory.block_name == entity.block_name,
                )
            )
        )
        mem = existing_mem.scalar_one_or_none()
        if mem is None:
            db.add(
                MappingMemory(
                    project_id=mem_project_id,
                    entity_type=entity.entity_type,
                    layer_name=entity.layer_name,
                    block_name=entity.block_name,
                    text_pattern=entity.nearest_text,
                    norm_id=norm.id,
                    norm_code=norm.norm_code,
                    created_by=payload.approved_by,
                )
            )
        else:
            mem.norm_id = norm.id
            mem.norm_code = norm.norm_code
            mem.hit_count += 1
            mem.last_used_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(item)
    return boq_with_cad_review(item, drawing, sheets)


@router.patch("/boq/{boq_item_id}", response_model=BoqItemRead, summary="Sửa trực tiếp khối lượng hoặc đơn giá trên dòng BOQ")
async def update_boq_item(
    boq_item_id: UUID,
    payload: BoqItemUpdate,
    db: AsyncSession = Depends(get_async_db),
):
    item, project = await get_boq_item_for_update(db, boq_item_id)
    entity = await db.get(ExtractedEntity, item.extracted_entity_id) if item.extracted_entity_id else None

    if payload.description is not None:
        if item.cad_rule_previous_description is None:
            item.description = payload.description
        else:
            item.cad_rule_previous_description = payload.description
    if payload.specification is not None:
        item.specification = payload.specification
    if payload.brand_origin is not None:
        item.brand_origin = payload.brand_origin
    if payload.unit is not None:
        check_cad_unit(entity, payload.unit)
        if entity is not None and norm_quantity_divisor(payload.unit) != 1:
            raise HTTPException(422, "Nhập khối lượng CAD theo đơn vị cơ sở; bội số thuộc đơn vị định mức.")
        item.unit = cad_quantity_unit(entity.entity_type, payload.unit) if entity else payload.unit

    if payload.norm_code is not None:
        trimmed_code = payload.norm_code.strip()
        if trimmed_code == "" or trimmed_code == "UNMAPPED":
            item.norm_id = None
            item.norm_unit = None
            item.norm_code = "UNMAPPED"
        else:
            norm_res = await db.execute(
                select(NormCatalog)
                .where(NormCatalog.norm_code == trimmed_code)
                .order_by(NormCatalog.effective_from.desc())
                .limit(1)
            )
            norm = norm_res.scalar_one_or_none()
            if norm is None:
                raise HTTPException(
                    status_code=404, detail=f"Norm code '{trimmed_code}' not found in NormCatalog."
                )
            check_cad_unit(entity, norm.unit)
            item.norm_id = norm.id
            item.norm_unit = norm.unit
            item.norm_code = norm.norm_code
            if entity is not None:
                item.unit = cad_quantity_unit(entity.entity_type, norm.unit)

    calculator = BoqCalculatorService
    state_prices = {
        group: calculator.state_unit_price(item, group)
        for group in ("materials", "labor", "machines")
    }
    if payload.total_qty is not None:
        item.total_qty = payload.total_qty
        item.user_modified_quantity = True
        item.calculation_formula = f"Chỉnh tay tổng khối lượng = {payload.total_qty}"

    has_price_edit = payload.material_unit_price is not None or payload.labor_unit_price is not None
    if has_price_edit:
        item.user_set_unit_price = True
    if project.quote_type == QuoteType.PRIVATE:
        if payload.material_unit_price is not None:
            item.market_material_price = payload.material_unit_price
        if payload.labor_unit_price is not None:
            item.market_labor_price = payload.labor_unit_price

    if payload.norm_code is not None:
        item.material_unit_price = None
        item.labor_unit_price = None

    if project.quote_type == QuoteType.STATE and has_price_edit:
        item.material_unit_price = (
            payload.material_unit_price if payload.material_unit_price is not None else state_prices["materials"]
        )
        item.labor_unit_price = (
            payload.labor_unit_price if payload.labor_unit_price is not None else state_prices["labor"]
        )

    state_price_edit = project.quote_type == QuoteType.STATE and has_price_edit
    if state_price_edit or payload.total_qty is not None or payload.norm_code is not None:
        if state_price_edit or (
            payload.norm_code is None and any(
                str(row.get("code", "")).startswith("KB-")
                for group in ("materials", "labor", "machines")
                for row in (item.resource_breakdown or {}).get(group, [])
            )
        ):
            cost_res = calculator.calculate_kb_item_costs(
                total_qty=item.total_qty,
                material_unit_price=item.material_unit_price if item.material_unit_price is not None else state_prices["materials"],
                labor_unit_price=item.labor_unit_price if item.labor_unit_price is not None else state_prices["labor"],
                machine_unit_price=state_prices["machines"],
                item_name=item.description,
                unit=item.unit,
            )
        else:
            norm = await db.get(NormCatalog, item.norm_id) if item.norm_id else None
            cost_res = await db.run_sync(
                calculator.calculate_norm_costs,
                norm=norm,
                total_qty=item.total_qty,
                province_code=project.province_code,
                pricing_date=project.pricing_date,
            )
        calculator.store_state_cost(item, cost_res)
    calculator.apply_quote_mode(item, project.quote_type)

    await db.commit()
    await db.refresh(item)
    drawing = await db.get(Drawing, item.drawing_id)
    return boq_with_cad_review(item, drawing, await load_review_sheets(db, drawing))


@router.post(
    "/boq/{boq_item_id}/copy-from-kb/{kb_item_id}",
    response_model=BoqItemRead,
    summary="Copy đơn giá & thông số từ Kho báo giá cũ sang dòng BOQ và tính lại thành tiền",
)
async def copy_boq_item_from_kb(
    boq_item_id: UUID,
    kb_item_id: UUID,
    db: AsyncSession = Depends(get_async_db),
):
    boq_item, project = await get_boq_item_for_update(db, boq_item_id)

    kb_item = await db.get(HistoricalQuoteItem, kb_item_id)
    if kb_item is None:
        raise HTTPException(status_code=404, detail="HistoricalQuoteItem not found.")

    # Copy technical info & unit prices while strictly preserving DWG-extracted quantities
    copied_unit = kb_item.unit or boq_item.unit
    entity = await db.get(ExtractedEntity, boq_item.extracted_entity_id) if boq_item.extracted_entity_id else None
    check_cad_unit(entity, copied_unit)
    divisor = norm_quantity_divisor(copied_unit) if entity is not None else Decimal(1)
    if entity is not None:
        copied_unit = cad_quantity_unit(entity.entity_type, copied_unit)
    material_price, labor_price, machine_price = (
        (price / divisor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        for price in (kb_item.material_unit_price, kb_item.labor_unit_price, kb_item.machine_unit_price)
    )
    boq_item.description = kb_item.item_name
    boq_item.specification = kb_item.specification
    boq_item.brand_origin = kb_item.brand_origin
    boq_item.unit = copied_unit
    boq_item.source_kb_item_id = kb_item.id
    boq_item.mapping_source = MappingSource.HISTORICAL_KB
    boq_item.ai_reason = f"Copy từ báo giá cũ (KB item {kb_item.id})"

    calculator = BoqCalculatorService
    if project.quote_type == QuoteType.STATE:
        boq_item.norm_id = None
        boq_item.norm_unit = None
        boq_item.norm_code = kb_item.norm_code or "HISTORICAL_KB"
        boq_item.material_unit_price = material_price
        boq_item.labor_unit_price = labor_price
        cost_res = calculator.calculate_kb_item_costs(
            total_qty=boq_item.total_qty,
            material_unit_price=material_price,
            labor_unit_price=labor_price,
            machine_unit_price=machine_price,
            item_name=kb_item.item_name,
            unit=copied_unit,
        )
        calculator.store_state_cost(boq_item, cost_res)
    else:
        boq_item.market_material_price = material_price
        boq_item.market_labor_price = labor_price

    calculator.apply_quote_mode(boq_item, project.quote_type)

    await db.commit()
    await db.refresh(boq_item)
    drawing = await db.get(Drawing, boq_item.drawing_id)
    return boq_with_cad_review(boq_item, drawing, await load_review_sheets(db, drawing))


async def cad_export_override(db, project_id: UUID, drawings: dict, items: list[BoqItem], kind: str,
                              confirmation: str | None):
    if any((drawing.parse_summary or {}).get("sheet_recount_pending") for drawing in drawings.values()):
        raise HTTPException(409, "Cần tính xong khối lượng theo tờ trước khi xuất báo giá.")
    blocking = []
    for drawing in sorted(drawings.values(), key=lambda drawing: str(drawing.id)):
        errors = [warning for warning in drawing.warnings or [] if warning["severity"] == "error"]
        if errors:
            blocking.append({"drawing_id": str(drawing.id), "filename": drawing.filename, "warnings": errors})
    if kind != "drawing_excel" and (warning := project_domain_warning(drawings.values())):
        blocking.append({"project_id": str(project_id), "filename": "Toàn dự án", "warnings": [warning]})
    pending = []
    count = 0
    sheets_by_drawing = {}
    for item in items:
        drawing = drawings.get(item.drawing_id)
        if item.sheet_excluded or drawing is None:
            continue
        if drawing.id not in sheets_by_drawing:
            sheets_by_drawing[drawing.id] = await load_review_sheets(db, drawing)
        view = boq_with_cad_review(item, drawing, sheets_by_drawing[drawing.id])
        if view.cad_review_required and not view.is_approved:
            count += 1
            if len(pending) < 5:
                pending.append({"id": str(item.id), "description": item.description, "filename": drawing.filename,
                                "layer": item.layer_name, "block": item.block_name, "reasons": view.cad_review_reasons})
    if not blocking and not count:
        return None

    confirmed_by = unquote(confirmation or "").strip()
    review = {"code": "CAD_REVIEW_PENDING", "message": f"Còn {count} dòng BOQ CAD cần kiểm tra trước khi xuất báo giá.",
              "count": count, "rows": pending}
    if not confirmed_by or len(confirmed_by) > 128 or not confirmed_by.isprintable():
        if count:
            raise HTTPException(409, {**review, "drawings": blocking})
        raise HTTPException(409, {
            "code": "CAD_WARNINGS_UNRESOLVED",
            "message": "Còn lỗi bản vẽ CAD chưa xử lý. Cần xác nhận rõ ràng để xuất báo giá.",
            "drawings": blocking,
        })
    return CadExportOverride(project_id=project_id, export_kind=kind, confirmed_by=confirmed_by,
                             warnings=([review] if count else []) + blocking)


def included_work_list_cad(items, work_rows):
    if not items:
        return []
    ids = {cad_id for row in work_rows if row_role(row) == "BILLABLE"
           if (decision := row.get("decision")) and decision["quantity_source"] != "EXCLUDED"
           for cad_id in decision["cad_ids"]}
    return [item for item in items if str(item.id) in ids]


async def record_cad_export_override(db: AsyncSession, event: CadExportOverride | None) -> None:
    if event is not None:
        db.add(event)
        await db.commit()


def require_project_repeat_review(reviews):
    if reviews:
        raise HTTPException(409, {"code": "CAD_PROJECT_REVIEW_PENDING", "repeats": reviews,
                                  "message": "Cần rà soát khối lượng trùng giữa các bản vẽ trước khi xuất báo giá."})


@router.get("/drawings/{drawing_id}/export-excel")
async def export_drawing_excel(
    drawing_id: UUID,
    output_type: Optional[QuoteType] = Query(
        default=None, description="Định dạng xuất: STATE | PRIVATE (mặc định theo project.quote_type)"
    ),
    vat_rate: float = Query(default=0.08, ge=0.0, le=0.5),
    cad_confirmation: str | None = Header(default=None, alias="X-CAD-Warning-Override", max_length=1536),
    db: AsyncSession = Depends(get_async_db),
):
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=404, detail="Drawing not found.")

    project = await db.get(Project, drawing.project_id, with_for_update=True)
    _, project_items, reductions, reviews = await load_project_cad(db, project)
    require_project_repeat_review([review for review in reviews if any(member["drawing_id"] == str(drawing_id)
                                                                       for member in review["members"])])
    items = [item for item in project_items if item.drawing_id == drawing_id and (item.id not in reductions or item.total_qty)]
    event = await cad_export_override(db, project.id, {drawing.id: drawing}, items, "drawing_excel", cad_confirmation)

    resolved_type = output_type or project.quote_type
    xlsx_bytes = excel_exporter_service.export_boq(
        project=project,
        boq_items=items,
        output_type=resolved_type,
        drawings_by_id={drawing.id: drawing},
        vat_rate=vat_rate,
    )
    await record_cad_export_override(db, event)
    filename = f"BOQ_{resolved_type.value}_{project.code}_{drawing.floor_name}.xlsx".replace(" ", "_")
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/projects/{project_id}/export",
    summary="Xuất file Excel BOQ toàn dự án theo định dạng STATE (Nhà nước) hoặc PRIVATE (Tư nhân)",
)
async def export_project_boq(
    project_id: UUID,
    output_type: Optional[QuoteType] = Query(
        default=None,
        description="Chọn form đầu ra: STATE (3 sheet Nhà nước) | PRIVATE (2 sheet Tư nhân). Mặc định theo project.quote_type.",
    ),
    vat_rate: float = Query(default=0.08, ge=0.0, le=0.5, description="Thuế suất VAT (mặc định 8%)"),
    cad_confirmation: str | None = Header(default=None, alias="X-CAD-Warning-Override", max_length=1536),
    db: AsyncSession = Depends(get_async_db),
):
    project, drawings_by_id, items = await load_project_export_data(project_id, db)
    review_items = included_work_list_cad(items, project.work_list) if project.work_list else items
    event = await cad_export_override(db, project_id, drawings_by_id, review_items, "project_excel", cad_confirmation)
    resolved_type = output_type or project.quote_type
    if project.work_list:
        try:
            items = project_quote_rows(project, items, drawings_by_id, apply_private_rules=resolved_type == QuoteType.PRIVATE)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    xlsx_bytes = excel_exporter_service.export_boq(
        project=project,
        boq_items=items,
        output_type=resolved_type,
        drawings_by_id=drawings_by_id,
        vat_rate=vat_rate,
        grouped_private=any(row.get("system") or row.get("group_path") or row.get("parent_row")
                            for row in (project.work_list or [])),
    )
    await record_cad_export_override(db, event)
    return project_export_response(xlsx_bytes, f"BOQ_{resolved_type.value}_{project.code}.xlsx")


@router.post("/projects/{project_id}/commercial-export")
async def export_commercial_quote(
    project_id: UUID, options: CommercialQuoteOptions,
    cad_confirmation: str | None = Header(default=None, alias="X-CAD-Warning-Override", max_length=1536),
    db: AsyncSession = Depends(get_async_db),
):
    project, drawings_by_id, cad = await load_project_export_data(project_id, db)
    selected_sheets = set(options.sheets)
    rows = [row for row in project.work_list or [] if row["sheet"] in selected_sheets]
    event = await cad_export_override(db, project_id, drawings_by_id, included_work_list_cad(cad, rows),
                                      "commercial_excel", cad_confirmation)
    if {row["sheet"] for row in rows} != selected_sheets:
        raise HTTPException(422, "Phạm vi báo giá có sheet chưa được nhập.")
    try:
        items = project_quote_rows(project, cad, drawings_by_id, work_rows=rows, require_private_prices=True)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    xlsx_bytes = excel_exporter_service.export_boq(
        project, items, QuoteType.PRIVATE, drawings_by_id,
        commercial=options,
    )
    await record_cad_export_override(db, event)
    return project_export_response(xlsx_bytes, f"CHAO_GIA_{project.code}.xlsx")


async def load_project_export_data(project_id: UUID, db: AsyncSession):
    project = await db.get(Project, project_id, with_for_update=True)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    drawings_by_id, items, reductions, reviews = await load_project_cad(db, project)
    require_project_repeat_review(reviews)
    if not project.work_list:
        items = [item for item in items if item.id not in reductions or item.total_qty]
    return project, drawings_by_id, items


def project_export_response(xlsx_bytes: bytes, filename: str):
    filename = filename.replace(" ", "_")
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
