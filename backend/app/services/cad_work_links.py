"""Deterministic suggestions and explicit, quantity-conserving Work List links."""

from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
import json
import math
import re
import unicodedata
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.units import work_quantity_unit


_NUMBER = r"\d+(?:[.,]\d+)?"
_SIZE = re.compile(rf"(?<![a-z0-9])(?:(?:dn|d|ø|phi|w|h)\s*{_NUMBER}(?:\s*x\s*{_NUMBER})*|"
                   rf"{_NUMBER}(?:\s*x\s*{_NUMBER})+|{_NUMBER}\s*(?:mm2|mm|kw|hp|w|a|v|k))\b")
_WORD = re.compile(r"[a-z]+[a-z0-9]*|\d+(?:[.,]\d+)?")
_STOP = {"lap", "dat", "kem", "va", "cho", "cua", "theo", "loai", "bo", "cai", "m", "me", "mep", "model"}
_DISCIPLINES = {
    "electrical": {"dien", "electrical", "power", "lighting", "light", "socket", "switch", "wire", "cable", "den", "led", "cap"},
    "plumbing": {"nuoc", "plumbing", "sanitary", "lavabo", "wc", "drain", "ctn", "boncau"},
    "hvac": {"hvac", "dhkk", "vrv", "vrf", "cassette", "duct", "ahu", "fcu", "condensate", "gas"},
}
_SYSTEMS = {"lighting": "electrical", "power_socket": "electrical", "electrical_power": "electrical",
            "plumbing": "plumbing", "hvac": "hvac"}


def text_features(text):
    plain = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d").replace("×", "x").replace("⌀", "ø"))
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch)).replace("_", " ")
    sizes = set()
    for match in _SIZE.finditer(plain):
        sized = re.sub(r"\s+", "", match.group()).replace(",", ".")
        sizes.add(re.sub(r"^(?:dn|phi|ø)", "d", sized))
    words = {word.replace(",", ".") for word in _WORD.findall(_SIZE.sub(" ", plain)) if word not in _STOP}
    if {"dieu", "hoa"} <= words:
        words.add("hvac")
    if {"bon", "cau"} <= words:
        words.add("boncau")
    return words, sizes


def signature(text):
    terms, sizes = text_features(text)
    return " ".join(sorted(terms | sizes))


def family_signature(item):
    return f"{signature(item.layer_name)} | {signature(item.block_name or '')}"


def line_signature(row):
    return signature(f"{row['description']} {row.get('specification', '')}")


def discipline(system, words):
    category = _SYSTEMS.get(str(getattr(system, "value", system)).lower())
    return {category} if category else {name for name, terms in _DISCIPLINES.items() if terms & words}


def is_link_line(row):
    return row.get("role", "BILLABLE") == "BILLABLE" and not row.get("group_rate") and (
        (row.get("decision") or {}).get("quantity_source") != "EXCLUDED"
    )


def rank_suggestions(rows, items, memory, drawing_disciplines=None):
    """Score candidate pairs in both directions, retaining at most three on each side."""
    by_unit = defaultdict(list)
    for row in rows:
        if not is_link_line(row):
            continue
        terms, sizes = text_features(f"{row['description']} {row.get('specification', '')}")
        group_terms, _ = text_features(" ".join(group["title"] for group in row.get("group_path", [])))
        by_unit[work_quantity_unit(row["unit"])].append((row, terms, sizes, discipline(row.get("system"), terms | group_terms), line_signature(row)))
    by_line, by_family = defaultdict(list), defaultdict(list)
    line_order = {row["id"]: (row["sheet"], row["row_number"], row["description"], row["id"]) for row in rows}
    family_order = {str(item.id): (item.layer_name, item.block_name or "", item.description, str(item.id)) for item in items}

    def add_best(pairs, pair, target, order):
        pairs.append(pair)
        pairs.sort(key=lambda candidate: (-candidate["score"], order[candidate[target]]))
        del pairs[3:]

    for item in items:
        if not item.total_qty or item.total_qty < 0:
            continue
        unit = work_quantity_unit(item.unit)
        terms, sizes = text_features(" ".join((item.layer_name, item.block_name or "", item.description, item.specification or "")))
        systems = discipline(item.system_category, terms)
        if not systems and (tag := (drawing_disciplines or {}).get(item.drawing_id)) in _DISCIPLINES:
            systems = {tag}
        cad_sig = family_signature(item)
        for row, target, target_sizes, target_systems, line_sig in by_unit[unit]:
            if str(item.id) in row.get("rejected_cad_ids", []):
                continue
            shared = terms & target
            size_matches = sizes & target_sizes
            system_match = bool(systems & target_systems)
            learned = memory.get((cad_sig, line_sig, unit))
            if not (shared or size_matches or system_match or learned):
                continue
            score = 10
            reasons = [f"Đơn vị tương thích ({item.unit} / {row['unit']})"]
            if shared:
                score += 40 * 2 * len(shared) / (len(terms) + len(target))
                reasons.append("Từ trùng: " + ", ".join(sorted(shared)[:8]))
            if size_matches:
                score += 22 * len(size_matches) / min(len(sizes), len(target_sizes))
                reasons.append("Quy cách trùng: " + ", ".join(sorted(size_matches)))
            elif sizes and target_sizes:
                score -= 14
                reasons.append("Quy cách khác: " + ", ".join(sorted(sizes)[:5]) + " / " + ", ".join(sorted(target_sizes)[:5]))
            if system_match:
                score += 12
                reasons.append("Cùng bộ môn")
            elif systems and target_systems:
                score -= 12
                reasons.append("Khác bộ môn")
            if row.get("list_quantity") is not None and (target_qty := Decimal(row["list_quantity"])) > 0:
                ratio = abs(math.log10(float(item.total_qty / target_qty)))
                score += 10 * max(0, 1 - ratio)
                reasons.append("Khối lượng cùng bậc độ lớn" if ratio <= 1 else "Khối lượng chênh hơn 10 lần")
            if learned:
                confidence = min(0.95, 1 - 1 / (1 + learned["confirmations"]))
                learned = {**learned, "confidence": round(confidence, 2)}
                score += 20 * confidence
                reasons.append(f"Đã học từ dự án {learned['project']}")
            item_id = str(item.id)
            pair = {"line_id": row["id"], "cad_id": item_id, "score": round(min(100, max(0, score)), 1),
                    "reasons": reasons, "suggestion": True, "learned": learned}
            add_best(by_line[row["id"]], pair, "cad_id", family_order)
            add_best(by_family[item_id], pair, "line_id", line_order)
    return {"by_line": dict(by_line), "by_family": dict(by_family)}


class LinkPart(BaseModel):
    cad_id: UUID
    split_quantity: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)
    sheet_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=1000)


class LinkLine(BaseModel):
    line_id: UUID
    parts: list[LinkPart] = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=500)
    replace_manual: bool = False


class ConfirmLinks(BaseModel):
    confirmed_by: str = Field(min_length=1, max_length=128, pattern=r"\S")
    revision: str = Field(min_length=1, max_length=64)
    lines: list[LinkLine] = Field(min_length=1, max_length=100)
    threshold: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


def evidence(item):
    sheets = [{key: part[key] for key in ("sheet_id", "label", "count", "length_m", "project_suppressed_count") if key in part}
              for part in item.sheet_breakdown or [] if part.get("count", 0) or part.get("length_m", 0)]
    schedule = item.cad_schedule_reference or {}
    return {"drawing_id": str(item.drawing_id), "layer": item.layer_name, "block": item.block_name,
            "measured_quantity": str(item.total_qty), "unit": item.unit, "sheets": sheets,
            "schedule": {key: schedule.get(key) for key in ("table_id", "row_id", "column", "sheet", "value", "handle")}
            if schedule.get("use_schedule") and not schedule.get("stale") else None}


def link_revision(rows, items):
    snapshot = [rows, sorted((str(item.id), evidence(item), item.description, item.specification, bool(getattr(item, "work_link_review", False)))
                             for item in items)]
    return sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def allocatable_sheets(source):
    if source["schedule"]:
        return {}
    amounts = {part["sheet_id"]: Decimal(str(part.get("length_m", part.get("count", 0))))
               for part in source["sheets"] if part.get("sheet_id")}
    return amounts if sum(amounts.values()) == Decimal(source["measured_quantity"]) else {}


def allocation_groups(rows):
    used = defaultdict(list)
    for row in rows:
        decision = row.get("decision") or {}
        if row.get("role", "BILLABLE") != "BILLABLE" or decision.get("quantity_source") == "EXCLUDED":
            continue
        allocations = {part["cad_id"]: part for part in (decision.get("cad_link") or {}).get("parts", [])}
        for cad_id in decision.get("cad_ids", []):
            used[cad_id].append((row["id"], allocations.get(cad_id)))
    return used


def invalid_allocations(rows, items):
    invalid = set()
    for cad_id, allocations in allocation_groups(rows).items():
        if len(allocations) < 2:
            continue
        item = items.get(cad_id)
        sheet_sets = [part.get("sheet_ids") if part else None for _, part in allocations]
        sheet_ids = [sheet_id for sheet_set in sheet_sets if sheet_set for sheet_id in sheet_set]
        if (not item or not all(part and part["basis"] == "SPLIT" for _, part in allocations)
                or sum(Decimal(part["quantity"]) for _, part in allocations) > item.total_qty
                or sheet_ids and (not all(sheet_sets) or len(sheet_ids) != len(set(sheet_ids)))):
            invalid.update(row_id for row_id, _ in allocations)
    return invalid


def confirm_links(rows, items, request):
    """Build a complete new list before persisting any user-confirmed change."""
    by_id = {row["id"]: row for row in rows}
    updated = {}
    for change in request.lines:
        row_id = str(change.line_id)
        row = by_id.get(row_id)
        if row is None or not is_link_line(row) or row_id in updated:
            raise ValueError("Chọn mỗi dòng công việc tính tiền một lần.")
        previous = row.get("decision") or {}
        if previous.get("quantity_source") in {"ADJUSTED", "LIST"} and not change.replace_manual:
            raise ValueError("Cần xác nhận thay khối lượng thủ công hoặc khối lượng list đã chốt.")
        ids = [str(part.cad_id) for part in change.parts]
        if len(ids) != len(set(ids)):
            raise ValueError("Một dòng chỉ được chọn mỗi nguồn CAD một lần.")
        parts = []
        for part, cad_id in zip(change.parts, ids, strict=True):
            item = items.get(cad_id)
            if not item or item.total_qty <= 0 or work_quantity_unit(item.unit) != work_quantity_unit(row["unit"]):
                raise ValueError("Nguồn CAD không còn khối lượng hoặc đơn vị không tương thích.")
            source = evidence(item)
            split = part.split_quantity
            sheets = [str(sheet_id) for sheet_id in part.sheet_ids or []]
            if sheets:
                available = allocatable_sheets(source)
                if not set(sheets) <= available.keys() or len(sheets) != len(set(sheets)):
                    raise ValueError("Chọn mỗi tờ có đủ bằng chứng để phân bổ đúng một lần.")
                measured = sum(available[sheet_id] for sheet_id in sheets)
                if split is not None and split != measured:
                    raise ValueError("Khối lượng phân bổ phải bằng tổng các tờ đã chọn.")
                split = measured
            if split is not None and (not change.note.strip() or split > item.total_qty or
                                      (work_quantity_unit(item.unit) == "count" and split != split.to_integral_value())):
                raise ValueError("Phân bổ cần lý do và khối lượng hợp lệ trong phạm vi CAD.")
            contributing = ([entry for entry in source["sheets"] if entry["sheet_id"] in sheets] if sheets else
                            source["sheets"] if split is None else None)
            parts.append({**source, "cad_id": cad_id, "quantity": str(split if split is not None else item.total_qty),
                          "basis": "SPLIT" if split is not None else "SCHEDULE" if source["schedule"] else "CAD",
                          "sheet_ids": sheets or None, "contributing_sheets": contributing})
        quantity = sum(Decimal(part["quantity"]) for part in parts)
        updated[row_id] = {**row, "rejected_cad_ids": [cid for cid in row.get("rejected_cad_ids", []) if cid not in ids],
                           "decision": {"quantity_source": "CAD", "cad_ids": ids, "adjusted_quantity": None,
                           "confirmed_quantity": str(quantity), "note": change.note.strip(),
                           "cad_link": {"parts": parts, "confirmed_by": request.confirmed_by.strip()}}}
    result = [updated.get(row["id"], row) for row in rows]
    if invalid_allocations(result, items) & updated.keys():
        raise ValueError("Nguồn CAD dùng trên nhiều dòng cần phân bổ rõ ràng trong tổng khối lượng đã đo.")
    return result


def confirmed_link_quantity(decision, items):
    entries = decision["cad_link"]["parts"]
    if [part["cad_id"] for part in entries] != decision["cad_ids"]:
        raise ValueError("Liên kết CAD đã thay đổi. Hãy xác nhận lại.")
    for part, item in zip(entries, items, strict=True):
        if any(part[key] != value for key, value in evidence(item).items()):
            raise ValueError("Khối lượng hoặc nguồn CAD đã thay đổi. Hãy xác nhận lại.")
    return sum((Decimal(part["quantity"]) for part in entries), Decimal(0))
