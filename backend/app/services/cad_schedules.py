"""Read framed drawing schedules with explicit text-cell provenance."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from uuid import uuid5

from ezdxf.math import Matrix44
from shapely.geometry import Point

from app.services.cad_sheets import fold, text_labels


TITLE = re.compile(r"\b(?:BANG (?:THONG KE|KE|TONG HOP|KHOI LUONG|PHU TAI)|DANH MUC THIET BI|SCHEDULE|BILL OF MATERIALS)\b")
HEADINGS = {
    "number": r"NO\.?|ITEM NO\.?|STT|TT|SO TT",
    "name": r"NAME|ITEM|THIET BI|TEN(?: THIET BI| VAT TU)?|NOI DUNG|EQUIPMENT|COMPONENT",
    "model": r"MODEL(?:/TYPE)?|TYPE|QUY CACH|KICH THUOC|MA HIEU|SPECIFICATION|KY HIEU",
    "diameter": r"DUONG KINH|DIAMETER|DN|[ØΦ]",
    "quantity": r"QUANTITY|QTY\.?|Q['’]?TY|SO LUONG|S\.?L\.?|KHOI LUONG|K\.?L\.?",
    "length": r"LENGTH|CHIEU DAI|DO DAI|DAI",
    "unit": r"UNIT|DVT|DON VI",
    "description": r"DESCRIPTION|MO TA|DIEN GIAI|GHI CHU|NOTES|REMARKS",
}
NUMERIC = {"quantity", "length"}
DESCRIPTIVE = {"name", "model", "diameter", "description"}
HEADER_UNIT = re.compile(r"\s*\(([^()]+)\)\s*$")
ALIGNMENT = 0.55  # Allow drafting jitter within a fraction of the text height.
HEADER_SPAN = 160  # Text heights, independent of the CAD unit and printed scale.
ROW_GAP = 12  # Text heights. A larger void ends the current body.
RAW_RADIUS = 45  # Text heights around an unresolved standalone title.


@dataclass(frozen=True, slots=True)
class Cell:
    text: str
    handle: str | None
    key: str
    layer: str
    x: float
    y: float
    height: float

    def source(self):
        return {"text": self.text, "handle": self.handle, "source_key": self.key, "layer": self.layer,
                "position_m": [round(self.x, 6), round(self.y, 6)]}


def heading(cell):
    text = HEADER_UNIT.sub("", cell.text).strip()
    normalized = fold(text)
    return next((name for name, pattern in HEADINGS.items() if re.fullmatch(pattern, normalized)), None)


def number(text):
    cleaned = text.strip().replace(",", ".")
    if not re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return None
    try:
        return str(Decimal(cleaned))
    except InvalidOperation:
        return None


def nearby_title(titles, columns):
    left, right = columns[0].x, columns[-1].x
    header = columns[0]
    candidates = [title for title in titles if left - header.height * ROW_GAP <= title.x <= right + header.height * ROW_GAP
                  and 0 < title.y - header.y <= ROW_GAP * max(header.height, title.height)]
    return min(candidates, key=lambda title: (title.y - header.y, abs(title.x - left), title.key), default=None)


def aligned_columns(anchor, headings):
    aligned = [(role, cell) for role, cell in headings
               if abs(cell.y - anchor.y) <= ALIGNMENT * max(cell.height, anchor.height)
               and abs(cell.x - anchor.x) <= HEADER_SPAN * anchor.height]
    left = max((cell.x for role, cell in aligned if role == "number" and cell.x < anchor.x), default=float("-inf"))
    right = min((cell.x for role, cell in aligned if role == "number" and cell.x > anchor.x), default=float("inf"))
    return [cell for _, cell in sorted(aligned, key=lambda item: (item[1].x, item[1].key)) if left <= cell.x < right]


def read_rows(cells, columns, roles):
    vertical = []
    h = max(col.height for col in columns)
    base_y = min(col.y for col in columns)
    numeric = [index for index, role in enumerate(roles) if role in NUMERIC]
    for cell in cells:
        if cell.y >= base_y - ALIGNMENT * h:
            continue
        col = min(range(len(columns)), key=lambda index: abs(columns[index].x - cell.x))
        if abs(columns[col].x - cell.x) <= ALIGNMENT * max(cell.height, columns[col].height):
            vertical.append((cell, col))
    bands = []
    for cell, col in sorted(vertical, key=lambda item: (-item[0].y, item[0].x, item[0].key)):
        if not bands or bands[-1][0].y - cell.y > ALIGNMENT * max(cell.height, bands[-1][0].height):
            bands.append((cell, defaultdict(list)))
        bands[-1][1][col].append(cell)

    rows, previous_y = [], base_y
    for first, candidates in bands:
        if previous_y - first.y > ROW_GAP * h:
            break
        populated = [candidates[index] for index in range(len(columns))]
        repeated_header = any(heading(cell) == roles[index] for index in numeric for cell in populated[index])
        valid = [index for index in numeric if len(populated[index]) == 1 and number(populated[index][0].text) is not None]
        if repeated_header or any(len(column) > 1 for column in populated):
            break
        if not valid:
            continue
        if not any(populated[index] for index, role in enumerate(roles) if role in DESCRIPTIVE):
            break
        units = populated[roles.index("unit")] if "unit" in roles else []
        content = [options[0].source() if options else None for options in populated]
        for index in valid:
            annotation = HEADER_UNIT.search(columns[index].text)
            unit = units[0].text.strip() if units else (annotation[1].strip() if annotation else None)
            content[index].update(value=number(content[index]["text"]), unit=unit)
        row_id = content[valid[0]]["source_key"]
        rows.append({"id": row_id, "cells": content})
        previous_y = first.y
    return rows, numeric


def schedule_tables(cells, sheet):
    output, used, linked_titles = [], set(), set()
    titles = [cell for cell in cells if TITLE.search(fold(cell.text))]
    headers = [(kind, cell) for cell in cells if (kind := heading(cell))]
    for role, anchor in sorted(headers, key=lambda item: (-item[1].y, item[1].x, item[1].key)):
        if role not in NUMERIC or anchor.key in used:
            continue
        columns = aligned_columns(anchor, headers)
        roles = [heading(cell) for cell in columns]
        title = nearby_title(titles, columns)
        valid_roles = len(set(roles)) >= 3 and len(set(roles)) == len(roles) and bool(set(roles) & DESCRIPTIVE)
        if not valid_roles and title is None:
            continue
        rows, numeric = read_rows(cells, columns, roles) if valid_roles else ([], [])
        # A single uncaptioned numeric line is insufficient evidence of a table.
        confident = len(rows) >= 2 or (len(rows) == 1 and title is not None)
        used.update(col.key for col in columns)
        if title:
            linked_titles.add(title.key)
        output.append(build_table(sheet, anchor, title, columns, numeric, rows if confident else [], cells))
    for title in titles:
        if title.key not in linked_titles:
            output.append(build_table(sheet, title, title, [], [], [], cells))
    return output


def build_table(sheet, anchor, title, columns, numeric, rows, cells):
    raw = []
    if not rows:
        pad = ROW_GAP * anchor.height
        left = columns[0].x - pad if columns else anchor.x - RAW_RADIUS * anchor.height
        right = columns[-1].x + pad if columns else anchor.x + RAW_RADIUS * anchor.height
        top = max(anchor.y, title.y if title else anchor.y) + pad
        bottom = anchor.y - RAW_RADIUS * anchor.height
        raw = [cell.source() for cell in sorted(cells, key=lambda c: (-c.y, c.x, c.key))
               if left <= cell.x <= right and bottom <= cell.y <= top]
    return {"id": str(uuid5(sheet.id, f"schedule:{anchor.key}")), "sheet_id": str(sheet.id), "sheet": sheet.label,
            "title": title.text if title else None, "title_handle": title.handle if title else None,
            "header": [cell.source() for cell in columns], "numeric_columns": numeric,
            "rows": rows, "raw_cells": raw, "confidence": "high" if rows else "low"}


def read_schedules(model, takeoff, fonts):
    if not takeoff.sheets:
        return []
    frames = defaultdict(list)
    matrix = Matrix44()
    for entity in model:
        for text in text_labels(entity, matrix, fonts):
            point = Point(text.point[0] * takeoff.scale, text.point[1] * takeoff.scale)
            sheet = takeoff.sheet_at(point, included_only=False)
            if sheet is not None and text.height > 0:
                x, y = takeoff.relative(sheet, point)
                frames[sheet.id].append(Cell(text.text, text.handle, text.source_key, text.layer, x, y, text.height * takeoff.scale))
    return [table for sheet in takeoff.sheets for table in schedule_tables(frames[sheet.id], sheet)]
