"""Apply project fixture decisions to read/export quantities without rewriting the CAD takeoff."""

from collections import defaultdict, deque
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from math import dist
from uuid import UUID

from rtree import index
from sqlalchemy import select

from app.core.config import settings
from app.db.models import BoqItem, Drawing
from app.services.cad_sheet_store import effective_rules, rule_query
from app.services.cad_sheets import floor_key, fold
from app.services.calculator import BoqCalculatorService
from app.services.units import is_compatible_cad_unit


def matching_positions(left, right):
    """Require a one-to-one match with the same metre tolerance as sheet deduplication."""
    if len(left) != len(right) or not left:
        return False
    tolerance = settings.CAD_SHEET_DEDUP_TOLERANCE_M
    tree = index.Index((i, (*point, *point), None) for i, point in enumerate(right))
    links = [sorted(j for j in tree.intersection((x-tolerance, y-tolerance, x+tolerance, y+tolerance))
                    if dist((x, y), right[j]) <= tolerance) for x, y in left]
    paired = {}
    for start in range(len(left)):
        queue = deque([start])
        incoming = {start: None}
        previous = {}
        while queue:
            current = queue.popleft()
            for target in links[current]:
                if target in previous:
                    continue
                previous[target] = current
                if target not in paired:
                    queue.clear()
                    break
                incoming[paired[target]] = target
                queue.append(paired[target])
            else:
                continue
            break
        else:
            return False
        while True:
            source = previous[target]
            paired[target] = source
            if source == start:
                break
            target = incoming[source]
    return True


def allowed_disciplines(rule):
    if "allowed_disciplines" in rule:
        return rule["allowed_disciplines"]
    device_class = rule.get("device_class")
    if device_class in {"switch", "socket", "tray", "lighting"}:
        return ["electrical"]
    return [device_class] if device_class else None


def project_fixture_accounting(drawings, items, rules, decisions):
    reductions = defaultdict(list)
    occurrences = defaultdict(lambda: defaultdict(list))
    eligible = defaultdict(list)
    legacy = set()
    for item in items:
        if not item.block_name or not is_compatible_cad_unit("BLOCK", item.unit):
            continue
        drawing = drawings[item.drawing_id]
        family = item.block_name.casefold()
        allowed = allowed_disciplines(rules.get(family, {}))
        measured = item.horizontal_qty if item.horizontal_qty is not None else item.total_qty
        parts = [part for part in item.sheet_breakdown or [] if part.get("count")]
        fallback = {"count": int(measured), "sheet_id": None, "label": drawing.floor_name}
        if allowed is not None and drawing.discipline not in allowed:
            for part in parts or [fallback]:
                reductions[item.id].append({"sheet_id": part["sheet_id"], "label": part["label"],
                                            "count": part["count"], "reason": "discipline",
                                            "allowed_disciplines": allowed, "discipline": drawing.discipline})
            continue
        if not measured:
            continue
        eligible[family].append((item, parts or [fallback]))
        if not parts or any("count_positions_m" not in part for part in parts):
            legacy.add(family)
        for part in parts:
            floor = floor_key(part.get("floor") or drawing.floor_name)
            workshop = fold(part.get("workshop") or "")
            if "count_positions_m" in part:
                occurrences[family, floor, workshop, part["sheet_id"] is not None][item.drawing_id].append((item, part))

    reviews = []
    legacy_conflicts = set()
    for family in sorted(legacy):
        members = defaultdict(list)
        for item, _ in eligible[family]:
            members[item.drawing_id].append(str(item.id))
        if len(members) < 2:
            continue
        legacy_conflicts.add(family)
        reviews.append({"code": "CAD_RECOUNT_REQUIRED", "block": family,
                        "members": [{"drawing_id": str(key), "filename": drawings[key].filename, "row_ids": sorted(ids)}
                                    for key, ids in sorted(members.items())]})
        for item, parts in eligible[family]:
            reductions[item.id].extend({"sheet_id": part["sheet_id"], "label": part["label"], "count": part["count"],
                                        "reason": "recount_required"} for part in parts)
    for (family, floor, workshop, _), sources in sorted(occurrences.items()):
        if family in legacy_conflicts or len(sources) < 2:
            continue
        positions = {key: sorted(point for _, part in parts for point in part["count_positions_m"])
                     for key, parts in sources.items()}
        groups = []
        for key in sorted(sources, key=lambda key: (drawings[key].units_confirmed is None, drawings[key].filename.casefold(), str(key))):
            for group in groups:
                if all(matching_positions(positions[key], positions[peer]) for peer in group):
                    group.append(key)
                    break
            else:
                groups.append([key])
        for group in groups:
            if len(group) < 2:
                continue
            evidence = sorted((str(key), positions[key], sorted(str(item.id) for item, _ in sources[key])) for key in group)
            review_id = sha256(json.dumps([family, floor, workshop, evidence], separators=(",", ":")).encode()).hexdigest()
            preferred = decisions.get(review_id)
            if preferred == "keep_both":
                continue
            owner = UUID(preferred) if preferred else group[0]
            if preferred is None:
                reviews.append({"id": review_id, "code": "REPEATED_ACROSS_DRAWINGS", "block": family,
                                "floor": floor, "workshop": workshop, "suggested_drawing_id": str(owner),
                                "members": [{"drawing_id": str(key), "filename": drawings[key].filename,
                                             "count": len(positions[key]),
                                             "row_ids": sorted({str(item.id) for item, _ in sources[key]})} for key in group]})
            for key in group:
                if key != owner:
                    for item, part in sources[key]:
                        reductions[item.id].append({"sheet_id": part["sheet_id"], "label": part["label"],
                                                    "count": part["count"], "reason": "repeat",
                                                    "review_id": review_id, "retained_drawing_id": str(owner)})
    return reductions, reviews


def projected_quantity(item, parts, project):
    if not parts:
        return item
    projected = BoqItem(**{field.key: getattr(item, field.key) for field in BoqItem.__mapper__.column_attrs})
    saved = sum(part["count"] for part in parts)
    by_sheet = {part["sheet_id"]: part["count"] for part in parts}
    projected.sheet_breakdown = [
        {**part, "count": part["count"] - by_sheet[part["sheet_id"]],
         "project_suppressed_count": by_sheet[part["sheet_id"]]}
        if part["sheet_id"] in by_sheet else part for part in item.sheet_breakdown or []
    ]
    remaining = max(Decimal(0), item.horizontal_qty - saved)
    projected.horizontal_qty = remaining
    projected.total_qty = remaining
    projected.calculation_formula = f"Đếm block theo dự án = {item.horizontal_qty} − {saved} = {remaining}"
    ratio = remaining / item.total_qty if item.total_qty else Decimal(0)
    cents = Decimal("0.01")
    for name in ("material_cost_state", "labor_cost_state", "machine_cost_state"):
        setattr(projected, name, (getattr(item, name) * ratio).quantize(cents, rounding=ROUND_HALF_UP))
    projected.resource_breakdown = dict(item.resource_breakdown or {})
    for group in ("materials", "labor", "machines"):
        if group in projected.resource_breakdown:
            projected.resource_breakdown[group] = [
                {**resource, "consumed_qty": str(Decimal(str(resource["consumed_qty"])) * ratio),
                 "amount": str((Decimal(str(resource["amount"])) * ratio).quantize(cents, rounding=ROUND_HALF_UP))}
                for resource in projected.resource_breakdown[group]
            ]
    BoqCalculatorService.apply_quote_mode(projected, project.quote_type)
    return projected


async def load_project_cad(db, project):
    drawings = {drawing.id: drawing for drawing in await db.scalars(select(Drawing).where(Drawing.project_id == project.id))}
    if not drawings:
        return drawings, [], {}, []
    items = list(await db.scalars(select(BoqItem).where(BoqItem.drawing_id.in_(drawings), BoqItem.sheet_excluded.is_(False))
                                 .order_by(BoqItem.system_category, BoqItem.layer_name, BoqItem.id)))
    rules = effective_rules(await db.scalars(rule_query(project.id)))
    reductions, reviews = project_fixture_accounting(drawings, items, rules, project.cad_repeat_decisions or {})
    return drawings, [projected_quantity(item, reductions.get(item.id), project) for item in items], reductions, reviews
