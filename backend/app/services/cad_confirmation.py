from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BoqItem, Drawing, ExtractedEntity, NormCatalog, Project
from app.services.cad_parser import CadParserService, ParsedCadResult
from app.services.cad_warnings import warning_applies
from app.services.calculator import BoqCalculatorService
from app.services.storage import storage_service


def parse_confirmed_drawing(dxf_key: str, unit: int) -> ParsedCadResult:
    with TemporaryDirectory(prefix="cad_units_") as directory:
        path = Path(directory) / "drawing.dxf"
        storage_service.download_to_file(dxf_key, path)
        return CadParserService().parse_dxf_file(path, confirmed_units=unit)


async def update_confirmed_quantities(
    db: AsyncSession, drawing: Drawing, project: Project, parsed: ParsedCadResult,
) -> None:
    entities = list(await db.scalars(select(ExtractedEntity).where(ExtractedEntity.drawing_id == drawing.id)))
    blocks = {(block.layer_name, block.block_name): block for block in parsed.block_aggregates}
    lines = {(line.layer_name, None): line for line in parsed.polyline_aggregates}
    keys = {(entity.layer_name, entity.block_name) for entity in entities}
    if keys != blocks.keys() | lines.keys() or len(entities) != len(keys):
        raise ValueError("Đơn vị đã chọn làm thay đổi danh sách đối tượng. Cần kiểm tra bản vẽ và bóc tách lại.")

    items = list(await db.scalars(select(BoqItem).where(BoqItem.drawing_id == drawing.id)))
    if any((item.layer_name, item.block_name) not in keys for item in items):
        raise ValueError("Có dòng BOQ không khớp đối tượng CAD. Cần kiểm tra trước khi đổi đơn vị.")

    for entity in entities:
        key = (entity.layer_name, entity.block_name)
        if key in blocks:
            block = blocks[key]
            entity.geometry_meta = {**entity.geometry_meta, "sample_points_m": block.sample_points_m}
            entity.nearest_text_distance_m = block.nearest_text_distance_m
        else:
            line = lines[key]
            entity.length_m = line.total_length_m
            entity.quantity_count = line.segment_count
            entity.attributes = {**entity.attributes, "segment_count": line.segment_count}
            entity.geometry_meta = {**entity.geometry_meta, "bbox_m": line.bbox_m}
            entity.nearest_text_distance_m = line.nearest_text_distance_m

    for item in items:
        line = lines.get((item.layer_name, item.block_name))
        if line is not None and line.total_length_m != item.horizontal_qty:
            await _update_length(db, item, project, line.total_length_m)
            item.is_approved = False
        if any(warning_applies(warning, item.layer_name, item.block_name) for warning in parsed.warnings):
            item.is_approved = False
        if item.is_approved is False:
            item.approved_at = None
            item.approved_by = None


async def _update_length(db: AsyncSession, item: BoqItem, project: Project, length: Decimal) -> None:
    old_calculated = item.horizontal_qty + item.vertical_qty
    manual_quantity = (item.calculation_formula or "").startswith("Chỉnh tay") or item.total_qty != old_calculated
    item.horizontal_qty = length
    if manual_quantity:
        return

    calculator = BoqCalculatorService
    breakdown = item.resource_breakdown or {}
    groups = ("materials", "labor", "machines")
    direct_pricing = any(str(row.get("code", "")).startswith("KB-") for group in groups for row in breakdown.get(group, []))
    if direct_pricing:
        material, labor, machine = (calculator.state_unit_price(item, group) for group in groups)

    item.total_qty = length + item.vertical_qty
    item.calculation_formula = f"{length}m (ngang) + {item.vertical_qty}m (đứng) = {item.total_qty}m"
    if direct_pricing:
        cost = calculator.calculate_kb_item_costs(
            item.total_qty, material, labor, item.description, item.unit, machine,
        )
    else:
        norm = await db.get(NormCatalog, item.norm_id) if item.norm_id else None
        cost = await db.run_sync(
            calculator.calculate_norm_costs, norm=norm, total_qty=item.total_qty,
            province_code=project.province_code, pricing_date=project.pricing_date,
        )
    calculator.store_state_cost(item, cost)
    calculator.apply_quote_mode(item, project.quote_type)
