from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Sequence
from uuid import UUID

from app.db.models import BoqItem, Drawing, HistoricalQuote, HistoricalQuoteItem, Project, QuoteType
from app.services.units import is_compatible_cad_unit
from app.services.work_list import (
    build_release_comparison,
    group_rate_bases,
    matches_price_context,
    normalize,
    private_price_source,
    resolve_quantity,
    row_role,
    source_coordinate,
)


def match_key(description: str, unit: str, specification: str) -> tuple[str, str, str]:
    return normalize(description), normalize(unit), normalize(specification)


def confirmed_links(row: dict, by_id: dict[str, BoqItem]) -> list[BoqItem]:
    try:
        _, linked = resolve_quantity(row, by_id)
    except ValueError:
        return []
    return linked


def draft_kb_price(row: dict, candidates: Sequence[tuple[HistoricalQuoteItem, HistoricalQuote]]):
    # Only a single price pair is eligible. Different rates for the same description require review.
    matches = [(item, quote) for item, quote in candidates if matches_price_context(row, item)]
    pairs = {(item.material_unit_price, item.labor_unit_price) for item, _ in matches}
    if len(pairs) == 1:
        return max(matches, key=lambda match: (match[1].quote_date, str(match[0].id)))
    return None


def draft_rows(
    project: Project,
    cad_items: list[BoqItem],
    drawings: dict[UUID, Drawing],
    scope_sheets: list[str],
    kb_candidates: Sequence[tuple[HistoricalQuoteItem, HistoricalQuote]] = (),
) -> dict:
    source = list(project.work_list or [])
    selected = set(scope_sheets)
    sources_by_coordinate = {source_coordinate(row): row for row in source}
    cad_by_id = {str(item.id): item for item in cad_items}
    used = {
        item_id for row in source if row_role(row) == "BILLABLE"
        for item_id in (row.get("decision") or {}).get("cad_ids", [])
    }
    by_key: dict[tuple, list[BoqItem]] = {}
    for item in cad_items:
        if str(item.id) not in used:
            by_key.setdefault(match_key(item.description, item.unit, item.specification or ""), []).append(item)
    key_counts = Counter(
        match_key(row["description"], row["unit"], row["specification"])
        for row in source if row_role(row) == "BILLABLE"
    )
    kb_by_name: dict[str, list] = {}
    for item, quote in kb_candidates:
        kb_by_name.setdefault(normalize(item.item_name), []).append((item, quote))

    staged = []
    metadata = {}
    for row in source:
        proposed = dict(row)
        notes = []
        status = None
        parent_number = row.get("parent_row")
        parent = sources_by_coordinate.get(source_coordinate(row, parent_number)) if parent_number else None
        if (
            row_role(row) == "BILLABLE" and parent and row_role(parent) == "BILLABLE"
            and Decimal(parent.get("source_amount") or "0") > 0 and row.get("source_amount") is None
        ):
            proposed["role"] = "INCLUDED"
            notes.append(f"Tạm tính trong giá trọn bộ dòng {parent_number}; QS cần xác nhận.")
        if row_role(proposed) == "BILLABLE" and row["sheet"] in selected:
            key = match_key(row["description"], row["unit"], row["specification"])
            candidates = by_key.get(key, [])
            cad = candidates[0] if key_counts[key] == 1 and len(candidates) == 1 else None
            if row.get("decision") is None:
                if row.get("list_quantity") is not None:
                    proposed["decision"] = {
                        "quantity_source": "LIST", "cad_ids": [str(cad.id)] if cad else [], "note": "",
                    }
                    status = "LIST"
                elif cad:
                    proposed["decision"] = {"quantity_source": "CAD", "cad_ids": [str(cad.id)], "note": ""}
                    status = "CAD"
                elif candidates:
                    notes.append("Có nhiều ứng viên CAD hoặc nhiều công tác trùng tên; cần QS đối chiếu.")
            elif cad and row["decision"].get("quantity_source") in {"LIST", "ADJUSTED"} and not row["decision"].get("cad_ids"):
                proposed["decision"] = {**row["decision"], "cad_ids": [str(cad.id)]}
                notes.append("CAD đối chiếu tự động; giữ khối lượng QS đã chốt.")
            if project.quote_type == QuoteType.PRIVATE and private_price_source(proposed, confirmed_links(proposed, cad_by_id)) is None:
                match = draft_kb_price(row, kb_by_name.get(normalize(row["description"]), []))
                if match:
                    item, quote = match
                    proposed["prices"] = {
                        **row.get("prices", {}),
                        "PRIVATE": {"material_price": str(item.material_unit_price), "labor_price": str(item.labor_unit_price)},
                    }
                    proposed["price_reference_id"] = str(item.id)
                    notes.append(f"Giá KB đề xuất: {quote.project_name} ({quote.quote_date:%d/%m/%Y}).")
                    if (date.today() - quote.quote_date).days > 180:
                        notes.append("Giá tham khảo đã quá 180 ngày.")
        staged.append(proposed)
        metadata[row["id"]] = {"notes": notes, "quantity_suggestion": status, "source": row}

    suggest_accessories(staged, metadata, cad_by_id, selected)
    staged_by_id = {row["id"]: row for row in staged}
    result = build_release_comparison(project, cad_items, drawings, scope_sheets, work_rows=staged)
    comparison_by_id = {entry["id"]: entry for entry in result["rows"]}
    for entry in result["rows"]:
        if project.quote_type == QuoteType.STATE and entry["price_source"] == "CAD":
            linked = confirmed_links(staged_by_id[entry["id"]], cad_by_id)
            if not any(cad.material_cost_state or cad.labor_cost_state or cad.machine_cost_state for cad in linked):
                entry["price_source"] = None
    priced_ids = {
        entry["id"] for entry in result["rows"]
        if entry["in_scope"] and entry["effective_role"] == "BILLABLE"
        and entry["quoted_quantity"] is not None and not entry.get("error")
        and (entry["price_source"] or Decimal(entry["quoted_quantity"]) == 0)
    }
    sheet_totals = {
        sheet: {"sheet": sheet, "billable": 0, "priced": 0, "pending_quantity": 0, "pending_price": 0,
                "review": 0, "amount": None}
        for sheet in scope_sheets
    }
    reserved = set(used)
    for entry in result["rows"]:
        if not entry["in_scope"]:
            continue
        item = metadata[entry["id"]]
        original = item["source"]
        entry["draft_quantity_source"] = item["quantity_suggestion"] or entry["quantity_source"]
        notes = item["notes"]
        if entry["error"] and (original.get("decision") or entry["effective_role"] == "BILLABLE"):
            notes.append(entry["error"])
        entry["cad_links"] = []
        entry["cad_quantity"] = None
        entry["draft_amount"] = None
        entry["draft_status"] = "Ngoài phạm vi" if entry["effective_role"] == "EXCLUDED" else "Chỉ diễn giải"
        if entry["effective_role"] == "BILLABLE":
            totals = sheet_totals[entry["sheet"]]
            totals["billable"] += 1
            staged_row = staged_by_id[entry["id"]]
            linked = confirmed_links(staged_row, cad_by_id)
            entry["cad_links"] = [
                f"{drawings[cad.drawing_id].floor_name} · {cad.layer_name}" for cad in linked
                if cad.drawing_id in drawings
            ]
            reserved.update(str(cad.id) for cad in linked)
            if linked:
                entry["cad_quantity"] = format(sum((cad.total_qty for cad in linked), Decimal(0)), "f")
            if entry["quoted_quantity"] is None:
                totals["pending_quantity"] += 1
                entry["draft_status"] = "Chưa có khối lượng"
                prices = staged_row.get("prices", {}).get(project.quote_type.value, {})
                for field in ("material_price", "labor_price", "machine_price"):
                    value = prices.get(field)
                    if value is None and project.quote_type == QuoteType.PRIVATE:
                        value = staged_row.get("source_prices", {}).get(field)
                    entry[f"quoted_{field}"] = value
            elif entry["error"]:
                totals["review"] += 1
                entry["draft_status"] = "Cần kiểm tra"
            elif entry["id"] not in priced_ids:
                totals["pending_price"] += 1
                entry["draft_status"] = "Chưa có đơn giá"
                for price_key in ("quoted_material_price", "quoted_labor_price", "quoted_machine_price"):
                    entry[price_key] = None
            elif project.quote_type == QuoteType.PRIVATE and staged_row.get("group_rate") and not complete_group_base(
                staged_row, staged, comparison_by_id, priced_ids
            ):
                totals["pending_price"] += 1
                entry["draft_status"] = "Thiếu giá nhóm căn cứ"
                entry["quoted_material_price"] = None
                entry["quoted_labor_price"] = None
            elif entry["quoted_amount"] is not None:
                amount = Decimal(entry["quoted_amount"])
                entry["draft_amount"] = format(amount, "f")
                entry["draft_status"] = "Tạm tính" if item["quantity_suggestion"] or notes else "Đã chốt"
                totals["priced"] += 1
                totals["amount"] = (totals["amount"] or Decimal(0)) + amount
        entry["draft_note"] = " ".join(notes)
    amounts = [totals["amount"] for totals in sheet_totals.values() if totals["amount"] is not None]
    quote_total = sum(amounts, Decimal(0)) if amounts else None
    for totals in sheet_totals.values():
        totals["amount"] = format(totals["amount"], "f") if totals["amount"] is not None else None
    return {
        "rows": [entry for entry in result["rows"] if entry["in_scope"]],
        "sheets": list(sheet_totals.values()),
        "summary": {
            "amount": format(quote_total, "f") if quote_total is not None else None,
            **{key: sum(totals[key] for totals in sheet_totals.values())
               for key in ("billable", "priced", "pending_quantity", "pending_price", "review")},
        },
        "unmatched_cad": [
            {"description": cad.description, "layer": cad.layer_name, "block": cad.block_name,
             "floor": drawings[cad.drawing_id].floor_name, "unit": cad.unit, "quantity": str(cad.total_qty)}
            for cad in cad_items if str(cad.id) not in reserved and cad.drawing_id in drawings
        ],
    }


def complete_group_base(row: dict, staged: list[dict], entries: dict, priced_ids: set[str]) -> bool:
    eligible = {key for key, entry in entries.items()
                if entry["in_scope"] and entry["effective_role"] == "BILLABLE"}
    bases = group_rate_bases(row, staged, eligible)
    return bool(bases) and set(bases) <= priced_ids and Decimal(entries[row["id"]]["quoted_quantity"]) == 1


def suggest_accessories(staged: list[dict], metadata: dict, cad_by_id: dict, selected: set[str]) -> None:
    def quantity(row: dict) -> Decimal | None:
        try:
            result, _ = resolve_quantity(row, cad_by_id)
            return result
        except ValueError:
            return None

    for row in staged:
        if row["sheet"] not in selected or row_role(row) != "BILLABLE" or row.get("decision") is not None:
            continue
        name = normalize(row["description"])
        panel_clip = "tai kẹp" in name and "panel" in name
        electrical_box = name.startswith(("đế âm", "đế nổi"))
        if not (panel_clip or electrical_box) or not is_compatible_cad_unit("BLOCK", row["unit"]):
            continue
        parents = []
        competing_targets = 0
        for candidate in staged:
            if ((candidate.get("filename"), candidate["sheet"]) != (row.get("filename"), row["sheet"])
                    or row_role(candidate) != "BILLABLE" or not is_compatible_cad_unit("BLOCK", candidate["unit"])):
                continue
            candidate_name = normalize(candidate["description"])
            if (panel_clip and "tai kẹp" in candidate_name and "panel" in candidate_name
                    or electrical_box and candidate_name.startswith(("đế âm", "đế nổi"))):
                competing_targets += 1
            if panel_clip and candidate_name.startswith("đèn") and "panel" in candidate_name:
                parents.append(candidate)
            if electrical_box and candidate_name.startswith(("công tắc", "ổ cắm")):
                parents.append(candidate)
        if not parents or competing_targets != 1 or (panel_clip and len(parents) != 1):
            continue
        quantities = [quantity(parent) for parent in parents]
        if any(value is None for value in quantities):
            continue
        references = ", ".join(str(parent["row_number"]) for parent in parents)
        note = f"Ước tính 1 phụ kiện/thiết bị, theo dòng {references}; QS cần xác nhận."
        row["decision"] = {
            "quantity_source": "ADJUSTED", "cad_ids": [],
            "adjusted_quantity": str(sum(quantities, Decimal(0))), "note": note,
        }
        metadata[row["id"]]["quantity_suggestion"] = "RULE"
