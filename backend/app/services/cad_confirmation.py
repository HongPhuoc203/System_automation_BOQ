from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import BoqItem, Drawing, EntityType, ExtractedEntity, Project
from app.services.cad_parser import CadParserService, ParsedCadResult
from app.services.cad_vertical import drawing_drop_points
from app.services.cad_warnings import warning_applies
from app.services.calculator import BoqCalculatorService, ElevationConfig
from app.services.storage import storage_service


def parse_confirmed_drawing(dxf_key: str, unit: int | None) -> ParsedCadResult:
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
            entity.geometry_meta = {**entity.geometry_meta, "sample_points_m": block.sample_points_m,
                                    "vertical_layer_counts": block.vertical_layer_counts,
                                    "vertical_tolerance_m": settings.CAD_VERTICAL_ASSOCIATION_TOLERANCE_M}
            entity.nearest_text_distance_m = block.nearest_text_distance_m
        else:
            line = lines[key]
            entity.length_m = line.total_length_m
            entity.quantity_count = line.segment_count
            entity.attributes = {**entity.attributes, "segment_count": line.segment_count}
            entity.geometry_meta = {**entity.geometry_meta, "bbox_m": line.bbox_m}
            entity.nearest_text_distance_m = line.nearest_text_distance_m

    drop_points, vertical_warnings = drawing_drop_points(entities)
    parsed.warnings.extend(vertical_warnings)
    elevations = ElevationConfig.for_drawing(drawing, project)
    for item in items:
        line = lines.get((item.layer_name, item.block_name))
        if line is not None:
            quantities = BoqCalculatorService.calculate_vertical_and_total(
                entity_type=EntityType.POLYLINE.value, system_category=item.system_category,
                quantity_count=line.segment_count, horizontal_length_m=line.total_length_m, elevations=elevations,
                drop_points_count=drop_points[item.layer_name], layer_name=item.layer_name, nearest_text=line.nearest_text,
            )
            if (item.horizontal_qty, item.vertical_qty) != (quantities.horizontal_qty, quantities.vertical_qty):
                await db.run_sync(BoqCalculatorService.refresh_boq_quantities, item=item, project=project, quantities=quantities)
                item.is_approved = False
        if any(warning_applies(warning, item.layer_name, item.block_name) for warning in parsed.warnings):
            item.is_approved = False
        if item.is_approved is False:
            item.approved_at = None
            item.approved_by = None
