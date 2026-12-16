from collections import Counter, defaultdict

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from app.core.config import settings
from app.db.models import EntityType, ExtractedEntity, SystemCategory
from app.services.cad_warnings import CadWarning


VERTICAL_CATEGORIES = {SystemCategory.LIGHTING, SystemCategory.POWER_SOCKET}


def associate_layers(
    placements: list[tuple[str, str, Point]], routes: list[tuple[str, BaseGeometry]], tolerance_m: float,
) -> dict[tuple[str, str], Counter[str]]:
    """Find the nearest measured layer for each insertion in the full drawing."""
    assignments: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    if not placements or not routes:
        return assignments

    tree = STRtree([geometry for _, geometry in routes])
    pairs = tree.query_nearest([point for _, _, point in placements], max_distance=tolerance_m)
    candidates: dict[int, set[str]] = defaultdict(set)
    for point_index, route_index in zip(*pairs, strict=True):
        candidates[point_index].add(routes[route_index][0])
    for point_index, layers in candidates.items():
        if len(layers) == 1:
            layer, block, _ = placements[point_index]
            assignments[layer, block][next(iter(layers))] += 1
    return assignments


def drawing_drop_points(entities: list[ExtractedEntity]) -> tuple[Counter[str], list[CadWarning]]:
    eligible_layers = {entity.layer_name for entity in entities
                       if entity.entity_type == EntityType.POLYLINE and entity.block_name is None and entity.system_category in VERTICAL_CATEGORIES}
    counts: Counter[str] = Counter()
    warnings: list[CadWarning] = []
    for entity in entities:
        if entity.entity_type != EntityType.BLOCK or entity.system_category not in VERTICAL_CATEGORIES:
            continue
        metadata = entity.geometry_meta or {}
        associations = metadata.get("vertical_layer_counts", {}) if (
            metadata.get("vertical_tolerance_m") == settings.CAD_VERTICAL_ASSOCIATION_TOLERANCE_M
        ) else {}
        assigned = 0
        for layer, count in associations.items():
            if layer in eligible_layers:
                counts[layer] += count
                assigned += count

        unassigned = entity.quantity_count - assigned
        if unassigned > 0:
            warning = CadWarning(
                code="VERTICAL_UNDETERMINED", severity="warning", layer=entity.layer_name,
                message=f"Chưa xác định được tuyến thả đứng cho {unassigned} thiết bị. "
                        "Các thiết bị này chưa được cộng chiều dài đứng.",
                suggestion="Kiểm tra vị trí chèn thiết bị và tuyến dây gần nhất trong bản vẽ.",
                value={"unassigned_devices": unassigned},
            )
            if entity.block_name:
                warning["block"] = entity.block_name
            warnings.append(warning)
    return counts, warnings
