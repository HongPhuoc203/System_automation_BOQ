"""Model-space sheet frames and captions, extracted from the CAD sheet diagnostic."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
import math
import re
import unicodedata
from uuid import NAMESPACE_URL, UUID, uuid5

import ezdxf
from ezdxf import bbox
from ezdxf.math import Matrix44, Vec3
from shapely.geometry import Point, box
from shapely.strtree import STRtree
from rtree import index

from app.services.cad_parser import decode_vietnamese_cad_text, sanitize_utf8_text
from app.services.cad_warnings import CadWarning, INSUNITS_TO_METERS


TEXT = {"TEXT", "MTEXT", "ATTRIB", "ATTDEF"}


POLYLINES = {"LWPOLYLINE", "POLYLINE"}


TITLE = re.compile(r"\b(?:MAT BANG|SO DO|CHI TIET|BANG THONG KE|MAT CAT|MAT DUNG|T[YI] LE|DANH MUC|MUC LUC|CHU GIAI|NHA XUONG)\b")


FRAME_LAYER = re.compile(r"(?:^|[\W_])(?:KCS[_ -]BORDER|BORDER|FRAME|NET[_ -]KHUNG|KHUNG[_ -]IN|KHUNGTEN)(?:$|[\W_])")


TITLE_INSERTS = {"KHUNG KC M1", "KTDIENPT", "TNUOCPT"}


GENERIC_TITLE_INSERT = re.compile(r"\b(?:TITLE[ _-]*BLOCK|SHEET[ _-]+FRAME|KHUNG[ _-]+TEN|KHUNG[ _-]+BAN[ _-]+VE)\b")


INLINE_FONT = re.compile(r"\\[Ff]([^;|]+)[^;]*;")


def fold(text):
    text = unicodedata.normalize("NFKD", text.upper().replace("Đ", "D"))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def layer_name(entity):
    return sanitize_utf8_text(str(entity.dxf.get("layer", "0")))


def extent2d(extent, scale):
    if not extent.has_data:
        return None
    out = tuple(v * scale for v in (extent.extmin.x, extent.extmin.y, extent.extmax.x, extent.extmax.y))
    return out if all(map(math.isfinite, out)) else None


def size(bounds):
    return bounds[2] - bounds[0], bounds[3] - bounds[1]


def area(bounds):
    w, h = size(bounds)
    return w * h


def point_distance(point, bounds):
    x, y = point
    return math.hypot(max(bounds[0] - x, x - bounds[2], 0), max(bounds[1] - y, y - bounds[3], 0))


def intersection_area(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def sheet_ratio(bounds):
    short, long = sorted(size(bounds))
    return short > 0 and 1.30 <= long / short <= 1.55


@dataclass
class Caption:
    text: str
    point: tuple
    height: float
    source: str
    kind: str
    layer: str


@dataclass
class Region:
    bounds: tuple
    method: str
    source: str
    layout: str
    priority: int
    captions: list = field(default_factory=list)


def text_labels(entity, matrix, scale, fonts, path, inherited="0", stack=()):
    kind = entity.dxftype()
    layer = layer_name(entity)
    layer = inherited if layer == "0" else layer
    if kind in TEXT:
        content = entity
        if kind in {"ATTRIB", "ATTDEF"} and entity.has_embedded_mtext_entity:
            content = entity.virtual_mtext_entity()
        if content.dxftype() == "MTEXT":
            raw = content.plain_text(fast=False)
            font_switches = sorted(set(INLINE_FONT.findall(content.text)))
            anchor, height = content.dxf.insert, content.dxf.char_height
        else:
            raw = str(content.dxf.text)
            font_switches = []
            _, point, _ = content.get_placement()
            anchor, height = content.ocs().to_wcs(point), content.dxf.height
        style = str(content.dxf.style).lower()
        font = font_switches[0] if len(font_switches) == 1 else fonts.get(style, style)
        value = decode_vietnamese_cad_text(raw, font).strip()
        if value:
            position = matrix.transform(anchor)
            points = position.x * scale, position.y * scale
            visual_height = matrix.transform_direction(Vec3(0, height, 0)).magnitude * scale
            if all(map(math.isfinite, points)):
                yield Caption(value, points, visual_height, path, kind, layer)
    elif kind == "INSERT":
        name = entity.dxf.name
        block = entity.block()
        if name in stack:
            return
        references = entity.multi_insert() if entity.mcount > 1 else (entity,)
        for number, insert in enumerate(references, 1):
            trace = f"{path}/{sanitize_utf8_text(name)}[{number}]"
            attached = {attrib.dxf.tag.casefold() for attrib in insert.attribs}
            for attrib in insert.attribs:
                yield from text_labels(attrib, matrix, scale, fonts, trace, layer, stack)
            if block is None:
                continue
            transform = insert.matrix44() @ matrix
            for child in block:
                if child.dxftype() == "ATTDEF" and (
                    not child.is_const or child.dxf.tag.casefold() in attached
                ):
                    continue
                if child.dxftype() in TEXT | {"INSERT"}:
                    yield from text_labels(child, transform, scale, fonts, trace, layer, (*stack, name))


def rectangle(entity, scale):
    if entity.dxftype() == "LWPOLYLINE":
        points = list(entity.vertices_in_wcs())
        closed = entity.closed
        if entity.has_arc:
            return None
    else:
        if not entity.is_2d_polyline:
            return None
        elevation = entity.dxf.elevation.z
        points = [entity.ocs().to_wcs(Vec3(p.x, p.y, elevation)) for p in entity.points()]
        closed = entity.is_closed
        if entity.has_arc:
            return None
    if len(points) == 5 and points[0].isclose(points[-1]):
        points.pop()
        closed = True
    if len(points) != 4 or not closed:
        return None
    xs, ys = [p.x * scale for p in points], [p.y * scale for p in points]
    bounds = min(xs), min(ys), max(xs), max(ys)
    w, h = size(bounds)
    eps = min(w, h) * 0.006
    if eps and all(
        min(abs(a - b), abs(c - d)) <= eps
        for a, b, c, d in zip(xs, xs[1:] + xs[:1], ys, ys[1:] + ys[:1])
    ):
        return bounds
    return None


def line_frames(rows, layout, minimum):
    """Join the four separate straight edges used by some frame layers."""
    horizontals = defaultdict(list)
    verticals = defaultdict(list)
    for entity, bounds in rows:
        if entity.dxftype() != "LINE" or not FRAME_LAYER.search(fold(layer_name(entity))):
            continue
        a, b, c, d = bounds
        if d - b <= 0.002 and c - a >= minimum:
            horizontals[(round(a, 2), round(c, 2))].append((b, entity.dxf.handle))
        elif c - a <= 0.002 and d - b >= minimum:
            verticals[(round(b, 2), round(d, 2))].append((a, entity.dxf.handle))
    for (a, c), horizontal in horizontals.items():
        for (y1, h1), (y2, h2) in combinations(horizontal, 2):
            b, d = sorted((y1, y2))
            bounds = a, b, c, d
            if min(size(bounds)) < minimum or not sheet_ratio(bounds):
                continue
            sides = verticals[round(b, 2), round(d, 2)]
            left = next((handle for x, handle in sides if abs(x - a) <= 0.015), None)
            right = next((handle for x, handle in sides if abs(x - c) <= 0.015), None)
            if left and right:
                yield Region(bounds, "Four LINE frame edges", "/".join((h1, h2, left, right)), layout, 2)


@dataclass(slots=True)
class SheetRegion:
    id: UUID
    label: str
    caption: str
    bounds: tuple[float, float, float, float]
    type_guess: str
    discipline_guess: str | None = None
    floor_guess: str | None = None
    workshop_guess: str | None = None
    scale_text: str | None = None
    included: bool = False
    confirmed: bool = False
    frame_handles: list[str] = field(default_factory=list)


def is_title_insert(name):
    normalized = fold(name)
    return normalized in TITLE_INSERTS or bool(GENERIC_TITLE_INSERT.search(normalized))


def _classify(text):
    for kind, pattern in (
        ("index", r"DANH MUC|MUC LUC|^BIA\b"), ("legend", r"BANG THONG KE|CHU GIAI"),
        ("detail", r"^(?:CHI TIET|MAT CAT|MAT DUNG)"), ("schematic", r"^SO DO"), ("plan", r"^MAT BANG"),
    ):
        if re.search(pattern, text):
            return kind
    return "unknown"


def _floor(text):
    if re.search(r"\b(?:TANG HAM|BASEMENT)\b", text):
        return "Hầm"
    if re.search(r"\b(?:TANG MAI|ROOF)\b", text):
        return "Mái"
    match = re.search(r"\b(?:TANG|FLOOR)\s+0*(\d+)\b", text)
    return match[1] if match else None


def detect_sheets(doc, declared_scale, fonts, drawing_id=None):
    frames, edge_rows, labels = [], [], []
    identity = Matrix44()
    for entity in doc.modelspace():
        kind = entity.dxftype()
        layer = layer_name(entity)
        handle = str(entity.dxf.handle)
        titled = kind == "INSERT" and is_title_insert(str(entity.dxf.name))
        if kind in TEXT or titled:
            try:
                labels.extend(text_labels(entity, identity, 1.0, fonts, handle))
            except (ValueError, ArithmeticError, ezdxf.DXFError):
                pass
        if kind in POLYLINES:
            shape = rectangle(entity, 1.0)
            declared = FRAME_LAYER.search(fold(layer))
            if shape and sheet_ratio(shape):
                frames.append(Region(shape, "rectangle", handle, "Model", 2 if declared else 1))
        elif titled:
            shape = extent2d(bbox.extents([entity], fast=True), 1.0)
            if shape and sheet_ratio(shape):
                frames.append(Region(shape, "title insert", handle, "Model", 3))
        elif kind == "LINE" and FRAME_LAYER.search(fold(layer)):
            bounds = extent2d(bbox.extents([entity], fast=True), declared_scale)
            if bounds:
                edge_rows.append((entity, bounds))

    for frame in line_frames(edge_rows, "Model", 2.0):
        frame.bounds = tuple(value / declared_scale for value in frame.bounds)
        frames.append(frame)
    titles = STRtree([Point(*label.point) for label in labels if _classify(fold(label.text)) != "unknown"])
    frames = [frame for frame in frames if frame.priority > 1 or len(titles.query(box(*frame.bounds), predicate="intersects"))]
    frames.sort(key=lambda frame: (-frame.priority, -area(frame.bounds), frame.source))
    unique = []
    for frame in frames:
        if not any(intersection_area(frame.bounds, prior.bounds) >= 0.92 * area(frame.bounds) for prior in unique):
            unique.append(frame)
    if not unique:
        return []

    regions = STRtree([box(*frame.bounds) for frame in unique])
    for label in labels:
        normalized = fold(label.text)
        if not (TITLE.search(normalized) or _floor(normalized) or re.search(r"\b1\s*:\s*\d+\b", normalized)):
            continue
        candidates = regions.query(Point(*label.point), predicate="intersects")
        if len(candidates):
            unique[min(candidates)].captions.append(label)
    sheets = []
    for frame in sorted(unique, key=lambda item: (-item.bounds[3], item.bounds[0], item.source)):
        titles = [label for label in frame.captions if _classify(fold(label.text)) != "unknown"]
        caption = min(titles, key=lambda label: (
            not bool(re.search(r"BANVE|TITLE|TEN[_ ]BAN", fold(label.layer))), label.point[1], -label.height,
        )).text[:4000] if titles else ""
        kind = _classify(fold(caption))
        if frame.priority == 1 and not caption:
            continue
        hints = [fold(label.text) for label in frame.captions]
        floors = {value for value in (_floor(hint) for hint in hints) if value}
        floor = _floor(fold(caption)) or (next(iter(floors)) if len(floors) == 1 else None)
        normalized = fold(caption)
        discipline = next((name for name, pattern in (
            ("plumbing", r"CAP NUOC|THOAT NUOC|VE SINH"), ("electrical", r"DIEN|CHIEU SANG|O CAM|MANG CAP"),
            ("hvac", r"DIEU HOA|THONG GIO|ONG DONG"),
        ) if re.search(pattern, normalized)), None)
        workshop = re.search(r"\b(?:NHA XUONG|XUONG|WORKSHOP)\s+0*(\d+)", normalized)
        scale = re.search(r"\b1\s*:\s*([1-9]\d*)\b", normalized)
        if scale is None:
            scales = {match[1] for hint in hints if re.match(r"^(?:TL|TY LE|SCALE)\b", hint)
                      if (match := re.search(r"\b1\s*:\s*([1-9]\d*)\b", hint))}
            scale_text = f"1:{next(iter(scales))}" if len(scales) == 1 else None
        else:
            scale_text = f"1:{scale[1]}"
        sheets.append(SheetRegion(uuid5(drawing_id or NAMESPACE_URL, f"cad-frame:{frame.source}"),
                                  f"S{len(sheets) + 1:02}", caption, frame.bounds, kind, discipline, floor,
                                  workshop[1] if workshop else None, scale_text, included=kind == "plan",
                                  frame_handles=frame.source.split("/")))
    return sheets


class SheetTakeoff:
    def __init__(self, sheets, scale, tolerance_m):
        self.sheets = sheets
        self.by_id = {sheet.id: sheet for sheet in sheets}
        self.scale = scale
        self.tolerance = tolerance_m
        self.ordered = sorted(sheets, key=lambda sheet: (area(sheet.bounds), sheet.label, str(sheet.id)))
        self.included = [sheet for sheet in self.ordered if sheet.included]
        self.frames = [box(*(value * scale for value in sheet.bounds)) for sheet in self.ordered]
        self.tree = STRtree(self.frames)
        self.positions = defaultdict(index.Index)
        self.matches = defaultdict(list)
        self.repetitions = defaultdict(Counter)

    def sheet_at(self, point):
        candidates = self.tree.query(point, predicate="intersects")
        if len(candidates):
            sheet = self.ordered[min(candidates)]
            return sheet if sheet.included else None
        return None

    def route_parts(self, line):
        remaining = line
        for ordinal in sorted(self.tree.query(line, predicate="intersects")):
            part = remaining.intersection(self.frames[ordinal])
            if part.length > 1e-6:
                sheet = self.ordered[ordinal]
                if sheet.included:
                    yield sheet, part
                remaining = remaining.difference(part)

    def relative(self, sheet, point):
        return point.x - sheet.bounds[0] * self.scale, point.y - sheet.bounds[1] * self.scale

    def infer_floors(self, candidates):
        fingerprints = defaultdict(set)
        for name, sheet, point in candidates:
            if sheet is not None:
                x, y = self.relative(sheet, point)
                fingerprints[sheet.id].add((name, round(x / self.tolerance), round(y / self.tolerance)))
        anchors = [sheet for sheet in self.included if sheet.floor_guess]
        for sheet in self.included:
            if sheet.floor_guess or sheet.confirmed:
                continue
            pattern = fingerprints[sheet.id]
            floors = {other.floor_guess for other in anchors
                      if sheet.workshop_guess == other.workshop_guess
                      and len(pattern & fingerprints[other.id]) >= max(3, len(pattern) * 0.5)}
            if len(floors) == 1:
                sheet.floor_guess = next(iter(floors))

    def is_repeat(self, name, sheet, point):
        if sheet is None or not sheet.floor_guess:
            return False
        floor = fold(sheet.floor_guess).removeprefix("TANG ").removeprefix("FLOOR ")
        if floor.isdecimal():
            floor = str(int(floor))
        key = (fold(sheet.workshop_guess or ""), floor, name.casefold())
        x, y = self.relative(sheet, point)
        t = self.tolerance
        tree, matches = self.positions[key], self.matches[key]
        for ordinal in sorted(tree.intersection((x-t, y-t, x+t, y+t))):
            px, py, previous, seen = matches[ordinal]
            if sheet.id not in seen and math.hypot(px-x, py-y) <= t:
                seen.add(sheet.id)
                self.repetitions[name][previous.id] += 0
                self.repetitions[name][sheet.id] += 1
                return True
        tree.insert(len(matches), (x, y, x, y))
        matches.append((x, y, sheet, {sheet.id}))
        return False

    def warnings(self, insunits, confirmed):
        warnings = [CadWarning(code="REPEATED_ACROSS_SHEETS", severity="warning", block=name,
                               message=f"Đã loại {sum(saved.values())} vị trí lặp của {name} giữa các tờ cùng tầng.",
                               suggestion="Kiểm tra tầng và tắt gộp trùng của block khi các thiết bị là riêng biệt.",
                               value={"sheets": [self.by_id[key].label for key in saved], "saved_count": sum(saved.values())})
                    for name, saved in sorted(self.repetitions.items())]
        plans = [sheet for sheet in self.included if sheet.type_guess == "plan"]
        if len(plans) > 1:
            warnings.append(CadWarning(code="MULTIPLE_PLAN_VIEWS", severity="warning", message=f"Đang cộng khối lượng từ {len(plans)} tờ mặt bằng.",
                                       suggestion="Kiểm tra phạm vi từng tờ và các tầng trước khi chốt BOQ.",
                                       value={"sheets": [sheet.label for sheet in plans]}))
        for sheet in self.included:
            ratio = re.fullmatch(r"\s*1\s*:\s*([1-9]\d*)\s*", sheet.scale_text or "")
            if confirmed or ratio is None:
                continue
            factor = INSUNITS_TO_METERS.get(insunits, 0.001) * 1000 / int(ratio[1])
            paper = sorted(side * factor for side in size(sheet.bounds))
            a_formats = [(841, 1189), (594, 841), (420, 594), (297, 420), (210, 297), (148, 210)]
            if not any(all(abs(value / nominal - 1) <= 0.15 for value, nominal in zip(paper, dimensions)) for dimensions in a_formats):
                warnings.append(CadWarning(code="UNITS_SUSPECT", severity="error",
                                           message=f"Khung {sheet.label} và tỷ lệ {sheet.scale_text} không khớp khổ A theo đơn vị khai báo.",
                                           suggestion="Xác nhận đơn vị hoặc sửa tỷ lệ của tờ.",
                                           value={"sheet": sheet.label, "paper_mm": [round(value, 2) for value in paper]}))
        return warnings
