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
from shapely.geometry import Point, Polygon, box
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
SCALE = re.compile(r"\b1\s*[:/]\s*([1-9]\d{0,7})\b")
SCALE_LABEL = re.compile(r"^(?:TL|T[YI] LE|SCALE)\b")
ISO_A_FORMATS = {"A0": (841, 1189), "A1": (594, 841), "A2": (420, 594),
                 "A3": (297, 420), "A4": (210, 297), "A5": (148, 210)}


def scale_denominator(text):
    match = SCALE.search(text or "")
    return int(match[1]) if match else None


def caption_scale(caption, kind):
    text = fold(caption)
    if kind == "plan":
        text = re.split(r"\b(?:CHI TIET|MAT CAT|MAT DUNG)\b", text, maxsplit=1)[0]
    return scale_denominator(text)


def fold(text):
    text = unicodedata.normalize("NFKD", text.upper().replace("Đ", "D"))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def floor_key(text):
    floor = fold(text or "").removeprefix("TANG ").removeprefix("FLOOR ")
    return str(int(floor)) if floor.isdecimal() else floor


def layer_name(entity):
    return sanitize_utf8_text(str(entity.dxf.get("layer", "0")))


def extent2d(extent, scale):
    if not extent.has_data:
        return None
    out = tuple(v * scale for v in (extent.extmin.x, extent.extmin.y, extent.extmax.x, extent.extmax.y))
    return out if all(map(math.isfinite, out)) else None


def size(bounds):
    return bounds[2] - bounds[0], bounds[3] - bounds[1]


def sheet_ratio(bounds):
    short, long = sorted(size(bounds))
    return short > 0 and 1.30 <= long / short <= 1.55


@dataclass
class Caption:
    text: str
    point: tuple
    height: float
    layer: str
    source_key: str | None = None
    handle: str | None = None


@dataclass
class Region:
    bounds: tuple
    source: str
    priority: int
    captions: list = field(default_factory=list)
    corners: list = field(default_factory=list)

    def polygon(self):
        return Polygon(self.corners) if self.corners else box(*self.bounds)


def text_labels(entity, matrix, fonts, inherited="0", stack=(), source_path=()):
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
            points = position.x, position.y
            visual_height = matrix.transform_direction(Vec3(0, height, 0)).magnitude
            if all(map(math.isfinite, points)):
                handle = entity.dxf.handle
                yield Caption(value, points, visual_height, layer, "/".join((*source_path, str(handle))), handle)
    elif kind == "INSERT":
        name = entity.dxf.name
        block = entity.block()
        if name in stack:
            return
        references = entity.multi_insert() if entity.mcount > 1 else (entity,)
        for offset, insert in enumerate(references):
            instance = str(entity.dxf.handle) if entity.mcount <= 1 else f"{entity.dxf.handle}:{offset}"
            descendants = (*source_path, instance)
            attached = {attrib.dxf.tag.casefold() for attrib in insert.attribs}
            for attrib in insert.attribs:
                yield from text_labels(attrib, matrix, fonts, layer, stack, descendants)
            if block is None:
                continue
            transform = insert.matrix44() @ matrix
            for child in block:
                if child.dxftype() == "ATTDEF" and (
                    not child.is_const or child.dxf.tag.casefold() in attached
                ):
                    continue
                if child.dxftype() in TEXT | {"INSERT"}:
                    yield from text_labels(child, transform, fonts, layer, (*stack, name), descendants)


def rectangle(entity):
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
    xs, ys = [p.x for p in points], [p.y for p in points]
    polygon = Polygon(zip(xs, ys))
    if not polygon.is_valid or not polygon.area:
        return None
    bounds = min(xs), min(ys), max(xs), max(ys)
    w, h = size(bounds)
    eps = min(w, h) * 0.006
    axis_aligned = eps and all(
        min(abs(a - b), abs(c - d)) <= eps
        for a, b, c, d in zip(xs, xs[1:] + xs[:1], ys, ys[1:] + ys[:1])
    )
    enclosing = box(*bounds) if axis_aligned else polygon.minimum_rotated_rectangle
    if enclosing.geom_type != "Polygon" or enclosing.area - polygon.area > 0.012 * enclosing.area:
        return None
    vertices = list(enclosing.exterior.coords)[:-1]
    # DXF preserves corner order when a frame is copied and rotated. Retain
    # that origin and winding so relative positions can match at any angle.
    corners = [min(vertices, key=lambda vertex: math.dist(vertex, point)) for point in zip(xs, ys)]
    if len(set(corners)) != 4 or not sheet_ratio((0, 0, math.dist(corners[0], corners[1]), math.dist(corners[0], corners[3]))):
        return None
    return enclosing.bounds, corners


def line_frames(rows, minimum):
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
                yield Region(bounds, "/".join((h1, h2, left, right)), 2)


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
    floor_inferred: bool = False
    scale_denominator: int | None = None
    detail_scale_denominators: list[int] = field(default_factory=list)
    frame_corners: list = field(default_factory=list)

    def polygon(self):
        return Polygon(self.frame_corners) if self.frame_corners else box(*self.bounds)

    def dimensions(self):
        if not self.frame_corners:
            return size(self.bounds)
        origin, right, _, top = self.frame_corners
        return math.dist(origin, right), math.dist(origin, top)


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
                labels.extend(text_labels(entity, identity, fonts))
            except (ValueError, ArithmeticError, ezdxf.DXFError):
                pass
        if kind in POLYLINES:
            shape = rectangle(entity)
            declared = FRAME_LAYER.search(fold(layer))
            if shape:
                frames.append(Region(shape[0], handle, 2 if declared else 1, corners=shape[1]))
        elif titled:
            shape = extent2d(bbox.extents([entity], fast=True), 1.0)
            if shape and sheet_ratio(shape):
                frames.append(Region(shape, handle, 3))
        elif kind == "LINE" and FRAME_LAYER.search(fold(layer)):
            bounds = extent2d(bbox.extents([entity], fast=True), declared_scale)
            if bounds:
                edge_rows.append((entity, bounds))

    for frame in line_frames(edge_rows, 2.0):
        frame.bounds = tuple(value / declared_scale for value in frame.bounds)
        frames.append(frame)
    caption_points = STRtree([Point(*label.point) for label in labels if _classify(fold(label.text)) != "unknown"])
    frames = [(frame, frame.polygon()) for frame in frames]
    frames = [(frame, polygon) for frame, polygon in frames
              if frame.priority > 1 or len(caption_points.query(polygon, predicate="intersects"))]
    frames.sort(key=lambda entry: (-entry[0].priority, -entry[1].area, entry[0].source))
    unique = []
    polygons = []
    for frame, polygon in frames:
        if not any(polygon.intersection(prior).area >= 0.92 * polygon.area for prior in polygons):
            unique.append(frame)
            polygons.append(polygon)
    if not unique:
        return []

    regions = STRtree(polygons)
    for label in labels:
        normalized = fold(label.text)
        if not (TITLE.search(normalized) or _floor(normalized) or SCALE.search(normalized)):
            continue
        candidates = regions.query(Point(*label.point), predicate="intersects")
        if len(candidates):
            unique[min(candidates)].captions.append(label)
    sheets = []
    for frame in sorted(unique, key=lambda item: (-item.bounds[3], item.bounds[0], item.source)):
        titles = [label for label in frame.captions if _classify(fold(label.text)) != "unknown"]
        primary_title = min(titles, key=lambda label: (
            not bool(re.search(r"BANVE|TITLE|TEN[_ ]BAN", fold(label.layer))), label.point[1], -label.height,
        )) if titles else None
        caption = primary_title.text[:4000] if primary_title else ""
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
        ratio = caption_scale(caption, kind)
        detail_scales = {value for hint in hints if _classify(hint) == "detail" and hint != normalized
                         if (value := scale_denominator(hint))}
        if kind == "plan":
            detail_scales.update(value for tail in re.split(r"\b(?:CHI TIET|MAT CAT|MAT DUNG)\b", normalized)[1:]
                                 if (value := scale_denominator(tail)))
        standalone_scales = set()
        for label in frame.captions:
            label_text = fold(label.text)
            if not (SCALE.fullmatch(label_text) or SCALE_LABEL.match(label_text)):
                continue
            value = scale_denominator(label.text)
            if value is None:
                continue
            related = min(titles, key=lambda title: math.dist(title.point, label.point), default=None)
            if related and math.dist(related.point, label.point) <= 12 * max(related.height, label.height):
                if related is primary_title:
                    standalone_scales.add(value)
                elif _classify(fold(related.text)) == "detail":
                    detail_scales.add(value)
            elif re.search(r"BANVE|TITLE|TEN[_ ]BAN|KHUNG", fold(label.layer)):
                standalone_scales.add(value)
        if ratio is None and len(standalone_scales) == 1:
            ratio = next(iter(standalone_scales))
        sheets.append(SheetRegion(uuid5(drawing_id or NAMESPACE_URL, f"cad-frame:{frame.source}"),
                                  f"S{len(sheets) + 1:02}", caption, frame.bounds, kind, discipline, floor,
                                  workshop[1] if workshop else None, f"1:{ratio}" if ratio else None,
                                  included=kind == "plan", frame_handles=frame.source.split("/"),
                                  scale_denominator=ratio, detail_scale_denominators=sorted(detail_scales),
                                  frame_corners=frame.corners))
    return sheets


DISCIPLINES = {
    "switch": r"CONG TAC|SWITCH(?:ES)?",
    "socket": r"O CAM|SOCKETS?|RECEPTACLES?",
    "tray": r"MANG CAP|THANG CAP|CABLE TRAYS?",
    "lighting": r"CHIEU SANG|LIGHTING|LIGHTS?|LAMPS?|DEN|LED",
    "plumbing": r"CAP NUOC|THOAT NUOC|VE SINH|PLUMBING|WATER|SANITARY|LAVABO|WC|BON CAU",
    "hvac": r"HVAC|DIEU HOA|THONG GIO|ONG DONG|VRF|VRV|AHU|FCU",
    "electrical": r"DIEN|ELECTRICAL|POWER|TU DIEN",
}


def disciplines(text):
    normalized = re.sub(r"[_-]", " ", fold(text or ""))
    return {name for name, pattern in DISCIPLINES.items() if re.search(rf"\b(?:{pattern})\b", normalized)}


def block_discipline(rule):
    if rule.get("device_class"):
        return rule["device_class"]
    hints = disciplines(rule.get("item_name")) if rule.get("action") == "map" else set()
    if hints - {"electrical"}:
        hints.discard("electrical")
    return next(iter(hints)) if len(hints) == 1 else None


def discipline_score(device_class, sheet):
    tag = (sheet.discipline_guess or "").strip().lower()
    specific = disciplines(sheet.caption) - {"electrical"}
    # An edited specific tag is authoritative. Captions refine generic electrical tags.
    if tag and tag != "electrical":
        return 2 if device_class == tag else 0
    if device_class in specific:
        return 2
    electrical_classes = {"switch", "socket", "tray", "lighting"}
    if tag == "electrical" or specific & electrical_classes:
        return 2 if device_class == "electrical" and not specific else int(device_class in electrical_classes | {"electrical"})
    return int(tag == "" and not specific and device_class is not None)


class SheetTakeoff:
    def __init__(self, sheets, scale, tolerance_m):
        self.sheets = sheets
        self.by_id = {sheet.id: sheet for sheet in sheets}
        self.scale = scale
        self.tolerance = tolerance_m
        self.ordered = sorted(sheets, key=lambda sheet: (math.prod(sheet.dimensions()), sheet.label, str(sheet.id)))
        self.included = [sheet for sheet in self.ordered if sheet.included]
        self.frames = [Polygon([(x*scale, y*scale) for x, y in sheet.polygon().exterior.coords])
                       for sheet in self.ordered]
        self.tree = STRtree(self.frames)
        self.positions = defaultdict(index.Index)
        self.matches = defaultdict(list)
        self.repetitions = defaultdict(Counter)

    def sheet_at(self, point, included_only=True):
        candidates = self.tree.query(point, predicate="intersects")
        if len(candidates):
            sheet = self.ordered[min(candidates)]
            return sheet if sheet.included or not included_only else None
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
        if sheet.frame_corners:
            origin, right, _, top = sheet.frame_corners
            x, y = point.x - origin[0]*self.scale, point.y - origin[1]*self.scale
            return tuple((x*(end[0]-origin[0]) + y*(end[1]-origin[1])) / math.dist(origin, end)
                         for end in (right, top))
        return point.x - sheet.bounds[0] * self.scale, point.y - sheet.bounds[1] * self.scale

    def infer_floors(self, candidates, legacy=False):
        fingerprints = defaultdict(set)
        for name, sheet, point in candidates:
            if sheet is not None:
                x, y = self.relative(sheet, point)
                fingerprints[sheet.id].add((name, round(x / self.tolerance), round(y / self.tolerance)))
        anchors = [sheet for sheet in self.included if sheet.floor_guess
                   and (not legacy or sheet.confirmed or _floor(fold(sheet.caption)))]
        for sheet in self.included:
            if sheet.confirmed or (sheet.floor_guess and (not legacy or sheet in anchors)):
                continue
            pattern = fingerprints[sheet.id]
            floors = {other.floor_guess for other in anchors
                      if sheet.workshop_guess == other.workshop_guess
                      and len(pattern & fingerprints[other.id]) >= max(3, len(pattern) * 0.5)}
            if len(floors) == 1:
                inferred = next(iter(floors))
                if not legacy or sheet.floor_guess == inferred:
                    sheet.floor_guess = inferred
                    sheet.floor_inferred = True

    def _placement_group(self, name, sheet, point):
        key = (fold(sheet.workshop_guess or ""), floor_key(sheet.floor_guess), name.casefold())
        x, y = self.relative(sheet, point)
        t = self.tolerance
        tree, matches = self.positions[key], self.matches[key]
        for ordinal in sorted(tree.intersection((x-t, y-t, x+t, y+t))):
            px, py, seen = matches[ordinal]
            if sheet.id not in seen and math.hypot(px-x, py-y) <= t:
                seen.add(sheet.id)
                return key, ordinal
        tree.insert(len(matches), (x, y, x, y))
        matches.append((x, y, {sheet.id}))
        return key, len(matches) - 1

    def resolve_repeats(self, candidates):
        groups = defaultdict(list)
        for handle, (name, sheet, point, rule) in candidates.items():
            if sheet is not None and sheet.floor_guess and rule.get("deduplicate", True):
                group = self._placement_group(name, sheet, point)
                groups[group].append((handle, name, sheet, rule))
        decisions = {}
        flagged = defaultdict(set)
        for members in groups.values():
            if len(members) == 1:
                continue
            device_class = block_discipline(members[0][3])
            winner = max(members, key=lambda member: discipline_score(device_class, member[2]))
            winner_handle, name, winner_sheet, _ = winner
            score = discipline_score(device_class, winner_sheet)
            if score == 2:
                reason = "discipline_match"
            elif device_class:
                reason = "no_matching_sheet"
            else:
                reason = "unknown_device_class"
            sources = [{"handle": handle, "sheet_id": str(sheet.id), "sheet": sheet.label}
                       for handle, _, sheet, _ in members]
            for handle, _, sheet, _ in members:
                retained = handle == winner_handle
                self.repetitions[name][sheet.id] += int(not retained)
                decisions[handle] = {"source_handle": handle, "winner_handle": winner_handle,
                                     "winner_sheet_id": str(winner_sheet.id), "winner_sheet": winner_sheet.label,
                                     "device_class": device_class, "rule": reason, "retained": retained}
                if retained:
                    decisions[handle]["sources"] = sources
            if reason != "discipline_match":
                flagged[name].add(reason)
        warnings = [CadWarning(code="CAD_DEDUP_DISCIPLINE_REVIEW", severity="warning", block=name,
                               message=f"Cần rà soát tờ giữ lại của block {name}: chưa rõ loại thiết bị hoặc thiếu tờ đúng bộ môn.",
                               suggestion="Xác nhận loại thiết bị và bộ môn của tờ, hoặc tắt gộp trùng cho block này.",
                               value={"rules": sorted(reasons)}) for name, reasons in sorted(flagged.items())]
        return decisions, warnings

    def warnings(self, insunits, confirmed):
        warnings = [CadWarning(code="REPEATED_ACROSS_SHEETS", severity="warning", block=name,
                               message=f"Đã loại {sum(saved.values())} vị trí lặp của {name} giữa các tờ cùng tầng.",
                               suggestion="Kiểm tra tầng và tắt gộp trùng của block khi các thiết bị là riêng biệt.",
                               value={"sheets": [self.by_id[key].label for key in saved], "sheet_ids": [str(key) for key in saved],
                                      "saved_count": sum(saved.values())})
                    for name, saved in sorted(self.repetitions.items())]
        plans = [sheet for sheet in self.included if sheet.type_guess == "plan"]
        if len(plans) > 1:
            warnings.append(CadWarning(code="MULTIPLE_PLAN_VIEWS", severity="warning", message=f"Đang cộng khối lượng từ {len(plans)} tờ mặt bằng.",
                                       suggestion="Kiểm tra phạm vi từng tờ và các tầng trước khi chốt BOQ.",
                                       value={"sheets": [sheet.label for sheet in plans]}))
        if not confirmed:
            for check in self.scale_checks(insunits):
                if check["error_pct"] > 15:
                    warnings.append(CadWarning(code="UNITS_SUSPECT", severity="error",
                                               message=f"Khung {check['sheet']} và tỷ lệ {check['scale_text']} không khớp khổ A theo đơn vị khai báo.",
                                               suggestion="Xác nhận đơn vị hoặc sửa tỷ lệ của tờ.", value=check))
        return warnings

    def scale_checks(self, insunits):
        for sheet in self.included:
            ratio = sheet.scale_denominator or scale_denominator(sheet.scale_text)
            if ratio is None:
                continue
            factor = INSUNITS_TO_METERS.get(insunits, 0.001) * 1000 / ratio
            paper = sorted(side * factor for side in sheet.dimensions())
            deviations = {name: max(abs(value / nominal - 1) for value, nominal in zip(paper, dims))
                          for name, dims in ISO_A_FORMATS.items()}
            closest = min(deviations, key=deviations.get)
            yield {"sheet": sheet.label, "scale_text": f"1:{ratio}", "paper_format": closest,
                   "paper_mm": [round(value, 2) for value in paper], "error_pct": deviations[closest]*100}
