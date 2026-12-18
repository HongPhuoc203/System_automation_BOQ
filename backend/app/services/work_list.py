import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from app.db.models import BoqItem, Drawing, HistoricalQuoteItem, Project, QuoteType, SystemCategory
from app.services.cad_work_links import confirmed_link_quantity, invalid_allocations
from app.services.calculator import BoqCalculatorService
from app.services.quote_kb_service import QuoteKbService
from app.services.units import work_quantity_unit


class WorkListColumns(BaseModel):
    sheet: str
    first_row: int = Field(ge=1)
    last_row: int | None = Field(default=None, ge=1)
    description: int = Field(ge=1, le=30)
    unit: int = Field(ge=1, le=30)
    quantity: int | None = Field(default=None, ge=1, le=30)
    original_quantity: int | None = Field(default=None, ge=1, le=30)
    specification: int | None = Field(default=None, ge=1, le=30)
    line_code: int | None = Field(default=None, ge=1, le=30)
    amount: int | None = Field(default=None, ge=1, le=30)
    material_price: int | None = Field(default=None, ge=1, le=30)
    labor_price: int | None = Field(default=None, ge=1, le=30)
    brand: int | None = Field(default=None, ge=1, le=30)
    note: int | None = Field(default=None, ge=1, le=30)
    system: SystemCategory | None = None


class GroupPriceRule(BaseModel):
    group_row: int = Field(ge=1)
    percent: Decimal = Field(ge=0, le=100, max_digits=7, decimal_places=4)
    base: Literal["DIRECT", "MATERIAL"] = "DIRECT"


class WorkListDecision(BaseModel):
    cad_ids: list[UUID] = Field(default_factory=list)
    quantity_source: Literal["LIST", "CAD", "ADJUSTED", "EXCLUDED"]
    adjusted_quantity: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)
    note: str = Field(default="", max_length=500)
    material_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    labor_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    machine_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    price_mode: QuoteType | None = None
    price_reference_id: UUID | None = None
    group_rate: GroupPriceRule | None = None
    role: Literal["BILLABLE", "INCLUDED"] | None = None
    confirmed_by: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"\S")


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def read_workbook(path: Path):
    return QuoteKbService._load_workbook_sheets(path)


HIERARCHY_FIELDS = (
    "group_path", "parent_row", "line_code", "source_amount", "system",
    "source_prices", "brand", "source_note", "original_quantity",
)


def row_role(row: dict) -> str:
    if (row["decision"] or {}).get("quantity_source") == "EXCLUDED":
        return "EXCLUDED"
    return row.get("role", "BILLABLE")


def source_coordinate(row: dict, number: int | None = None) -> tuple:
    return row.get("filename"), row["sheet"], row["row_number"] if number is None else number


def package_children(parent: dict, rows: list[dict]) -> list[dict]:
    return [row for row in rows if row.get("parent_row") is not None
            and source_coordinate(row, row["parent_row"]) == source_coordinate(parent)]


def private_price_source(row: dict, linked: list[BoqItem]) -> str | None:
    fields = ("material_price", "labor_price")
    if row.get("group_rate"):
        return "GROUP_RATE"
    if any(row.get("prices", {}).get("PRIVATE", {}).get(field) is not None for field in fields):
        return "KB" if row.get("price_reference_id") else "MANUAL"
    if any(row.get("source_prices", {}).get(field) is not None for field in fields):
        return "EXCEL"
    if any(item.total_qty and (item.market_material_price or item.market_labor_price) for item in linked):
        return "CAD"
    return None


def matches_price_context(row: dict, item: HistoricalQuoteItem) -> bool:
    groups = row.get("group_path", [])
    if not groups or not item.system_type or not item.unit or row.get("group_rate"):
        return False
    return (
        normalize(row["description"]) == normalize(item.item_name)
        and normalize(row["unit"]) == normalize(item.unit)
        and normalize(groups[-1]["title"]) == normalize(item.system_type)
        and ("%" not in row.get("source_note", ""))
        and (not row["specification"] or normalize(row["specification"]) == normalize(item.specification or ""))
        and (not row.get("brand") or normalize(row["brand"]) == normalize(item.brand_origin or ""))
    )


def excel_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def excel_decimal(value, row_number: int, label: str, places: str | None = None) -> str | None:
    if not excel_text(value):
        return None
    try:
        num = Decimal(excel_text(value))
        if not num.is_finite() or num < 0 or num >= 10**16:
            raise InvalidOperation
        if places:
            num = num.quantize(Decimal(places), rounding=ROUND_HALF_UP)
            if num >= 10**10:
                raise InvalidOperation
        return format(num, "f")
    except InvalidOperation as exc:
        raise ValueError(f"Dòng {row_number}: {label} phải là số không âm hợp lệ.") from exc


def heading_level(code: str) -> int:
    if re.fullmatch(r"[IVXLCDM]+", code) and (len(code) > 1 or code in {"I", "V", "X"}):
        return 1
    if re.fullmatch(r"[A-Z]", code):
        return 0
    if re.fullmatch(r"[IVXLCDM]+\.\d+(?:\.\d+)*", code):
        return 1 + code.count(".")
    return 3 if re.fullmatch(r"\d+(?:\.\d+)*", code) else 4


def read_work_rows(sheets, columns: WorkListColumns) -> list[dict]:
    selected = next((rows for title, rows, _ in sheets if title == columns.sheet), None)
    indexes = [
        columns.description, columns.unit, columns.quantity, columns.specification, columns.line_code,
        columns.amount, columns.material_price, columns.labor_price, columns.brand, columns.note, columns.original_quantity,
    ]
    assigned = [index for index in indexes if index is not None]
    if len(set(assigned)) != len(assigned):
        raise ValueError("Mỗi thông tin cần một cột Excel riêng.")
    if selected is None or columns.last_row is not None and columns.last_row < columns.first_row:
        raise ValueError("Kiểm tra sheet và phạm vi dòng.")

    result = []
    groups: list[tuple[int, dict]] = []
    package_parent = None
    for row_number, row in enumerate(selected[:columns.last_row], 1):
        description, unit, quantity, specification, code, amount, material, labor, brand, note, original_qty = (
            row[index - 1] if index and index <= len(row) else None for index in indexes
        )
        name = excel_text(description)
        code = excel_text(code)
        if not isinstance(description, str) or not name:
            continue
        if not isinstance(unit, str) or not unit.strip():
            if columns.line_code and code and not excel_text(quantity) and excel_text(amount) in {"", "0"}:
                level = heading_level(code)
                groups = [(rank, group) for rank, group in groups if rank < level]
                groups.append((level, {"code": code, "title": name, "row_number": row_number, "brand": excel_text(brand)}))
                package_parent = None
            continue
        if row_number < columns.first_row or normalize(unit) in {"đ", "đồng", "vnđ", "vnd"}:
            continue
        if code and columns.line_code:
            groups = [(rank, group) for rank, group in groups if rank < 3]
        qty = excel_decimal(quantity, row_number, "khối lượng", "0.0001")
        main_amount = excel_decimal(amount, row_number, "thành tiền")
        is_child = package_parent is not None and not code and main_amount is None
        if not is_child:
            is_panel = code and main_amount is not None and Decimal(main_amount) > 0 and normalize(unit) == "tủ"
            package_parent = row_number if is_panel else None
        result.append({
            "id": str(uuid4()),
            "description": name,
            "unit": unit.strip(),
            "specification": excel_text(specification),
            "list_quantity": qty,
            "original_quantity": excel_decimal(original_qty, row_number, "khối lượng gốc", "0.0001"),
            "sheet": columns.sheet,
            "row_number": row_number,
            "decision": None,
            "group_path": [group for _, group in groups],
            "parent_row": package_parent if is_child else None,
            "line_code": code,
            "source_amount": main_amount,
            "system": columns.system.value if columns.system else None,
            "source_prices": {
                "material_price": excel_decimal(material, row_number, "đơn giá vật tư"),
                "labor_price": excel_decimal(labor, row_number, "đơn giá nhân công"),
            },
            "brand": excel_text(brand) or next((group["brand"] for _, group in reversed(groups) if group["brand"]), ""),
            "source_note": excel_text(note),
        })
    if not result:
        raise ValueError("Không tìm thấy dòng có tên công việc và đơn vị.")
    return result


def exact_matches(row: dict, items: list[BoqItem]) -> list[str]:
    return [
        str(item.id) for item in items
        if normalize(item.description) == normalize(row["description"])
        and normalize(item.unit) == normalize(row["unit"])
        and normalize(item.specification or "") == normalize(row["specification"])
    ]


def resolve_quantity(row: dict, items: dict[str, BoqItem]) -> tuple[Decimal, list[BoqItem]]:
    data = row["decision"]
    if data is None:
        raise ValueError("Chưa chốt nguồn khối lượng.")
    if data["quantity_source"] == "EXCLUDED":
        return Decimal(0), []
    cad_ids = data["cad_ids"]
    if len(cad_ids) != len(set(cad_ids)):
        raise ValueError("Dòng CAD đã được chọn nhiều lần.")
    candidates = []
    for item_id in cad_ids:
        item = items.get(item_id)
        if item is None:
            raise ValueError("Kết quả CAD đã thay đổi. Hãy ghép lại dòng này.")
        if work_quantity_unit(item.unit) != work_quantity_unit(row["unit"]):
            raise ValueError("Đơn vị list và CAD phải khớp.")
        candidates.append(item)
    source = data["quantity_source"]
    if source == "CAD" and candidates:
        quantity = (confirmed_link_quantity(data, candidates) if data.get("cad_link") else
                    sum((item.total_qty for item in candidates), Decimal(0)))
        confirmed = data.get("confirmed_quantity")
        if confirmed is not None and Decimal(confirmed) != quantity:
            raise ValueError("Khối lượng CAD đã thay đổi. Hãy rà soát và chốt lại.")
        return quantity, candidates
    if source == "LIST" and row["list_quantity"] is not None:
        return Decimal(row["list_quantity"]), candidates
    if source == "ADJUSTED" and data["adjusted_quantity"] is not None and data["note"].strip():
        return Decimal(data["adjusted_quantity"]), candidates
    raise ValueError("Chọn dòng CAD, khối lượng từ list hoặc nhập khối lượng điều chỉnh kèm lý do.")


def cad_allocated_rates(row, linked):
    amounts = {part["cad_id"]: Decimal(part["quantity"]) for part in
               (row["decision"].get("cad_link") or {}).get("parts", [])}
    weights = [amounts.get(str(item.id), item.total_qty) for item in linked]
    zero = Decimal(0)
    total = sum(weights, zero)
    factors = [weight / item.total_qty if item.total_qty else zero for item, weight in zip(linked, weights, strict=True)]
    state = [sum(((getattr(item, field) or zero) * factor for item, factor in zip(linked, factors, strict=True)), zero) / total
             if total else zero for field in ("material_cost_state", "labor_cost_state", "machine_cost_state")]
    private = [sum(((getattr(item, field) or zero) * weight for item, weight in zip(linked, weights, strict=True)), zero) / total
               if total else zero for field in ("market_material_price", "market_labor_price")]
    return state, private, factors


def safe_cell(value: str) -> str:
    return "'" + value if value.startswith("=") else value


def group_rate_bases(row: dict, source_rows: list[dict], priced_ids) -> list[str]:
    group_row = row["group_rate"]["group_row"]
    return [
        candidate["id"] for candidate in source_rows
        if candidate["id"] in priced_ids and not candidate.get("group_rate")
        and candidate.get("filename") == row.get("filename") and candidate["sheet"] == row["sheet"]
        and any(group["row_number"] == group_row for group in candidate.get("group_path", []))
    ]


def project_quote_rows(
    project: Project, cad_items: list[BoqItem], drawings: dict[UUID, Drawing],
    *, work_rows: list[dict] | None = None, require_private_prices: bool = False, apply_private_rules: bool = True,
) -> list[BoqItem]:
    by_id = {str(item.id): item for item in cad_items}
    rows = []
    source_rows = work_rows if work_rows is not None else project.work_list or []
    invalid = invalid_allocations(project.work_list or source_rows, by_id)
    parents_with_billable_children = {
        source_coordinate(row, row["parent_row"]) for row in source_rows
        if row.get("parent_row") is not None and row_role(row) == "BILLABLE"
    }
    for row in source_rows:
        if row_role(row) != "BILLABLE":
            continue
        if source_coordinate(row) in parents_with_billable_children:
            raise ValueError(f"{row['sheet']} · dòng {row['row_number']}: chọn tính tiền theo tủ hoặc theo linh kiện.")
        try:
            quantity, linked = resolve_quantity(row, by_id)
            if row["id"] in invalid:
                raise ValueError("Dòng CAD đã được dùng cho công tác khác.")
        except ValueError as exc:
            raise ValueError(f"{row['sheet']} · dòng {row['row_number']}: {exc}") from exc
        source = row["decision"]["quantity_source"]
        description = safe_cell(row["description"])
        unit = safe_cell(row["unit"])
        zero = Decimal(0)
        state_rates, private_rates, factors = cad_allocated_rates(row, linked)
        if require_private_prices and quantity and private_price_source(row, linked) is None:
            raise ValueError(f"{row['sheet']} · dòng {row['row_number']}: chưa có đơn giá. Nhập giá hoặc xác nhận 0 đồng.")
        for mode, rates in ((QuoteType.STATE, state_rates), (QuoteType.PRIVATE, private_rates)):
            overrides = row.get("prices", {}).get(mode.value, {})
            for index, field in enumerate(("material_price", "labor_price", "machine_price")[:len(rates)]):
                if overrides.get(field) is not None:
                    rates[index] = Decimal(overrides[field])
                elif mode == QuoteType.PRIVATE and row.get("source_prices", {}).get(field) is not None:
                    rates[index] = Decimal(row["source_prices"][field])
        floors = sorted({drawings[item.drawing_id].floor_name for item in linked})
        provenance = f"{row['sheet']} · dòng {row['row_number']} · {source}"
        if floors:
            provenance += f" · CAD: {', '.join(floors)}"
        if row["decision"]["note"]:
            provenance += f" · {row['decision']['note']}"
        if row.get("price_reference_id"):
            provenance += f" · KB {row['price_reference_id']}"
        codes = {item.norm_code for item in linked}
        brands = {item.brand_origin for item in linked if item.brand_origin}
        item = BoqItem(
            id=UUID(row["id"]),
            drawing_id=linked[0].drawing_id if len({item.drawing_id for item in linked}) == 1 else None,
            system_category=SystemCategory(row["system"]) if row.get("system")
            else linked[0].system_category if linked else SystemCategory.UNKNOWN,
            layer_name="List công việc",
            description=description,
            unit=unit,
            specification=safe_cell(row["specification"]),
            brand_origin=safe_cell(row["brand"]) if row.get("brand")
            else safe_cell(next(iter(brands))) if len(brands) == 1 else None,
            norm_code=next(iter(codes)) if len(codes) == 1 else "UNMAPPED",
            total_qty=quantity,
            horizontal_qty=sum((item.horizontal_qty * factor for item, factor in zip(linked, factors, strict=True)), zero),
            vertical_qty=sum((item.vertical_qty * factor for item, factor in zip(linked, factors, strict=True)), zero),
            calculation_formula=provenance,
            market_material_price=private_rates[0],
            market_labor_price=private_rates[1],
        )
        item.work_list_cad_link = row["decision"].get("cad_link") if source == "CAD" else None
        cost = BoqCalculatorService.calculate_kb_item_costs(
            total_qty=quantity, material_unit_price=state_rates[0], labor_unit_price=state_rates[1],
            machine_unit_price=state_rates[2], item_name=description, unit=unit,
        )
        BoqCalculatorService.store_state_cost(item, cost)
        BoqCalculatorService.apply_quote_mode(item, project.quote_type)
        rows.append(item)
    if not rows:
        raise ValueError("Danh mục không còn công tác nào được đưa vào báo giá.")
    if apply_private_rules:
        by_id = {str(item.id): item for item in rows}
        for source in source_rows:
            rule = source.get("group_rate")
            item = by_id.get(source["id"])
            if rule is None or item is None:
                continue
            bases = group_rate_bases(source, source_rows, by_id)
            if not bases or item.total_qty != 1:
                raise ValueError(f"{source['sheet']} · dòng {source['row_number']}: tỷ lệ cần một nhóm có công tác gốc và khối lượng bằng 1.")
            totals = BoqCalculatorService.calculate_private_boq([by_id[item_id] for item_id in bases])
            base_amount = totals.total_material_cost if rule["base"] == "MATERIAL" else totals.subtotal_before_tax
            item.market_material_price = (base_amount * Decimal(rule["percent"]) / 100).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            item.market_labor_price = Decimal(0)
            BoqCalculatorService.apply_quote_mode(item, project.quote_type)
    return rows


def build_release_comparison(
    project: Project,
    cad_items: list[BoqItem],
    drawings: dict[UUID, Drawing],
    scope_sheets: list[str] | None = None,
    *,
    work_rows: list[dict] | None = None,
) -> dict:
    """
    Build a non-throwing, row-by-row pre-release reconciliation view comparing
    source Excel quantities & amounts against current quoted quantities, prices,
    and amounts across all work-list rows, grouped by sheet and filtered by scope.
    """
    from collections import Counter

    source_rows = work_rows if work_rows is not None else project.work_list or []
    all_sheets = list(dict.fromkeys(row["sheet"] for row in source_rows))
    if scope_sheets is None:
        in_scope_set = set(all_sheets)
    else:
        in_scope_set = set(scope_sheets)
    active_scope_sheets = [s for s in all_sheets if s in in_scope_set]

    by_id = {str(item.id): item for item in cad_items}
    invalid = invalid_allocations(source_rows, by_id)
    child_counts = Counter(
        source_coordinate(row, row["parent_row"])
        for row in source_rows
        if row.get("parent_row") is not None
    )
    parents_with_billable_children = {
        source_coordinate(row, row["parent_row"])
        for row in source_rows
        if row.get("parent_row") is not None and row_role(row) == "BILLABLE"
    }

    zero = Decimal("0")
    two_dp = Decimal("0.01")
    is_state = project.quote_type == QuoteType.STATE

    # Pass 1: compute non-group-rate amounts and collect row entries
    entries: list[dict] = []
    priced_by_id: dict[str, dict] = {}
    double_count_warning = False

    for row in source_rows:
        role = row_role(row)
        in_scope = row["sheet"] in in_scope_set
        decision = row.get("decision") or {}
        quantity_source = decision.get("quantity_source")
        decision_note = decision.get("note") or ""
        source_note = row.get("source_note") or ""
        source_qty = Decimal(row["list_quantity"]) if row.get("list_quantity") is not None else None
        source_amt = (
            Decimal(row["source_amount"]).quantize(two_dp, rounding=ROUND_HALF_UP)
            if row.get("source_amount") is not None
            else None
        )
        src_prices = row.get("source_prices") or {}

        quoted_qty: Decimal | None = None
        linked: list[BoqItem] = []
        row_error: str | None = None

        if role == "BILLABLE":
            if source_coordinate(row) in parents_with_billable_children:
                double_count_warning = True
                row_error = "Chọn tính trọn bộ tủ hoặc tính từng linh kiện."
            try:
                if row["id"] in invalid:
                    double_count_warning = True
                    raise ValueError("Nguồn CAD cần kiểm tra phân bổ trước khi tính khối lượng.")
                quoted_qty, linked = resolve_quantity(row, by_id)
            except ValueError as exc:
                row_error = row_error or str(exc)
        elif role == "INCLUDED":
            raw_q = decision.get("confirmed_quantity") or row.get("list_quantity")
            quoted_qty = Decimal(raw_q) if raw_q is not None else None
        else:
            quoted_qty = zero

        p_source = private_price_source(row, linked) if not is_state else (
            "MANUAL"
            if any(
                row.get("prices", {}).get("STATE", {}).get(f) is not None
                for f in ("material_price", "labor_price", "machine_price")
            )
            else "CAD"
            if linked
            else None
        )

        mat_rate: Decimal | None = None
        lab_rate: Decimal | None = None
        mach_rate: Decimal | None = None
        quoted_mat_cost: Decimal | None = None
        quoted_lab_cost: Decimal | None = None
        quoted_amt: Decimal | None = None

        if role == "BILLABLE" and quoted_qty is not None:
            state_rates, private_rates, _ = cad_allocated_rates(row, linked)
            if is_state:
                overrides = row.get("prices", {}).get("STATE", {})
                for idx, field in enumerate(("material_price", "labor_price", "machine_price")):
                    if overrides.get(field) is not None:
                        state_rates[idx] = Decimal(overrides[field])
                mat_rate, lab_rate, mach_rate = state_rates
                quoted_mat_cost = (quoted_qty * mat_rate).quantize(two_dp, rounding=ROUND_HALF_UP)
                quoted_lab_cost = (quoted_qty * lab_rate).quantize(two_dp, rounding=ROUND_HALF_UP)
                mach_cost = (quoted_qty * mach_rate).quantize(two_dp, rounding=ROUND_HALF_UP)
                quoted_amt = quoted_mat_cost + quoted_lab_cost + mach_cost
            else:
                overrides = row.get("prices", {}).get("PRIVATE", {})
                for idx, field in enumerate(("material_price", "labor_price")):
                    if overrides.get(field) is not None:
                        private_rates[idx] = Decimal(overrides[field])
                    elif src_prices.get(field) is not None:
                        private_rates[idx] = Decimal(src_prices[field])
                mat_rate, lab_rate = private_rates
                quoted_mat_cost = (quoted_qty * mat_rate).quantize(two_dp, rounding=ROUND_HALF_UP)
                quoted_lab_cost = (quoted_qty * lab_rate).quantize(two_dp, rounding=ROUND_HALF_UP)
                quoted_amt = quoted_mat_cost + quoted_lab_cost

        entry = {
            "id": row["id"],
            "filename": row.get("filename") or "",
            "sheet": row["sheet"],
            "row_number": row["row_number"],
            "line_code": row.get("line_code") or "",
            "description": row["description"],
            "specification": row.get("specification") or "",
            "brand": row.get("brand") or "",
            "unit": row["unit"],
            "group_path": row.get("group_path") or [],
            "parent_row": row.get("parent_row"),
            "child_count": child_counts[source_coordinate(row)],
            "in_scope": in_scope,
            "effective_role": role,
            "source_quantity": format(source_qty, "f") if source_qty is not None else None,
            "original_quantity": row.get("original_quantity"),
            "quoted_quantity": format(quoted_qty, "f") if quoted_qty is not None else None,
            "quantity_source": quantity_source,
            "quantity_delta": (
                format(quoted_qty - source_qty, "f")
                if role == "BILLABLE" and quoted_qty is not None and source_qty is not None
                else None
            ),
            "source_material_price": src_prices.get("material_price"),
            "source_labor_price": src_prices.get("labor_price"),
            "source_amount": format(source_amt, "f") if source_amt is not None else None,
            "quoted_material_price": format(mat_rate.quantize(two_dp, rounding=ROUND_HALF_UP), "f") if mat_rate is not None else None,
            "quoted_labor_price": format(lab_rate.quantize(two_dp, rounding=ROUND_HALF_UP), "f") if lab_rate is not None else None,
            "quoted_machine_price": format(mach_rate.quantize(two_dp, rounding=ROUND_HALF_UP), "f") if mach_rate is not None else None,
            "quoted_amount": format(quoted_amt, "f") if quoted_amt is not None else None,
            "amount_delta": None,
            "price_source": p_source,
            "price_reference_id": row.get("price_reference_id"),
            "decision_note": decision_note,
            "source_note": source_note,
            "flags": [],
            "primary_status": "MATCHED",
            "error": row_error,
            "_row": row,
            "_quoted_qty": quoted_qty,
            "_source_qty": source_qty,
            "_source_amt": source_amt,
            "_quoted_mat_cost": quoted_mat_cost,
            "_quoted_amt": quoted_amt,
        }
        entries.append(entry)
        if role == "BILLABLE" and quoted_qty is not None:
            priced_by_id[row["id"]] = entry

    # Pass 2: resolve GROUP_RATE rows in PRIVATE mode
    if not is_state:
        for entry in entries:
            row = entry["_row"]
            rule = row.get("group_rate")
            if rule is None or entry["effective_role"] != "BILLABLE" or entry["_quoted_qty"] is None:
                continue
            bases = group_rate_bases(row, source_rows, priced_by_id)
            if bases and entry["_quoted_qty"] == 1:
                base_amount = sum(
                    (
                        (priced_by_id[bid]["_quoted_mat_cost"] or zero)
                        if rule["base"] == "MATERIAL"
                        else (priced_by_id[bid]["_quoted_amt"] or zero)
                    )
                    for bid in bases
                )
                rate_amt = (base_amount * Decimal(rule["percent"]) / Decimal("100")).quantize(
                    two_dp, rounding=ROUND_HALF_UP
                )
                entry["quoted_material_price"] = format(rate_amt, "f")
                entry["quoted_labor_price"] = "0.00"
                entry["quoted_amount"] = format(rate_amt, "f")
                entry["_quoted_mat_cost"] = rate_amt
                entry["_quoted_amt"] = rate_amt

    # Pass 3: classify flags & aggregate per-sheet and scoped grand totals
    sheet_stats: dict[str, dict] = {
        s: {
            "sheet": s,
            "in_scope": s in in_scope_set,
            "source_total": zero,
            "quoted_total": zero,
            "delta": zero,
            "billable_count": 0,
            "included_count": 0,
            "excluded_count": 0,
            "amount_diff_count": 0,
            "missing_price_count": 0,
            "unresolved_count": 0,
        }
        for s in all_sheets
    }

    out_of_scope_count = 0
    for entry in entries:
        role = entry["effective_role"]
        in_scope = entry["in_scope"]
        st = sheet_stats[entry["sheet"]]
        s_amt: Decimal | None = entry["_source_amt"]
        q_amt: Decimal | None = entry["_quoted_amt"]
        q_qty: Decimal | None = entry["_quoted_qty"]
        s_qty: Decimal | None = entry["_source_qty"]

        flags: list[str] = []
        if role == "EXCLUDED":
            st["excluded_count"] += 1
            flags.append("OUT_OF_SCOPE")
            out_of_scope_count += 1
        elif not in_scope:
            if role == "BILLABLE":
                st["billable_count"] += 1
                if s_amt is not None:
                    st["source_total"] += s_amt
                if q_amt is not None:
                    st["quoted_total"] += q_amt
            elif role == "INCLUDED":
                st["included_count"] += 1
                flags.append("INCLUDED")
            flags.append("OUT_OF_SCOPE")
            out_of_scope_count += 1
            if role == "BILLABLE" and s_amt is not None and q_amt is not None:
                delta = (q_amt - s_amt).quantize(two_dp, rounding=ROUND_HALF_UP)
                entry["amount_delta"] = format(delta, "f")
                if abs(delta) >= Decimal("1"):
                    st["amount_diff_count"] += 1
        elif role == "INCLUDED":
            st["included_count"] += 1
            flags.append("INCLUDED")
        else:
            # BILLABLE & in_scope
            st["billable_count"] += 1
            if s_amt is not None:
                st["source_total"] += s_amt
            if q_amt is not None:
                st["quoted_total"] += q_amt
            if q_qty is None:
                st["unresolved_count"] += 1
                flags.append("UNRESOLVED")
            if q_qty is not None and q_qty > 0 and entry["price_source"] is None:
                st["missing_price_count"] += 1
                flags.append("MISSING_PRICE")
            if s_amt is not None and q_amt is not None:
                delta = (q_amt - s_amt).quantize(two_dp, rounding=ROUND_HALF_UP)
                entry["amount_delta"] = format(delta, "f")
                qty_differs = s_qty is not None and q_qty is not None and q_qty != s_qty
                if abs(delta) >= Decimal("1") or qty_differs:
                    st["amount_diff_count"] += 1
                    flags.append("AMOUNT_DIFF")
            elif s_qty is not None and q_qty is not None and q_qty != s_qty:
                st["amount_diff_count"] += 1
                flags.append("AMOUNT_DIFF")
            if not flags:
                flags.append("MATCHED")

        if "OUT_OF_SCOPE" in flags:
            primary = "OUT_OF_SCOPE"
        elif "INCLUDED" in flags:
            primary = "INCLUDED"
        elif "UNRESOLVED" in flags:
            primary = "UNRESOLVED"
        elif "MISSING_PRICE" in flags:
            primary = "MISSING_PRICE"
        elif "AMOUNT_DIFF" in flags:
            primary = "AMOUNT_DIFF"
        else:
            primary = "MATCHED"

        entry["flags"] = flags
        entry["primary_status"] = primary
        for internal_key in ("_row", "_quoted_qty", "_source_qty", "_source_amt", "_quoted_mat_cost", "_quoted_amt"):
            entry.pop(internal_key, None)

    sheets_payload = []
    sum_source = zero
    sum_quoted = zero
    sum_billable = 0
    sum_included = 0
    sum_excluded = 0
    sum_diff = 0
    sum_missing = 0
    sum_unresolved = 0

    for s in all_sheets:
        st = sheet_stats[s]
        st["delta"] = (st["quoted_total"] - st["source_total"]).quantize(two_dp, rounding=ROUND_HALF_UP)
        if st["in_scope"]:
            sum_source += st["source_total"]
            sum_quoted += st["quoted_total"]
            sum_billable += st["billable_count"]
            sum_included += st["included_count"]
            sum_excluded += st["excluded_count"]
            sum_diff += st["amount_diff_count"]
            sum_missing += st["missing_price_count"]
            sum_unresolved += st["unresolved_count"]
        sheets_payload.append({
            **st,
            "source_total": format(st["source_total"].quantize(two_dp, rounding=ROUND_HALF_UP), "f"),
            "quoted_total": format(st["quoted_total"].quantize(two_dp, rounding=ROUND_HALF_UP), "f"),
            "delta": format(st["delta"], "f"),
        })

    return {
        "scope_sheets": active_scope_sheets,
        "all_sheets": all_sheets,
        "quote_type": project.quote_type.value,
        "summary": {
            "source_total": format(sum_source.quantize(two_dp, rounding=ROUND_HALF_UP), "f"),
            "quoted_total": format(sum_quoted.quantize(two_dp, rounding=ROUND_HALF_UP), "f"),
            "delta": format((sum_quoted - sum_source).quantize(two_dp, rounding=ROUND_HALF_UP), "f"),
            "billable_count": sum_billable,
            "included_count": sum_included,
            "excluded_count": sum_excluded,
            "out_of_scope_count": out_of_scope_count,
            "amount_diff_count": sum_diff,
            "missing_price_count": sum_missing,
            "unresolved_count": sum_unresolved,
            "double_count_warning": double_count_warning,
        },
        "sheets": sheets_payload,
        "rows": entries,
    }
