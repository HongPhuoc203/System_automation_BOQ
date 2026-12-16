"""Opt-in centreline estimates from closed CAD outlines inside INSERTs."""

from collections import defaultdict
from hashlib import sha256
from math import sqrt

import ezdxf
from ezdxf.math import Matrix44
from rtree import index
from shapely.geometry import Polygon

from app.core.config import settings


def source_key(block_name):
    # A separate BOQ identity keeps the original INSERT count and any manual edits.
    return ":outline:" + sha256(block_name.encode("utf-8")).hexdigest()


def closed_outlines(insert, matrix, path, names=()):
    block = insert.block()
    if block is None or block.name in names or block.block.is_xref or len(names) >= 3:
        return
    copies = insert.multi_insert() if insert.mcount > 1 else (insert,)
    for ordinal, copy in enumerate(copies):
        current = path if ordinal == 0 else f"{path}[{ordinal}]"
        transform = copy.matrix44() @ matrix
        for child in block:
            token = f"{current}/{child.dxf.handle}"
            kind = child.dxftype()
            if kind == "INSERT":
                yield from closed_outlines(child, transform, token, (*names, block.name))
            elif ((kind == "LWPOLYLINE" and child.closed)
                  or (kind == "POLYLINE" and child.is_2d_polyline and child.is_closed)):
                yield child, transform, token, len(names) + 1


def strip_width(area, perimeter):
    # The short side of the equivalent rectangle. For a constant-width right-
    # angle bend, area / width is the length of its midline around the corner.
    half = perimeter / 2
    discriminant = half * half - 4 * area
    if area <= 0 or discriminant <= 0:
        return None
    width = 2 * area / (half + sqrt(discriminant))
    if not settings.CAD_OUTLINE_MIN_WIDTH_M <= width <= settings.CAD_OUTLINE_MAX_WIDTH_M:
        return None
    return width if area / (width * width) >= settings.CAD_OUTLINE_MIN_ASPECT_RATIO else None


def clipped_outlines(parser, roots, takeoff, flattening_raw, region):
    for insert, layer, block, rule in roots:
        for child, matrix, path, depth in closed_outlines(insert, Matrix44(), insert.dxf.handle):
            try:
                line = parser._entity_to_linestring_m(child.copy().transform(matrix), takeoff.scale, flattening_raw)
            except (ValueError, ArithmeticError, ezdxf.DXFError, NotImplementedError):
                continue
            if line is None or not line.is_closed or len(line.coords) < 4:
                continue
            polygon = Polygon(line)
            if not polygon.is_valid or not (width := strip_width(polygon.area, polygon.length)):
                continue
            geometry = polygon.intersection(region) if region is not None else polygon
            for sheet, part in takeoff.route_parts(geometry):
                if part.area > 1e-9:
                    yield layer, block, sheet, part, width, {"path": path, "depth": depth,
                        "layer": child.dxf.layer, "entity_type": child.dxftype(), "rule": rule,
                        "width_mm": round(width * 1000, 3), "area_m2": round(part.area, 6),
                        "estimated_length_m": round(part.area / width, 4)}


def measure_outlines(parser, roots, takeoff, flattening_raw, region):
    tolerance = settings.CAD_OUTLINE_DUPLICATE_TOLERANCE_M
    spatial = defaultdict(index.Index)
    seen = defaultdict(list)
    groups = defaultdict(dict)
    for layer, block, sheet, part, width, source in clipped_outlines(parser, roots, takeoff, flattening_raw, region):
        sheet_id = str(sheet.id)
        spatial_key = layer, sheet_id
        tree, prev = spatial[spatial_key], seen[spatial_key]
        x0, y0, x1, y1 = part.bounds
        nearby = tree.intersection((x0-tolerance, y0-tolerance, x1+tolerance, y1+tolerance))
        previous = next((prev[i] for i in sorted(nearby) if abs(prev[i][1]-width) <= tolerance
                         and prev[i][0].hausdorff_distance(part) <= tolerance), None)
        if previous is None:
            tree.insert(len(prev), part.bounds)
            prev.append((part, width, source["path"], block))
        else:
            # Store duplicate evidence with the kept group, even across alternate block names.
            source["duplicate_of"] = previous[2]
            block = previous[3]
            width = previous[1]
        row = groups[layer, block].setdefault(sheet_id, {"sheet_id": sheet_id, "label": sheet.label,
            "length_rule": "block_outline_area_width", "outline_source_block": block, "widths": {}})
        band = round(width * 1000)
        group = row["widths"].setdefault(band, {"width_mm": band, "raw_outline_count": 0,
                                              "retained_outline_count": 0, "estimated_length_m": 0.0, "sources": []})
        source["retained"] = previous is None
        group["sources"].append(source)
        group["raw_outline_count"] += 1
        if previous is None:
            group["retained_outline_count"] += 1
            group["estimated_length_m"] += part.area / width
    return groups
