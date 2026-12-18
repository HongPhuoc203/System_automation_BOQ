import re
import unicodedata
from decimal import Decimal


_UNIT = re.compile(r"(?:(\d+)(?:\s+)?)?([^\d].*)")
_METERS = {"m", "mét", "met", "md", "m.d", "m dài", "mét dài"}
_COUNTS = {
    "cái", "cai", "bộ", "bo", "chiếc", "chiec", "cục", "cụm", "thiết bị",
    "tủ", "đèn", "máy", "quạt", "van", "điểm", "đầu", "ổ", "hộp", "dàn",
    "ea", "pcs", "pc", "set", "unit", "nos",
}


def unit_parts(unit: str) -> tuple[Decimal, str]:
    name = " ".join(unicodedata.normalize("NFKC", unit).casefold().split())
    match = _UNIT.fullmatch(name)
    if match is None:
        return Decimal(1), name
    size, label = match.groups()
    return Decimal(size or 1), label


def norm_quantity_divisor(unit: str) -> Decimal:
    size, _ = unit_parts(unit)
    return size if size > 0 else Decimal(1)


def is_compatible_cad_unit(entity_type: str, unit: str) -> bool:
    size, label = unit_parts(unit)
    return size > 0 and label in (_COUNTS if entity_type == "BLOCK" else _METERS)


def cad_quantity_unit(entity_type: str, rate_unit: str | None = None) -> str:
    if entity_type != "BLOCK":
        return "m"
    if rate_unit and is_compatible_cad_unit(entity_type, rate_unit):
        return unit_parts(rate_unit)[1]
    return "cái"


def work_quantity_unit(unit: str) -> str:
    """Group convertible spellings while keeping batch multipliers distinct."""
    size, label = unit_parts(unit)
    folded = lambda text: "".join(c for c in unicodedata.normalize("NFKD", text.replace("đ", "d"))
                                  if not unicodedata.combining(c))
    label = folded(label)
    if label in {folded(value) for value in _COUNTS} | {"to", "pair", "cap"}:
        # A pair is a distinct quantity from a piece or a set.
        label = "pair" if label in {"pair", "cap"} else "count"
    elif label in {folded(value) for value in _METERS}:
        label = "m"
    return label if size == 1 else f"{size} {label}"
