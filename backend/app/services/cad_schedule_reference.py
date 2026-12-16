"""Validate engineer-selected CAD schedule references and preserve measured quantities."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from app.core.config import settings
from app.services.units import is_compatible_cad_unit, unit_parts


def schedules_by_sheet(tables):
    groups = defaultdict(list)
    for table in tables:
        groups[table["sheet_id"]].append(table)
    return groups


def schedule_reference(tables, table_id, row_id, column, item):
    table = next((entry for entry in tables if entry["id"] == table_id and entry["confidence"] == "high"), None)
    if table is None or column not in table["numeric_columns"]:
        return None
    row = next((entry for entry in table["rows"] if entry["id"] == row_id), None)
    cell = row["cells"][column] if row else None
    if not cell or "value" not in cell:
        return None
    outline = any(part.get("outline_widths") for part in item.sheet_breakdown or [])
    entity_kind = "BLOCK" if item.block_name and not outline else "POLYLINE"
    source_unit = cell.get("unit") or ""
    value = Decimal(cell["value"])
    compatible = is_compatible_cad_unit(entity_kind, source_unit) and is_compatible_cad_unit(entity_kind, item.unit)
    if compatible:
        value = value * unit_parts(source_unit)[0] / unit_parts(item.unit)[0]
        compatible = value < Decimal("999999999999") and (entity_kind != "BLOCK" or value == value.to_integral_value())
    if compatible:
        value = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return {"table_id": table_id, "row_id": row_id, "column": column, "sheet_id": table["sheet_id"],
            "sheet": table["sheet"], "title": table["title"], "handle": cell["handle"],
            "value": str(value), "source_value": cell["text"], "unit": source_unit,
            "compatible": compatible, "stale": False,
            "source_cells": [[entry["source_key"], entry["text"]] if entry is not None else None for entry in row["cells"]]}


def check_schedule_reference(item, tables):
    saved = item.cad_schedule_reference
    if not saved or saved.get("stale"):
        return False
    current = schedule_reference(tables, saved["table_id"], saved["row_id"], saved["column"], item)
    source = ("sheet_id", "source_cells", "unit", "value", "compatible")
    if current is not None and all(current[key] == saved[key] for key in source):
        if current["sheet"] != saved["sheet"] or current["title"] != saved["title"]:
            item.cad_schedule_reference = {**saved, "sheet": current["sheet"], "title": current["title"]}
        return False
    item.cad_schedule_reference = {**saved, "stale": True, "use_schedule": False}
    return True


def schedule_comparison(item, reference=None):
    source = item.cad_schedule_reference if reference is None else reference
    if source is None:
        return None
    measured = item.horizontal_qty + item.vertical_qty
    comparable = source["compatible"] and not source["stale"]
    difference = Decimal(source["value"]) - measured if comparable else None
    pct = abs(difference) * 100 / abs(measured) if difference is not None and measured else None
    exceeds = bool(difference) and (pct is None or pct > settings.CAD_SCHEDULE_DIFFERENCE_PCT)
    return {key: value for key, value in source.items() if key not in {"source_cells", "plan_formula"}} | {
        "plan_value": str(measured), "difference": str(difference) if difference is not None else None,
        "difference_pct": str(pct.quantize(Decimal("0.01"))) if pct is not None else None,
        "threshold_pct": str(settings.CAD_SCHEDULE_DIFFERENCE_PCT), "exceeds_threshold": exceeds,
        "applied": bool(source["use_schedule"] and comparable and not item.has_manual_quantity),
    }


def schedule_review_reason(comparison):
    if not comparison:
        return None
    if comparison["stale"]:
        return "Ô bảng thống kê đã thay đổi hoặc không còn đọc được. Hãy chọn lại ô tham chiếu."
    if not comparison["compatible"]:
        return "Chưa xác minh được đơn vị của ô bảng thống kê với dòng BOQ."
    if comparison["applied"]:
        return "Đang dùng khối lượng do kỹ sư chọn từ bảng thống kê. Rà soát với số đo mặt bằng."
    if comparison["exceeds_threshold"]:
        return f"Khối lượng bảng thống kê lệch quá {comparison['threshold_pct']}% so với mặt bằng."
    return None
