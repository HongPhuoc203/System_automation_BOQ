import json
import re
import tempfile
from collections import Counter
from pathlib import Path
from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.v1.endpoints.boq import project_export_response
from app.db.models import (
    Drawing, DrawingStatus, HistoricalQuote, HistoricalQuoteItem, Project, QuoteIngestStatus, QuoteType,
)
from app.db.session import get_async_db
from app.services.draft_quote import draft_rows
from app.services.excel_exporter import excel_exporter_service
from app.services.project_cad import load_project_cad
from app.services.work_list import (
    WorkListColumns,
    WorkListDecision,
    HIERARCHY_FIELDS,
    build_release_comparison,
    exact_matches,
    matches_price_context,
    normalize,
    read_work_rows,
    read_workbook,
    resolve_quantity,
    package_children,
    private_price_source,
    row_role,
    source_coordinate,
)

router = APIRouter(tags=["Work lists"])


class PackagePricing(BaseModel):
    strategy: Literal["PACKAGE", "COMPONENTS"]


async def load_project(project_id: UUID, db: AsyncSession, lock: bool = False) -> Project:
    project = await db.get(Project, project_id, with_for_update=lock)
    if project is None:
        raise HTTPException(404, "Không tìm thấy dự án.")
    return project


async def cad_rows(project_id: UUID, db: AsyncSession):
    project = await load_project(project_id, db)
    drawings, items, _, _ = await load_project_cad(db, project)
    rows = [(item, drawings[item.drawing_id].floor_name) for item in items]
    return sorted(rows, key=lambda row: (row[1], row[0].description, row[0].id))


@router.get("/projects/{project_id}/work-list")
async def get_work_list(project_id: UUID, db: AsyncSession = Depends(get_async_db)):
    project = await load_project(project_id, db)
    if not project.work_list:
        return {"rows": [], "cad": []}
    result = await cad_rows(project_id, db)
    items = [item for item, _ in result]
    by_id = {str(item.id): item for item in items}
    used = {item_id for row in project.work_list if row_role(row) == "BILLABLE"
            for item_id in (row["decision"] or {}).get("cad_ids", [])}
    rows = []
    child_counts = Counter(source_coordinate(row, row["parent_row"]) for row in project.work_list
                           if row.get("parent_row") is not None)
    for row in project.work_list:
        matches = [item_id for item_id in exact_matches(row, items) if item_id not in used]
        quantity = None
        linked = []
        role = row_role(row)
        if role == "BILLABLE":
            try:
                quantity, linked = resolve_quantity(row, by_id)
            except ValueError:
                pass
        elif role == "INCLUDED":
            quantity = (row["decision"] or {}).get("confirmed_quantity") or row["list_quantity"]
        else:
            quantity = 0
        rows.append({**row, "suggested_cad_ids": matches if len(matches) == 1 else [],
                     "effective_role": role, "child_count": child_counts[source_coordinate(row)],
                     "private_price_source": private_price_source(row, linked),
                     "resolved_quantity": str(quantity) if quantity is not None else None})
    return {"rows": rows, "cad": [
        {"id": str(item.id), "description": item.description, "unit": item.unit, "floor": floor,
         "specification": item.specification, "layer": item.layer_name, "quantity": str(item.total_qty)}
        for item, floor in result
    ]}


@router.get("/projects/{project_id}/work-list/comparison")
async def get_work_list_comparison(
    project_id: UUID,
    sheets: list[str] | None = Query(default=None),
    db: AsyncSession = Depends(get_async_db),
):
    project = await load_project(project_id, db)
    result = await cad_rows(project_id, db)
    items = [item for item, _ in result]
    drawings_res = await db.execute(select(Drawing).where(Drawing.project_id == project_id))
    drawings_by_id = {d.id: d for d in drawings_res.scalars().all()}
    return build_release_comparison(project, items, drawings_by_id, scope_sheets=sheets)


async def load_draft(project_id: UUID, sheets: list[str] | None, db: AsyncSession):
    project = await load_project(project_id, db)
    source = project.work_list or []
    available = list(dict.fromkeys(row["sheet"] for row in source))
    scope = available if sheets is None else list(dict.fromkeys(sheets))
    if not scope or any(sheet not in available for sheet in scope):
        raise HTTPException(422, "Chọn ít nhất một sheet thuộc danh mục công việc.")
    result = await db.execute(select(Drawing).where(Drawing.project_id == project_id))
    drawings = {item.id: item for item in result.scalars()}
    ready = {key: drawing for key, drawing in drawings.items() if drawing.status == DrawingStatus.CALCULATED}
    cad = [item for item, _ in await cad_rows(project_id, db) if item.drawing_id in ready] if ready else []
    candidates = []
    names = {normalize(row["description"]) for row in source if row["sheet"] in scope and row.get("group_path")}
    if project.quote_type == QuoteType.PRIVATE and names:
        name = func.lower(func.regexp_replace(func.trim(HistoricalQuoteItem.item_name), r"\s+", " ", "g"))
        result = await db.execute(
            select(HistoricalQuoteItem, HistoricalQuote).join(HistoricalQuote)
            .where(HistoricalQuote.quote_type == QuoteType.PRIVATE,
                   HistoricalQuote.ingest_status == QuoteIngestStatus.COMPLETED, name.in_(names))
        )
        candidates = result.all()
    draft = draft_rows(project, cad, ready, scope, candidates)
    draft["summary"]["drawings_pending"] = sum(
        drawing.status not in {DrawingStatus.CALCULATED, DrawingStatus.FAILED} for drawing in drawings.values()
    )
    draft["summary"]["drawings_failed"] = sum(drawing.status == DrawingStatus.FAILED for drawing in drawings.values())
    return project, draft


@router.get("/projects/{project_id}/work-list/draft")
async def preview_work_list_draft(
    project_id: UUID, sheets: list[str] | None = Query(default=None), db: AsyncSession = Depends(get_async_db),
):
    _, draft = await load_draft(project_id, sheets, db)
    return {"summary": draft["summary"], "sheets": draft["sheets"]}


@router.get("/projects/{project_id}/work-list/draft-excel")
async def export_work_list_draft(
    project_id: UUID, sheets: list[str] | None = Query(default=None), db: AsyncSession = Depends(get_async_db),
):
    project, draft = await load_draft(project_id, sheets, db)
    payload = await run_in_threadpool(excel_exporter_service.export_work_list_draft, project, draft)
    code = re.sub(r"[^a-zA-Z0-9_-]", "_", project.code)
    return project_export_response(payload, f"BOQ_NHAP_{code}.xlsx")


@router.post("/projects/{project_id}/work-list/import")
async def import_work_list(
    project_id: UUID,
    file: UploadFile = File(...),
    columns: str | None = Form(None),
    apply: bool = Form(False),
    confirm_source_quantities: bool = Form(False),
    db: AsyncSession = Depends(get_async_db),
):
    await load_project(project_id, db)
    filename = Path(file.filename or "list").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".xlsx", ".xls", ".xlsm"}:
        raise HTTPException(422, "Chọn file .xlsx, .xls hoặc .xlsm.")
    contents = await file.read(20 * 1024 * 1024 + 1)
    if len(contents) > 20 * 1024 * 1024:
        raise HTTPException(413, "File Excel vượt quá 20 MB.")
    try:
        with tempfile.TemporaryDirectory(prefix="work_list_") as folder:
            path = Path(folder) / f"work_list{suffix}"
            path.write_bytes(contents)
            sheets = await run_in_threadpool(read_workbook, path)
        if columns is None:
            return {"sheets": [{"name": title, "rows": [
                [str(cell) if cell is not None else "" for cell in row] for row in rows[:20]
            ]} for title, rows, _ in sheets if rows]}
        mapping = WorkListColumns.model_validate(json.loads(columns))
        rows = read_work_rows(sheets, mapping)
        for row in rows:
            row["filename"] = filename
    except (ValidationError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(422, "Không đọc được bảng tính Excel.") from exc

    project = await load_project(project_id, db, lock=apply)
    existing = project.work_list or []
    old = {source_coordinate(row): row for row in existing}
    duplicates = []
    conflicts = []
    new_rows = []
    updates = []
    for row in rows:
        previous = old.get(source_coordinate(row))
        if previous is None:
            if apply and confirm_source_quantities and row["list_quantity"] is not None:
                row["decision"] = {
                    "quantity_source": "LIST", "cad_ids": [], "adjusted_quantity": None,
                    "note": "", "confirmed_quantity": row["list_quantity"],
                }
            new_rows.append(row)
            continue

        moved_brand = bool(row["brand"]) and not row["specification"] and previous["specification"] == row["brand"]
        if (all(previous[key] == row[key] for key in ("description", "unit", "list_quantity"))
                and (previous["specification"] == row["specification"] or moved_brand)):
            fields = {key: row[key] for key in HIERARCHY_FIELDS if row[key] not in (None, "", [])
                      and key != "source_prices"}
            source_prices = {key: value for key, value in row["source_prices"].items() if value is not None}
            if source_prices:
                fields["source_prices"] = {**previous.get("source_prices", {}), **source_prices}
            if moved_brand:
                fields["specification"] = ""
            if any(previous.get(key) != value for key, value in fields.items()):
                updates.append({**previous, **fields})
            else:
                duplicates.append(row)
        else:
            conflicts.append(row)

    if apply:
        if conflicts:
            raise HTTPException(409, "File có dòng đã nhập với nội dung khác. Dữ liệu hiện có vẫn được giữ.")
        updated_by_id = {row["id"]: row for row in updates}
        project.work_list = [updated_by_id.get(row["id"], row) for row in existing] + new_rows
        await db.commit()
    return {"new_rows": new_rows, "updates": updates, "duplicates": duplicates, "conflicts": conflicts}


@router.patch("/projects/{project_id}/work-list/{row_id}/package")
async def price_package(
    project_id: UUID, row_id: UUID, pricing: PackagePricing, db: AsyncSession = Depends(get_async_db)
):
    project = await load_project(project_id, db, lock=True)
    rows = project.work_list or []
    parent = next((row for row in rows if row["id"] == str(row_id)), None)
    if parent is None:
        raise HTTPException(404, "Không tìm thấy tủ điện.")
    children = package_children(parent, rows)
    if not children:
        raise HTTPException(422, "Dòng này chưa có linh kiện con để chọn cách tính.")
    by_id = {row["id"]: row for row in children}
    package = pricing.strategy == "PACKAGE"
    changed = []
    for row in rows:
        if row["id"] == parent["id"] or row["id"] in by_id:
            billable = (row["id"] == parent["id"]) == package
            row = {**row, "role": "BILLABLE" if billable else "INCLUDED"}
        changed.append(row)
    used = set()
    for row in changed:
        if row_role(row) != "BILLABLE":
            continue
        ids = set((row["decision"] or {}).get("cad_ids", []))
        if used & ids:
            raise HTTPException(409, "Một dòng CAD đang được dùng ở công tác khác. Hãy bỏ liên kết trùng trước.")
        used.update(ids)
    project.work_list = changed
    await db.commit()
    return {"strategy": pricing.strategy, "child_count": len(children)}


@router.get("/projects/{project_id}/work-list/{row_id}/price-suggestions")
async def work_list_price_suggestions(
    project_id: UUID, row_id: UUID, db: AsyncSession = Depends(get_async_db),
):
    project = await load_project(project_id, db)
    row = next((entry for entry in project.work_list or [] if entry["id"] == str(row_id)), None)
    if row is None:
        raise HTTPException(404, "Không tìm thấy dòng công việc.")
    if not row.get("group_path") or "%" in row.get("source_note", "") or row.get("group_rate"):
        return []
    name = func.lower(func.regexp_replace(func.trim(HistoricalQuoteItem.item_name), r"\s+", " ", "g"))
    context = func.lower(func.regexp_replace(func.trim(HistoricalQuoteItem.system_type), r"\s+", " ", "g"))
    result = await db.execute(
        select(HistoricalQuoteItem, HistoricalQuote)
        .join(HistoricalQuote)
        .where(HistoricalQuote.quote_type == QuoteType.PRIVATE,
               name == normalize(row["description"]), context == normalize(row["group_path"][-1]["title"]))
        .order_by(HistoricalQuote.quote_date.desc(), HistoricalQuoteItem.id)
        .limit(50)
    )
    return [
        {"id": str(item.id), "project": quote.project_name, "date": quote.quote_date,
         "material_price": str(item.material_unit_price), "labor_price": str(item.labor_unit_price),
         "sheet": item.raw_row_json.get("_sheet"), "row": item.raw_row_json.get("_row")}
        for item, quote in result if matches_price_context(row, item)
    ][:8]


@router.patch("/projects/{project_id}/work-list/{row_id}")
async def decide_work_list_row(
    project_id: UUID, row_id: UUID, decision: WorkListDecision,
    db: AsyncSession = Depends(get_async_db),
):
    project = await load_project(project_id, db, lock=True)
    rows = project.work_list or []
    row = next((entry for entry in rows if entry["id"] == str(row_id)), None)
    if row is None:
        raise HTTPException(404, "Không tìm thấy dòng công việc.")
    occupied = {
        item_id for entry in rows if entry["id"] != str(row_id) and row_role(entry) == "BILLABLE"
        for item_id in (entry["decision"] or {}).get("cad_ids", [])
    }
    payload = decision.model_dump(mode="json")
    reference_id = payload.pop("price_reference_id")
    group_rate = payload.pop("group_rate")
    role = payload.pop("role") or row.get("role", "BILLABLE")
    price_mode = payload.pop("price_mode") or project.quote_type.value
    prices = {key: payload.pop(key) for key in ("material_price", "labor_price", "machine_price")}
    if decision.quantity_source == "EXCLUDED":
        payload["cad_ids"] = []
        prices = row.get("prices", {}).get(price_mode, prices)
        reference_id = row.get("price_reference_id")
        group_rate = row.get("group_rate")
    elif reference_id and price_mode == "PRIVATE":
        reference = await db.get(HistoricalQuoteItem, decision.price_reference_id)
        quote = await db.get(HistoricalQuote, reference.quote_id) if reference is not None else None
        if (reference is None or quote is None or quote.quote_type != QuoteType.PRIVATE
                or not matches_price_context(row, reference)):
            raise HTTPException(422, "Giá tham khảo không còn khớp nhóm, quy cách hoặc đơn vị.")
        prices["material_price"] = str(reference.material_unit_price)
        prices["labor_price"] = str(reference.labor_unit_price)
    updated = {
        **row,
        "role": role,
        "price_reference_id": reference_id if price_mode == "PRIVATE" else row.get("price_reference_id"),
        "group_rate": group_rate if price_mode == "PRIVATE" else row.get("group_rate"),
        "decision": payload,
        "prices": {**row.get("prices", {}), price_mode: prices},
    }
    if row_role(updated) == "BILLABLE" and occupied.intersection(updated["decision"]["cad_ids"]):
        raise HTTPException(409, "Dòng CAD đã được dùng cho công tác khác.")
    items = {str(item.id): item for item, _ in await cad_rows(project_id, db)}
    try:
        quantity, _ = resolve_quantity(updated, items)
        if group_rate and decision.quantity_source != "EXCLUDED" and (
            quantity != 1 or not any(group["row_number"] == group_rate["group_row"] for group in row.get("group_path", []))
        ):
            raise ValueError("Chi phí theo tỷ lệ cần khối lượng bằng 1 và nhóm căn cứ từ danh mục.")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    updated["decision"]["confirmed_quantity"] = str(quantity)
    project.work_list = [updated if entry["id"] == str(row_id) else entry for entry in rows]
    await db.commit()
    return updated
