"""Measure and trace CAD evidence without changing the production parser."""

from collections import Counter, defaultdict
from dataclasses import fields
import math
from pathlib import Path
import re
import sys
from uuid import UUID

import ezdxf
from ezdxf import bbox
from ezdxf.math import Matrix44
from shapely import unary_union
from shapely.geometry import Point
from shapely.strtree import STRtree

from benchmarks.live import ROOT
from benchmarks.quote import folded

# The application imports are geometry helpers only. No application DB session is used.
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import settings
from app.services.cad_parser import CadParserService, is_ignored_layer_name, sanitize_utf8_text
from app.services.cad_sheets import SheetRegion, SheetTakeoff, is_title_insert, text_labels
from app.services.cad_warnings import DEFAULT_CAD_WARNING_CONFIG, INSUNITS_TO_METERS, LINE_TYPES


SWITCHES = frozenset({"*U159", "*U160", "*U161", "*U168", "*U169", "*U170"})
TRAYS = frozenset({"dien 1", "mang t1"})
LUMINAIRES = frozenset({"$equip$00001160", "$equip_u$00000126(microso-148gb2l)", "l10", "l75", "*u264"})
TEXT_TYPES = {"TEXT", "MTEXT", "ATTRIB", "ATTDEF"}
SIZE_PATTERNS = {
    "pipe": re.compile(r"(?:\bD(?:N)?\s*\d{2,3}\b|[ØøΦφ⌀]\s*\d+(?:[.,]\d+)?|\b(?:ong|pipe)\s+\d+(?:[.,]\d+)?)", re.I),
    "tray": re.compile(r"\b(?:[hw]\s*\d{2,4}\s*[x×]\s*[\dhw]\s*\d{0,4}|(?:mang cap|thang mang|tray)\s+\d+\s*[x×]\s*\d+)", re.I),
    "cable": re.compile(r"(?:\d\s*[x×]\s*(?:\([\dXx×., ]+\)|\d+(?:[.,]\d+)?)\s*(?:\+\s*e\s*\d+(?:[.,]\d+)?)?\s*(?:mm2|mm²)\b|Cu/|XLPE)", re.I),
}
LAYER_FAMILIES = {
    "condensate": re.compile(r"nuoc[ _-]*ngung|condens|cond[ _-]*drain|drain[ _-]*pipe"),
    "copper": re.compile(r"ong[ _-]*dong|copper|ong[ _-]*gas|text[ _-]*gas|(?:pipe|line)[ _-]*vrf"),
    "tray": re.compile(r"thang[ _-]*mang|mang[ _-]*cap|cable[ _-]*tray"),
    "cable": re.compile(r"day[ _-]*dien|cap[ _-]*nguon|cable|wir(?:e|ing)|circuit|tiep[ _-]*dia|"
                        r"conduit|hdpe|ong[ _-]*luon|e[ _-]*(?:wire|line)|^power$"),
    "pipe": re.compile(r"ppr|upvc|(?:^|\W|_)ong(?:$|\W|_)|nuoc|plumb|drain|pipe"),
}
LABEL_SEARCH = re.compile(
    r"bang (?:thong ke|ke|khoi luong)|danh muc|schedule|quantity|(?:^|\W)qty(?:$|\W)|"
    r"so luong|(?:^|\W)s\.?l\.?(?:$|\W)|legend|chu giai|ky hieu|copper pipe|"
    r"\bbom\b|\bpump\b|\bbon nuoc\b|\btank\b|tu dien|tu cap nguon|cn\s*0[35]|"
    r"hdpe|thoat nuoc ngung|led|camera|dieu hoa|capture|vrf|no\.$",
    re.I,
)


def frame_regions(stored):
    return [SheetRegion(**{field.name: UUID(row["id"]) if field.name == "id" else row[field.name]
                           for field in fields(SheetRegion)}) for row in stored]


def owner(index, point, label=False):
    candidates = index.tree.query(point, predicate="intersects")
    if len(candidates):
        sheet = index.ordered[min(candidates)]
        return sheet.label if label else sheet
    return "outside" if label else None


def point_xy(point):
    return [round(point.x, 4), round(point.y, 4)]


def layer_family(layer):
    return next((key for key, pattern in LAYER_FAMILIES.items() if pattern.search(folded(layer))), None)


def scope_rules(drawing):
    settings_by_block = {}
    for entry in drawing["block_rules"]:
        key = entry["name"].casefold()
        settings_by_block[key] = {**settings_by_block.get(key, {}), **entry["rule"]}
    return settings_by_block


def trace_switches(path, drawing, regions):
    records, kept = [], {}
    code = SheetTakeoff.is_repeat.__code__

    def profile(frame, event, result):
        if event != "return" or frame.f_code is not code:
            return
        values = frame.f_locals
        name, sheet = values["name"], values["sheet"]
        if name.upper() not in SWITCHES or sheet is None:
            return
        entity = frame.f_back.f_locals["entity"]
        current = {
            "sheet": sheet.label, "sheet_id": str(sheet.id), "caption": sheet.caption,
            "handle": entity.dxf.handle, "name": name, "layer": entity.dxf.layer,
            "result": "suppressed" if result else "kept", "insert_m": point_xy(values["point"]),
        }
        if key := values.get("key"):
            current["local_xy_m"] = [round(values["x"], 4), round(values["y"], 4)]
            if result:
                previous = kept[(key, values["ordinal"])]
                current.update(kept_sheet=previous["sheet"], kept_sheet_id=previous["sheet_id"],
                               kept_handle=previous["handle"],
                               local_distance_mm=round(1000 * math.hypot(values["x"]-values["px"], values["y"]-values["py"]), 3))
            else:
                kept[key, len(values["matches"]) - 1] = current
        records.append(current)

    original = sys.getprofile()
    try:
        sys.setprofile(profile)
        CadParserService().parse_dxf_file(path, confirmed_units=drawing["units_confirmed"],
                                         sheets=regions, block_rules=scope_rules(drawing))
    finally:
        sys.setprofile(original)
    return records


class Scan:
    def __init__(self, path: Path, drawing, name):
        self.doc = ezdxf.readfile(path)
        self.parser = CadParserService()
        self.scale = INSUNITS_TO_METERS[drawing["units_confirmed"]]
        self.flat = max(self.parser.curve_flattening_distance_m / self.scale, 1e-4)
        self.takeoff = SheetTakeoff(frame_regions(drawing["sheets"]), self.scale, settings.CAD_SHEET_DEDUP_TOLERANCE_M)
        self.fonts = self.parser._collect_style_fonts(self.doc)
        self.active, self.ignored = self.parser._collect_active_layers(self.doc, include_frozen=False)
        self.rules = scope_rules(drawing)
        self.name = name
        self.frame_handles = {handle for sheet in self.takeoff.sheets for handle in sheet.frame_handles}
        self.inserts = []
        self.labels = []
        self.tables = []
        self.route_info = {}
        self.route_parts = defaultdict(list)
        self.nested = []
        self._text_blocks = {}

    def allowed(self, layer):
        clean = sanitize_utf8_text(str(layer))
        return not is_ignored_layer_name(clean) and (self.active is None or layer in self.active or clean in self.active)

    def inspect(self):
        for layout in self.doc.layouts:
            for entity in layout:
                kind = entity.dxftype()
                if kind in TEXT_TYPES:
                    self.add_text(entity, Matrix44(), str(entity.dxf.handle), layout.name)
                elif kind in {"ACAD_TABLE", "TABLE"}:
                    self.native_table(entity, layout.name)
                elif kind == "INSERT":
                    if layout.name == "Model":
                        self.insert(entity)
                    if self.has_relevant_text(entity):
                        self.block_text(entity, Matrix44(), str(entity.dxf.handle), layout.name)
                elif layout.name == "Model" and kind in LINE_TYPES:
                    self.route(entity)
        return self

    def add_text(self, entity, matrix, handle, layout, inherited="0"):
        try:
            captions = list(text_labels(entity, matrix, self.fonts, inherited))
        except (ValueError, ArithmeticError, ezdxf.DXFError):
            return
        for label in captions:
            point = Point(*(coord * self.scale for coord in label.point))
            self.labels.append({"handle": handle, "kind": entity.dxftype(), "layout": layout, "layer": label.layer,
                                "sheet": owner(self.takeoff, point, True) if layout == "Model" else "paper space",
                                "text": label.text, "point": point_xy(point), "height_m": label.height*self.scale})

    def has_relevant_text(self, entity, ancestry=()):
        block = entity.block()
        if block is None or block.name in ancestry:
            return False
        if any(LABEL_SEARCH.search(folded(att.dxf.text)) for att in entity.attribs):
            return True
        if block.name not in self._text_blocks:
            direct = any(child.dxftype() in TEXT_TYPES and (
                child.dxf.layer == "TABLE_CONTENT" or LABEL_SEARCH.search(folded(child.text if child.dxftype() == "MTEXT" else child.dxf.text))
                or any(p.search(folded(child.text if child.dxftype() == "MTEXT" else child.dxf.text)) for p in SIZE_PATTERNS.values()))
                for child in block)
            self._text_blocks[block.name] = direct or any(
                self.has_relevant_text(child, (*ancestry, block.name)) for child in block if child.dxftype() == "INSERT")
        return self._text_blocks[block.name]

    def block_text(self, entity, parent, path, layout, ancestry=(), inherited="0"):
        block = entity.block()
        if block is None or block.name in ancestry:
            return
        for number, insert in enumerate(entity.multi_insert() if entity.mcount > 1 else (entity,), 1):
            transform = insert.matrix44() @ parent
            actual_path = path if number == 1 else f"{path}[{number}]"
            layer = insert.dxf.layer if insert.dxf.layer != "0" else inherited
            tags = {attribute.dxf.tag.casefold() for attribute in insert.attribs}
            for att in insert.attribs:
                self.add_text(att, parent, f"{actual_path}/{att.dxf.handle}", layout, layer)
            for child in block:
                target = f"{actual_path}/{child.dxf.handle}"
                if child.dxftype() == "ATTDEF" and (not child.is_const or child.dxf.tag.casefold() in tags):
                    continue
                if child.dxftype() in TEXT_TYPES:
                    self.add_text(child, transform, target, layout, layer)
                elif child.dxftype() == "INSERT":
                    self.block_text(child, transform, target, layout, (*ancestry, block.name), layer)

    def native_table(self, entity, layout):
        from ezdxf.entities.acad_table import read_acad_table_content
        point = entity.dxf.get("insert", (0, 0, 0))
        try:
            cells = read_acad_table_content(entity)
            issue = None
        except (ValueError, AttributeError, IndexError, TypeError, ezdxf.DXFError) as exc:
            cells, issue = [], type(exc).__name__
        self.tables.append({"handle": entity.dxf.handle, "layer": entity.dxf.layer, "layout": layout,
                            "sheet": owner(self.takeoff, Point(point[0]*self.scale, point[1]*self.scale), True),
                            "cells": cells, "issue": issue})

    def insert(self, entity):
        position = entity.ocs().to_wcs(entity.dxf.insert)
        point = Point(position.x*self.scale, position.y*self.scale)
        raw_name = str(entity.dxf.name)
        name = self.parser._resolve_block_name(entity)
        action = self.rules.get(name.casefold(), {}).get("action")
        sheet = owner(self.takeoff, point)
        excluded = "ignored rule" if action == "ignore" else (
            "excluded layer" if not self.allowed(entity.dxf.layer) and action != "map" else
            "title or legend" if is_title_insert(name) else
            "xref" if self.parser._is_xref_insert(self.doc, entity) else
            "outside or excluded sheet" if sheet is None or not sheet.included else "")
        self.inserts.append({"handle": entity.dxf.handle, "block": name, "authoring_block": raw_name, "type": "INSERT",
                             "layer": sanitize_utf8_text(entity.dxf.layer), "sheet": sheet.label if sheet else "outside",
                             "point": point_xy(point), "excluded_candidate": excluded})
        if self.name != "bn_dien" or (folded(raw_name) not in TRAYS and name.casefold() not in LUMINAIRES):
            return
        if folded(raw_name) not in TRAYS and (sheet is None or folded(sheet.floor_guess) != "ham"):
            return
        traversal_point = point
        if folded(raw_name) in TRAYS:
            extent = bbox.extents([entity], fast=True)
            if extent.has_data:
                traversal_point = Point((extent.extmin.x+extent.extmax.x)*self.scale/2,
                                        (extent.extmin.y+extent.extmax.y)*self.scale/2)
        frame = owner(self.takeoff, traversal_point)
        self.nested.append(self.nested_insert(entity, sheet, frame))

    def nested_insert(self, root, insertion_frame, frame):
        stats = Counter()
        levels = Counter()
        lengths = Counter()
        inside = Counter()
        runs = Counter()
        children = {}
        outline_samples = []

        def walk(entity, previous, ancestry):
            name = entity.dxf.name
            block = entity.block()
            if block is None or name in ancestry:
                return
            level = len(ancestry) + 1
            for insert in entity.multi_insert() if entity.mcount > 1 else (entity,):
                matrix = insert.matrix44() @ previous
                for child in block:
                    kind = child.dxftype()
                    stats[kind] += 1
                    levels[level] += 1
                    if kind == "INSERT":
                        key = (level, name, child.dxf.name)
                        entry = children.setdefault(key, {"level": level, "parent": name, "child": child.dxf.name,
                                                         "count": 0, "representative_handle": child.dxf.handle})
                        entry["count"] += 1
                        walk(child, matrix, (*ancestry, name))
                    elif kind in LINE_TYPES:
                        try:
                            placed = child.copy().transform(matrix)
                            route = self.parser._entity_to_linestring_m(placed, self.scale, self.flat)
                        except (ValueError, ArithmeticError, ezdxf.DXFError, NotImplementedError):
                            stats["unmeasurable_transform"] += 1
                            continue
                        if route is None or not route.length:
                            continue
                        lengths[kind] += route.length
                        clipped = route.intersection(self.takeoff.frames[self.takeoff.ordered.index(frame)]) if frame else None
                        if clipped is not None:
                            inside[kind] += clipped.length
                        if kind not in {"POLYLINE", "LWPOLYLINE"} or folded(root.dxf.name) not in TRAYS or not route.is_ring:
                            continue
                        rect = route.minimum_rotated_rectangle
                        if rect.geom_type != "Polygon" or abs(rect.length - route.length) > .001:
                            continue
                        versus = list(rect.exterior.coords)
                        width, length = sorted([math.dist(versus[0], versus[1]), math.dist(versus[1], versus[2])])
                        nominal = next((size for size in (50, 200, 250) if abs(width*1000-size) <= .5), None)
                        if nominal and length >= .5 and clipped is not None and abs(clipped.length-route.length) < 1e-5:
                            runs[nominal] += length
                            if len(outline_samples) < 12 and level == 1:
                                outline_samples.append({"child_handle": child.dxf.handle, "width_mm": nominal, "proxy_m": length})
                            if level == 1:
                                # Nested outlines are a separate candidate, never live BOQ metres.
                                token = f"{root.dxf.handle}/{child.dxf.handle}"
                                self.route_parts[frame.label].append((token, child.dxf.layer, "tray", clipped, "nested outline"))

        walk(root, Matrix44(), ())
        return {"root_handle": root.dxf.handle, "block": root.dxf.name, "layer": root.dxf.layer,
                "sheet": frame.label if frame else "outside",
                "sheet_id": str(frame.id) if frame else None,
                "insertion_sheet": insertion_frame.label if insertion_frame else "outside",
                "max_depth": max(levels, default=0), "entities": dict(stats), "entities_by_depth": dict(levels),
                "geometry_m": dict(lengths), "geometry_in_sheet_m": dict(inside),
                "child_blocks": list(children.values()), "tray_straight_proxy_m": dict(runs),
                "outline_samples": outline_samples}

    def route(self, entity):
        layer = sanitize_utf8_text(entity.dxf.layer)
        family = layer_family(layer)
        if family is None or entity.dxf.handle in self.frame_handles:
            return
        geometry = self.parser._entity_to_linestring_m(entity, self.scale, self.flat)
        if geometry is None or geometry.length <= 1e-6:
            return
        token = entity.dxf.handle
        active = self.allowed(entity.dxf.layer)
        info = {"handle": token, "layer": layer, "type": entity.dxftype(), "family": family, "m": geometry.length,
                "active": active, "sheets": {}, "eligible_sheets": {}}
        for ordinal in self.takeoff.tree.query(geometry, predicate="intersects"):
            part = geometry.intersection(self.takeoff.frames[ordinal])
            if part.length > 1e-6:
                sheet = self.takeoff.ordered[ordinal]
                info["sheets"][sheet.label] = part.length
        for sheet, part in self.takeoff.route_parts(geometry):
            if active and entity.dxftype() != "CIRCLE":
                info["eligible_sheets"][sheet.label] = part.length
                self.route_parts[sheet.label].append((token, layer, family, part, "top-level"))
        self.route_info[token] = info

    def proximity(self):
        radius = settings.CAD_MAX_TEXT_SEARCH_RADIUS_M
        trees = {sheet: STRtree([part[3] for part in parts]) for sheet, parts in self.route_parts.items()}
        matches = []
        for label in self.labels:
            value = label["text"]
            key = next((key for key in ("tray", "cable", "pipe") if SIZE_PATTERNS[key].search(folded(value))), None)
            if key is None or label["layout"] != "Model":
                continue
            region = next((s for s in self.takeoff.included if s.label == label["sheet"]), None)
            if region is None:
                continue
            point = Point(*label["point"])
            possible = []
            if tree := trees.get(region.label):
                for idx in tree.query(point, predicate="dwithin", distance=radius):
                    handle, layer, family, geometry, source = self.route_parts[region.label][idx]
                    if family == key or (key == "pipe" and family in {"copper", "condensate"}):
                        possible.append((geometry.distance(point), handle, layer, source))
            options = sorted(set(possible))
            match = options[0] if options else None
            matches.append({**label, "size_class": key, "matched_within_m": radius,
                            "candidate_count": len({value[1] for value in options}),
                            "nearest": dict(zip(("distance_m", "handle", "layer", "source"), match)) if match else None})
        return matches

    def copper_overlap(self, labels):
        result = {}
        for label in labels:
            active = [(handle, geom) for handle, layer, _, geom, _ in self.route_parts.get(label, [])
                      if folded(layer) == "1. ong dong"]
            if active:
                geoms = [geom for _, geom in active]
                gross = sum(g.length for g in geoms)
                unique = unary_union(geoms).length
                near = []
                shared = []
                index = STRtree(geoms)
                tolerance = DEFAULT_CAD_WARNING_CONFIG.duplicate_tolerance_m
                for left, geometry in enumerate(geoms):
                    for right in index.query(geometry, predicate="intersects"):
                        if right > left:
                            common = geometry.intersection(geoms[right]).length
                            if common > tolerance:
                                shared.append({"handles": [active[left][0], active[right][0]], "m": common})
                    for right in index.query(geometry, predicate="dwithin", distance=tolerance):
                        if right > left and geometry.hausdorff_distance(geoms[right]) <= tolerance:
                            near.append([active[left][0], active[right][0]])
                result[label] = {"count": len(active), "gross_m": gross, "unique_m": unique,
                                 "overlap_m": max(0, gross-unique), "near_coincident_handles": near,
                                 "duplicate_tolerance_m": tolerance,
                                 "shared_segment_examples": sorted(shared, key=lambda item: -item["m"])[:8],
                                 "longest_handles": [{"handle": handle, "m": geom.length}
                                                     for handle, geom in sorted(active, key=lambda part: -part[1].length)[:6]]}
        return result
