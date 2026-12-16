from dataclasses import fields
from uuid import UUID

from sqlalchemy import or_, select

from app.db.models import BoqItem, MappingMemory, Sheet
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


def sheet_region(row):
    return SheetRegion(**{field.name: getattr(row, field.name) for field in fields(SheetRegion)})


def apply_sheet_breakdown(item: BoqItem, breakdown):
    item.sheet_breakdown = breakdown
    item.sheet_id = UUID(breakdown[0]["sheet_id"]) if len(breakdown) == 1 else None
