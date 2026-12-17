from dataclasses import fields
from uuid import UUID

from sqlalchemy import or_, select

from app.db.models import BoqItem, CadOutlineRule, MappingMemory, Sheet
from app.services.cad_sheets import SheetRegion


def sheet_query(drawing_id):
    return select(Sheet).where(Sheet.drawing_id == drawing_id).order_by(Sheet.label, Sheet.id)


def rule_query(project_id):
    return select(MappingMemory).where(
        MappingMemory.cad_block_rule.is_not(None),
        or_(MappingMemory.project_id == project_id, MappingMemory.project_id.is_(None)),
    ).order_by(MappingMemory.project_id.is_not(None), MappingMemory.block_name)


def effective_rules(rows):
    rules = {}
    for row in rows:
        previous = rules.get(row.block_name, {})
        rules[row.block_name] = {**previous, **row.cad_block_rule}
    return rules


def outline_rule_query(project_id):
    return select(CadOutlineRule).where(or_(CadOutlineRule.project_id == project_id, CadOutlineRule.project_id.is_(None))).order_by(
        CadOutlineRule.project_id.is_not(None), CadOutlineRule.target_kind, CadOutlineRule.name)


def effective_outline_rules(rows):
    return {(row.target_kind, row.name): row.enabled for row in rows}


def sheet_region(row):
    return SheetRegion(**{field.name: getattr(row, field.name) for field in fields(SheetRegion)})


def apply_sheet_breakdown(item: BoqItem, breakdown):
    choices = [entry["dedup_decisions"] for entry in breakdown if entry.get("dedup_decisions")]
    previous = [entry["dedup_decisions"] for entry in item.sheet_breakdown or [] if entry.get("dedup_decisions")]
    use_merged = any(entry.get("length_rule") == "merged" for entry in breakdown)
    used_merged = any(entry.get("length_rule") == "merged" for entry in item.sheet_breakdown or [])
    outline = [entry for entry in breakdown if entry.get("outline_widths")]
    prior_outline = [entry for entry in item.sheet_breakdown or [] if entry.get("outline_widths")]
    fallback = {entry["sheet_id"]: entry["unclassified_plan_count"] for entry in breakdown if "unclassified_plan_count" in entry}
    prior_fallback = {entry["sheet_id"]: entry["unclassified_plan_count"] for entry in item.sheet_breakdown or []
                      if "unclassified_plan_count" in entry}
    changed = choices != previous or use_merged != used_merged or outline != prior_outline or fallback != prior_fallback
    if item.is_approved and changed and not item.has_manual_quantity:
        item.is_approved = False
        item.approved_by = None
        item.approved_at = None
    item.sheet_breakdown = breakdown
    item.sheet_id = UUID(breakdown[0]["sheet_id"]) if len(breakdown) == 1 and breakdown[0]["sheet_id"] else None


def refresh_stored_sheet_metadata(stored_sheets, parsed_sheets):
    by_id = {sheet.id: sheet for sheet in parsed_sheets}
    for sheet in stored_sheets:
        parsed = by_id[sheet.id]
        sheet.floor_inferred = parsed.floor_inferred
        sheet.scale_denominator = parsed.scale_denominator
        sheet.scale_text = parsed.scale_text


def unconfirmed_repeat_labels(item, drawing, sheets):
    if not item.block_name or not item.sheet_breakdown:
        return []
    contributing = {entry["sheet_id"] for entry in item.sheet_breakdown}
    pending = set()
    for warning in drawing.warnings or []:
        if warning["code"] != "REPEATED_ACROSS_SHEETS" or warning.get("block", "").casefold() != item.block_name.casefold():
            continue
        value = warning.get("value", {})
        related = [sheet for sheet in sheets if sheet.included and (
            str(sheet.id) in value["sheet_ids"] if value.get("sheet_ids") else sheet.label in value.get("sheets", [])
        )]
        if any(str(sheet.id) in contributing for sheet in related):
            pending.update(sheet.label for sheet in related if not sheet.confirmed)
    return sorted(pending)
