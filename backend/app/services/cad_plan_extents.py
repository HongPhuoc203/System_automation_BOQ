from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from ezdxf import bbox
from ezdxf.entities import DXFEntity
from numpy.typing import NDArray


Bounds = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class PlanCluster:
    bounds: Bounds
    entity_count: int
    counted_entities: int

    @property
    def extent(self) -> float:
        return longest_side(self.bounds)


@dataclass(frozen=True, slots=True)
class PlanExtents:
    full_bounds: Bounds
    main_bounds: Bounds
    separate_views: list[PlanCluster]


def longest_side(bounds: Bounds) -> float:
    min_x, min_y, max_x, max_y = bounds
    return max(max_x - min_x, max_y - min_y)


def _entity_bounds(entity: DXFEntity) -> Bounds | None:
    if entity.dxftype() == "INSERT":
        point = entity.dxf.insert
        return point.x, point.y, point.x, point.y
    extent = bbox.extents((entity,), fast=True)
    if extent.has_data:
        return extent.extmin.x, extent.extmin.y, extent.extmax.x, extent.extmax.y
    return None


def _trimmed_bounds(bounds: NDArray[np.float64], trim_percent: float) -> Bounds:
    lower = np.percentile(bounds[:, :2], trim_percent, axis=0)
    upper = np.percentile(bounds[:, 2:], 100 - trim_percent, axis=0)
    return float(lower[0]), float(lower[1]), float(upper[0]), float(upper[1])


def _connected_groups(centres: NDArray[np.float64], cell_width: float) -> list[list[int]]:
    grid: dict[tuple[int, int] | tuple[float, float], list[int]] = defaultdict(list)
    origin_x, origin_y = np.median(centres, axis=0)
    for entity_index, (x, y) in enumerate(centres):
        cell = (math.floor((x - origin_x) / cell_width), math.floor((y - origin_y) / cell_width)) if cell_width else (x, y)
        grid[cell].append(entity_index)
    if not cell_width:
        return sorted(grid.values(), key=lambda group: (-len(group), group[0]))

    remaining = set(grid)
    groups = []
    for first_cell in grid:
        if first_cell not in remaining:
            continue
        remaining.remove(first_cell)
        pending = [first_cell]
        group = []
        while pending:
            x, y = pending.pop()
            group.extend(grid[x, y])
            for dx, dy in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
                adjacent = (x + dx, y + dy)
                if adjacent in remaining:
                    remaining.remove(adjacent)
                    pending.append(adjacent)
        groups.append(group)
    return sorted(groups, key=lambda group: (-len(group), float(centres[group, 0].min()), float(centres[group, 1].min())))


def _gap(first: Bounds, second: Bounds) -> float:
    x = max(first[0] - second[2], second[0] - first[2], 0)
    y = max(first[1] - second[3], second[1] - first[3], 0)
    return math.hypot(x, y)


def analyze_plan_extents(
    entities: list[DXFEntity], counted: set[int], *, trim_percent: float, grid_divisions: int,
    min_core_entities: int, min_view_entities: int, min_cluster_share: float,
    min_gap_cells: float, min_gap_fraction: float,
) -> PlanExtents | None:
    rectangles = []
    counted_rows = []
    for entity in entities:
        extent = _entity_bounds(entity)
        if extent is not None and all(math.isfinite(value) for value in extent):
            rectangles.append(extent)
            counted_rows.append(id(entity) in counted)
    if not rectangles:
        return None

    bounds = np.asarray(rectangles)
    min_x, min_y = bounds[:, :2].min(axis=0)
    max_x, max_y = bounds[:, 2:].max(axis=0)
    full_bounds = (float(min_x), float(min_y), float(max_x), float(max_y))
    centres = (bounds[:, :2] + bounds[:, 2:]) / 2
    lower, upper = np.percentile(centres, [trim_percent, 100 - trim_percent], axis=0)
    cell_width = float(max(upper - lower)) / grid_divisions
    groups = _connected_groups(centres, cell_width)
    minimum_share = math.ceil(min_cluster_share * len(bounds))
    main = _trimmed_bounds(bounds, trim_percent)
    if len(groups[0]) >= max(min_core_entities, minimum_share):
        core = _trimmed_bounds(bounds[groups[0]], trim_percent)
        if longest_side(core) > 0:
            main = core

    separate_views = []
    for group in groups:
        if len(group) < max(min_view_entities, minimum_share):
            break
        counted_entities = sum(counted_rows[row] for row in group)
        if not counted_entities:
            continue
        cluster = PlanCluster(_trimmed_bounds(bounds[group], trim_percent), len(group), counted_entities)
        if cluster.extent <= 0:
            continue
        if all(_gap(cluster.bounds, previous.bounds) >= max(
            min_gap_cells * cell_width, min_gap_fraction * min(cluster.extent, previous.extent),
        ) for previous in separate_views):
            separate_views.append(cluster)
    return PlanExtents(full_bounds, main, separate_views)
