import re
import unicodedata
from pathlib import PurePath
from typing import Literal

DrawingDiscipline = Literal["electrical", "plumbing", "hvac", "other"]

TOKENS = {
    "electrical": {"DIEN", "ELECTRICAL", "POWER", "LIGHTING"},
    "plumbing": {"NUOC", "CTN", "PLUMBING", "SANITARY", "WATER", "THOATNUOC", "CAPNUOC"},
    "hvac": {"DHKK", "DH", "HVAC", "DIEUHOA", "AHU", "FCU", "VRV", "VRF", "DUCT"},
}


def discipline_hints(text):
    normalized = unicodedata.normalize("NFKD", text.upper().replace("Đ", "D"))
    tokens = set(re.findall(r"[A-Z]+", "".join(c for c in normalized if not unicodedata.combining(c))))
    return {name for name, keywords in TOKENS.items() if tokens & keywords}


def guess_discipline(filename, summary):
    hints = discipline_hints(PurePath(filename or "").stem)
    if len(hints) == 1:
        return next(iter(hints))
    for key in ("discipline_sheet_votes", "discipline_content_votes"):
        votes = (summary or {}).get(key, {})
        best = max(votes.values(), default=0)
        winners = [name for name, count in votes.items() if best and count == best]
        if len(winners) == 1:
            return winners[0]
    return "other"
