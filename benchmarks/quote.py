"""Read reference quantities and pre-tax prices from explicitly mapped cells."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import unicodedata

from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string
import xlrd


def text(value):
    return " ".join(unicodedata.normalize("NFC", str(value or "")).split())


def folded(value):
    return "".join(char for char in unicodedata.normalize("NFKD", text(value).casefold().replace("đ", "d"))
                   if not unicodedata.combining(char))


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


COUNT_UNITS = {"cai", "bo", "chiec", "tu", "dan", "to", "count", "pcs", "set", "ea"}
LENGTH_UNITS = {"m", "met", "meter", "metre"}


def unit_kind(value):
    label = folded(value)
    if label in COUNT_UNITS:
        return "count"
    if label in LENGTH_UNITS:
        return "m"
    return label


NOT_DERIVABLE_RULES = {
    "labour": r"^(nhan cong|cong lap dat|cong tho|chi phi nhan cong)\b",
    "testing": r"^(thi nghiem|kiem dinh|do kiem|test|chay thu|van hanh thu|can chinh|can bang|thu ap|thu kin)\b",
    "transport": r"\b(van chuyen|boc xep|cau may|xe nang|gian giao|gian thao tac)\b",
    "general_accessories": r"^(vat tu phu|phu kien chung|phu kien (lap dat|kem theo|ong))\b",
    "services_and_overheads": r"^(shopdrawing|ho so|ban ve hoan cong|bao hanh|bao tri|quan ly|chi phi khac)\b",
}

TOTAL = re.compile(r"^(tong(?: cong| sau thue| truoc thue)?|cong truoc thue|thue gtgt|vat|subtotal|grand total)\s*[:.]?$")


@dataclass(frozen=True)
class QuoteLine:
    sheet: str
    row: int
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal | None

    @property
    def value(self):
        return self.quantity * self.unit_price if self.unit_price is not None else None


def worksheet_rows(path: Path, names):
    if path.suffix.lower() == ".xls":
        book = xlrd.open_workbook(path, on_demand=True)
        try:
            for name in names:
                sheet = book.sheet_by_name(name)
                yield name, [tuple(cell.value if cell.ctype in (xlrd.XL_CELL_TEXT, xlrd.XL_CELL_NUMBER) else None
                                   for cell in sheet.row(index)) for index in range(sheet.nrows)]
        finally:
            book.release_resources()
    else:
        book = load_workbook(path, data_only=True, read_only=True)
        try:
            for name in names:
                yield name, list(book[name].values)
        finally:
            book.close()


def read_quote(path, sheets):
    lines, uncached, headers = {}, [], {}
    for name, rows in worksheet_rows(path, sheets):
        spec = sheets[name]
        columns = {key: column_index_from_string(spec[key]) - 1
                   for key in ("description", "unit", "quantity", "unit_price", "amount", "line_no")}
        if header_cell := spec.get("scope_header"):
            match = re.fullmatch(r"([A-Z]+)([1-9]\d*)", header_cell)
            col, row = match.groups()
            headers[name] = text(rows[int(row)-1][column_index_from_string(col)-1])
        for row, cells in enumerate(rows, start=1):
            if row < spec["first_row"] or row > spec.get("last_row", len(rows)):
                continue
            data = {key: cells[index] if index < len(cells) else None for key, index in columns.items()}
            description, unit = text(data["description"]), text(data["unit"])
            if not description or not unit or TOTAL.match(folded(description)):
                continue
            price = number(data["unit_price"])
            if price is None and number(data["amount"]) is None and number(data["line_no"]) is None:
                continue
            quantity = number(data["quantity"])
            if quantity is None:
                uncached.append({"sheet": name, "row": row, "description": description})
                continue
            lines[name, row] = QuoteLine(name, row, description, unit, quantity, price)
    if not lines:
        raise ValueError(f"{path.name}: no billable quote lines found in the mapped ranges.")
    return lines, uncached, headers


def reference_lines(anchors, lines):
    grouped, used = {}, set()
    for anchor in anchors:
        if "expected_quantity" in anchor:
            raise ValueError(f"{anchor['id']}: expected_quantity must come from the workbook.")
        if anchor["id"] in grouped:
            raise ValueError(f"Duplicate anchor ID: {anchor['id']}.")
        for row in [anchor, *anchor.get("additional_quote_rows", [])]:
            key = (row["quote_sheet"], row["quote_row"])
            if key in used or key not in lines:
                raise ValueError(f"{anchor['id']}: quote line {key} is missing or used twice.")
            if text(row["quote_text"]) != lines[key].description:
                raise ValueError(f"{anchor['id']}: text at {key} changed: {lines[key].description!r}.")
            if unit_kind(lines[key].unit) != unit_kind(anchor["cad_selector"]["unit"]):
                raise ValueError(f"{anchor['id']}: incompatible quote/CAD unit at {key}.")
            used.add(key)
            grouped.setdefault(anchor["id"], []).append(lines[key])
    return grouped


def not_derivable(line, rules):
    """Conservative guesses about scope items rather than geometric products."""
    return next((rule for rule in rules if re.search(NOT_DERIVABLE_RULES[rule], folded(line.description))), None)
