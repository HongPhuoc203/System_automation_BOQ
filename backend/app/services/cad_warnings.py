from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Literal

from rtree import index
from shapely.geometry import LineString, Point
from typing_extensions import NotRequired, TypedDict

from app.services.cad_plan_extents import PlanCluster, analyze_plan_extents, longest_side


INSUNITS_TO_METERS = {0: 0.001, 1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0}
UNIT_NAMES = {1: "inch", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
LINE_TYPES = frozenset({"LINE", "POLYLINE", "LWPOLYLINE", "CIRCLE", "ARC", "SPLINE"})
ME_NAME = re.compile(
    r"(?:^|[\W_])(?:me|mep|light(?:ing)?|led|den|đèn|chieu[ _-]sang|socket|"
    r"[oổ][ _-]?[cắa]m|power|wire|cable|cap|cáp|dien|điện|hvac|duct|vrf|"
    r"ahu|fcu|plumbing|pipe|ong|ống|nuoc|nước|sanitary|sprinkler|pccc)(?=$|[\W_])",
    re.IGNORECASE,
)


class CadWarning(TypedDict):
    code: str
    severity: Literal["info", "warning", "error"]
    message: str
    suggestion: str
    layer: NotRequired[str]
    block: NotRequired[str]
    value: NotRequired[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class CadWarningConfig:
    building_min_m: float = 3.0
    building_max_m: float = 2000.0
    inch_review_min_m: float = 200.0
    inch_alternate_max_m: float = 100.0
    inch_alternate_grid: float = 100.0
    inch_alternate_grid_tolerance: float = 0.001
    plan_trim_percent: float = 5.0
    plan_grid_divisions: int = 48
    plan_min_core_entities: int = 3
    plan_min_view_entities: int = 8
    plan_min_cluster_share: float = 0.03
    plan_min_gap_cells: float = 2.0
    plan_min_gap_fraction: float = 0.25
    suspect_layer_min_m: float = 10.0
    duplicate_tolerance_m: float = 0.001
    duplicate_transform_tolerance: float = 1e-6
    dash_min_count: int = 6
    dash_max_length_m: float = 0.75
    dash_min_gap_m: float = 0.02
    dash_max_gap_m: float = 1.0
    dash_offset_tolerance_m: float = 0.01
    dash_angle_tolerance_deg: float = 0.25
    dash_relative_tolerance: float = 0.15
    domain_max_me_share: float = 0.05
    domain_min_arch_share: float = 0.65
    domain_min_entities: int = 3


DEFAULT_CAD_WARNING_CONFIG = CadWarningConfig()


def warning_applies(warning: CadWarning, layer: str, block: str | None) -> bool:
    return ("layer" not in warning or warning["layer"] == layer) and (
        "block" not in warning or warning["block"] == block
    )


class CadWarningDetector:
    def __init__(self, doc, scale: float, config: CadWarningConfig):
        self.doc = doc
        self.scale = scale
        self.config = config
        self.warnings: list[CadWarning] = []
        self.content = Counter()
        self.extent_entities = []
        self.counted_entities: set[int] = set()
        self.skipped_devices = Counter()
        self.suspect_lengths = defaultdict(float)
        self.dashes = defaultdict(list)
        self.unexpanded = Counter()
        self.complex_blocks = {}
        self.spatial_index = index.Index()
        self.geometries = []
        self.duplicates = defaultdict(list)

    def observe_content(self, entity, layer: str, architectural: bool, ignored: bool) -> bool:
        kind = entity.dxftype()
        block = str(entity.dxf.name) if kind == "INSERT" else ""
        me = bool(ME_NAME.search(layer) or ME_NAME.search(block))
        building = architectural or kind == "HATCH"
        if kind in LINE_TYPES or kind in {"INSERT", "TEXT", "MTEXT", "HATCH", "DIMENSION"}:
            self.content["total"] += 1
            self.content["me"] += me
            self.content["architecture"] += building
        if not ignored and (me or building or layer == "0") and (kind in LINE_TYPES or kind in {"INSERT", "HATCH"}):
            self.extent_entities.append(entity)
        return me

    def observe_insert(self, entity, layer: str, block: str):
        self.counted_entities.add(id(entity))
        name = str(entity.dxf.name)
        if name not in self.complex_blocks:
            definition = entity.block()
            self.complex_blocks[name] = definition is not None and any(
                child.dxftype() in {"INSERT", "LINE", "LWPOLYLINE", "POLYLINE"} for child in definition
            )
        if self.complex_blocks[name]:
            self.unexpanded[layer, block] += 1

        x, y, z = entity.dxf.insert
        transform = (z * self.scale, *(entity.dxf.get(field, default) for field, default in (
            ("rotation", 0), ("xscale", 1), ("yscale", 1), ("zscale", 1),
            ("row_count", 1), ("column_count", 1), ("row_spacing", 0), ("column_spacing", 0),
        )), *entity.dxf.get("extrusion", (0, 0, 1)))
        self._observe_duplicate(("INSERT", block.casefold()), Point(x * self.scale, y * self.scale),
                                transform, layer, block, 1.0)

    def observe_line(self, entity, raw_layer: str, layer: str, geometry: LineString,
                     counted_length_m: float, architectural: bool):
        self.counted_entities.add(id(entity))
        linetype = entity.dxf.get("linetype", "BYLAYER").upper()
        if linetype == "BYLAYER" and self.doc.layers.has_entry(raw_layer):
            linetype = self.doc.layers.get(raw_layer).dxf.linetype.upper()
        if layer == "0" or architectural or any(token in linetype for token in ("DASHED", "HIDDEN")):
            self.suspect_lengths[layer] += counted_length_m

        kind = entity.dxftype()
        z_coordinates = ()
        if kind == "LINE":
            endpoints = sorted((tuple(entity.dxf.start), tuple(entity.dxf.end)))
            z_coordinates = tuple(point[2] * self.scale for point in endpoints)
            if counted_length_m == geometry.length <= self.config.dash_max_length_m:
                self.dashes[layer].append(geometry)
        self._observe_duplicate((kind, None), geometry, z_coordinates, layer, None, counted_length_m)

    def _observe_duplicate(self, kind, geometry, attributes, layer, block, quantity):
        min_x, min_y, max_x, max_y = geometry.bounds
        tolerance = self.config.duplicate_tolerance_m
        if not all(math.isfinite(bound) for bound in geometry.bounds):
            return
        attribute_tolerance = (self.config.duplicate_transform_tolerance if block else tolerance)
        candidates = self.spatial_index.intersection(
            (min_x - tolerance, min_y - tolerance, min_x + tolerance, min_y + tolerance)
        )
        for candidate in candidates:
            other_kind, other_geometry, other_attributes = self.geometries[candidate]
            if kind != other_kind or any(
                abs(first - second) > attribute_tolerance for first, second in zip(attributes, other_attributes)
            ):
                continue
            if geometry.equals_exact(other_geometry, tolerance) or (
                block is None and geometry.reverse().equals_exact(other_geometry, tolerance)
            ):
                self.duplicates[layer, block].append(quantity)
                return

        self.spatial_index.insert(len(self.geometries), (min_x, min_y, min_x, min_y))
        self.geometries.append((kind, geometry, attributes))

    def _warn_about_units(self, insunits: int, raw_extent: float, full_extent: float):
        if not math.isfinite(raw_extent) or raw_extent <= 0:
            return
        config = self.config
        scale = INSUNITS_TO_METERS.get(insunits, INSUNITS_TO_METERS[0])
        extent_m = raw_extent * scale
        candidates = [unit for unit in (4, 5, 6) if config.building_min_m <= (
            raw_extent * INSUNITS_TO_METERS[unit]
        ) <= config.building_max_m]
        metric_looking_inches = (
            insunits == 1 and 4 in candidates and extent_m >= config.inch_review_min_m
            and raw_extent * INSUNITS_TO_METERS[4] <= config.inch_alternate_max_m
            and math.isclose(raw_extent, round(raw_extent / config.inch_alternate_grid) * config.inch_alternate_grid,
                             rel_tol=0, abs_tol=config.inch_alternate_grid_tolerance)
        )
        if insunits in UNIT_NAMES and config.building_min_m <= extent_m <= config.building_max_m and not metric_looking_inches:
            return
        suggested = UNIT_NAMES[candidates[0]] if candidates else None
        self.warnings.append(CadWarning(
            code="UNITS_SUSPECT", severity="error",
            message=f"Đơn vị bản vẽ cần xác minh. Kích thước đại diện theo khai báo khoảng {extent_m:.3g} m.",
            value={"declared_extent_m": round(extent_m, 4), "suggested_unit": suggested,
                   "candidate_units": [UNIT_NAMES[unit] for unit in candidates],
                   "full_declared_extent_m": round(full_extent * scale, 4)},
            suggestion=(f"Đo kiểm một kích thước đã biết và xác nhận đơn vị. Thử đối chiếu với {suggested}."
                        if suggested else "Đo kiểm một kích thước đã biết và xác nhận đơn vị trong bản vẽ."),
        ))

    def _warn_about_separate_views(self, views: list[PlanCluster]):
        clusters = []
        sizes = []
        for view in views:
            min_x, min_y, max_x, max_y = view.bounds
            size_m = [(max_x - min_x) * self.scale, (max_y - min_y) * self.scale]
            sizes.append(f"{size_m[0]:.3g} × {size_m[1]:.3g} m")
            clusters.append({"bounds_drawing_units": [round(coordinate, 4) for coordinate in view.bounds],
                             "size_m": [round(dimension, 4) for dimension in size_m],
                             "entity_count": view.entity_count, "counted_entities": view.counted_entities})
        self.warnings.append(CadWarning(
            code="MULTIPLE_PLAN_VIEWS", severity="warning",
            message=f"Phát hiện {len(clusters)} vùng hình học tách nhau ({', '.join(sizes)}). "
                    "Khối lượng từ các vùng đang được cộng chung và có thể bị tính cao.",
            value={"clusters": clusters},
            suggestion="Kiểm tra vùng nào là mặt bằng cần bóc tách và đối chiếu khối lượng trước khi chốt BOQ.",
        ))

    def _dash_shortfall(self, segments: list[LineString]) -> float:
        config = self.config
        if len(segments) < config.dash_min_count:
            return 0.0
        angle_step = math.radians(config.dash_angle_tolerance_deg)
        origin_x, origin_y = segments[0].coords[0]
        groups = defaultdict(list)
        for geometry in segments:
            (x1, y1), (x2, y2) = sorted(geometry.coords)
            angle = math.atan2(y2 - y1, x2 - x1)
            angle_bin = round(angle / angle_step)
            offset = -(x1 - origin_x) * math.sin(angle) + (y1 - origin_y) * math.cos(angle)
            tx, ty = math.cos(angle_bin * angle_step), math.sin(angle_bin * angle_step)
            start, end = sorted(((x1 - origin_x) * tx + (y1 - origin_y) * ty,
                                 (x2 - origin_x) * tx + (y2 - origin_y) * ty))
            groups[angle_bin, round(offset / config.dash_offset_tolerance_m)].append((start, end))

        def similar(first: float, second: float) -> bool:
            return math.isclose(first, second, rel_tol=config.dash_relative_tolerance,
                                abs_tol=config.dash_offset_tolerance_m)

        shortfall = 0.0
        for intervals in groups.values():
            intervals.sort()
            run_gaps = []
            for (start, end), (next_start, next_end) in zip(intervals, intervals[1:]):
                gap = next_start - end
                regular_pair = config.dash_min_gap_m <= gap <= config.dash_max_gap_m and similar(
                    end - start, next_end - next_start
                )
                if run_gaps and (not regular_pair or not similar(gap, run_gaps[0])):
                    if len(run_gaps) + 1 >= config.dash_min_count:
                        shortfall += sum(run_gaps)
                    run_gaps = []
                if regular_pair:
                    run_gaps.append(gap)
            if len(run_gaps) + 1 >= config.dash_min_count:
                shortfall += sum(run_gaps)
        return shortfall

    def finish(self, insunits: int, confirmed: bool, empty: bool) -> list[CadWarning]:
        config = self.config
        extents = analyze_plan_extents(
            self.extent_entities, self.counted_entities, trim_percent=config.plan_trim_percent,
            grid_divisions=config.plan_grid_divisions, min_core_entities=config.plan_min_core_entities,
            min_view_entities=config.plan_min_view_entities, min_cluster_share=config.plan_min_cluster_share,
            min_gap_cells=config.plan_min_gap_cells, min_gap_fraction=config.plan_min_gap_fraction,
        )
        if extents is not None:
            if not confirmed:
                self._warn_about_units(insunits, longest_side(extents.main_bounds), longest_side(extents.full_bounds))
            if len(extents.separate_views) >= 2:
                self._warn_about_separate_views(extents.separate_views)
        total = self.content["total"]
        if (total >= self.config.domain_min_entities and self.content["me"] / total <= self.config.domain_max_me_share
                and self.content["architecture"] / total >= self.config.domain_min_arch_share):
            self.warnings.append(CadWarning(
                code="DOMAIN_MISMATCH", severity="error", message="Bản vẽ có vẻ không thuộc bộ môn M&E.",
                value={"me_share": round(self.content["me"] / total, 4),
                       "architecture_share": round(self.content["architecture"] / total, 4)},
                suggestion="Kiểm tra lại bộ môn và chọn bản vẽ điện, nước hoặc điều hòa phù hợp.",
            ))
        for (layer, block), count in sorted(self.unexpanded.items()):
            self.warnings.append(CadWarning(
                code="UNEXPANDED_BLOCKS", severity="warning", layer=layer, block=block,
                message=f"Khối {block} được chèn {count} lần. Thiết bị hoặc tuyến bên trong chưa được bóc tách.",
                value={"insertions": count}, suggestion="Kiểm đếm nội dung trong khối trước khi chốt khối lượng.",
            ))
        for (layer, block), quantities in sorted(self.duplicates.items(), key=lambda row: (row[0][0], row[0][1] or "")):
            warning = CadWarning(
                code="DUPLICATE_GEOMETRY", severity="warning", layer=layer,
                message=f"Lớp {layer} có {len(quantities)} đối tượng chồng khít đang được tính thêm.",
                suggestion="Kiểm tra đối tượng vẽ đè trước khi chốt khối lượng.",
                value={"duplicate_count": len(quantities)},
            )
            if block is None:
                warning["value"]["extra_length_m"] = round(sum(quantities), 4)
                warning["message"] += f" Chiều dài tính thêm khoảng {sum(quantities):.3g} m."
            else:
                warning["block"] = block
                warning["value"]["extra_device_count"] = len(quantities)
            self.warnings.append(warning)
        for layer, geometry in sorted(self.dashes.items()):
            shortfall = self._dash_shortfall(geometry)
            if shortfall > 0:
                self.warnings.append(CadWarning(
                    code="EXPLODED_DASHED", severity="warning", layer=layer,
                    message=f"Lớp {layer} có các nét đứt rời. Tổng chiều dài có thể thiếu ít nhất {shortfall:.3g} m.",
                    value={"estimated_shortfall_m": round(shortfall, 4)},
                    suggestion="Kiểm tra chiều dài tuyến liên tục, gồm cả khoảng trống giữa các nét.",
                ))
        for layer in sorted(self.suspect_lengths.keys() | self.skipped_devices.keys()):
            length, devices = self.suspect_lengths.get(layer, 0), self.skipped_devices.get(layer, 0)
            if length >= self.config.suspect_layer_min_m or devices:
                self.warnings.append(CadWarning(
                    code="LAYER_ZERO_OR_SUSPECT", severity="warning", layer=layer,
                    message=f"Lớp {layer} cần kiểm tra. Đã tính {length:.3g} m, bỏ qua {devices} khối có tên M&E.",
                    value={"counted_length_m": round(length, 4), "skipped_devices": devices},
                    suggestion="Xác định tuyến và thiết bị M&E trên lớp này trước khi chốt khối lượng.",
                ))
        if empty:
            self.warnings.append(CadWarning(
                code="EMPTY_RESULT", severity="warning", message="Không bóc tách được thiết bị hoặc tuyến nào.",
                suggestion="Kiểm tra bộ môn, lớp và nội dung bản vẽ trước khi lập báo giá.",
            ))
        return self.warnings
