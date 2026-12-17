from __future__ import annotations

import logging
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional
from uuid import UUID

import ezdxf
from ezdxf.entities import DXFEntity, Insert, MText, Text
from ezdxf.path import make_path
from rtree import index as rtree_index
from shapely.geometry import LineString, Point, Polygon

from app.core.config import settings
from app.services.cad_discipline import discipline_hints
from app.services.cad_vertical import associate_layers
from app.services.cad_warnings import (
    DEFAULT_CAD_WARNING_CONFIG,
    INSUNITS_TO_METERS,
    LINE_TYPES,
    CadWarning,
    CadWarningConfig,
    CadWarningDetector,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from app.services.cad_sheets import SheetRegion

IGNORED_LAYERS = {"defpoints", "ashade", "viewport", "viewports", "title", "titleblock", "border", "frame"}

ARCH_IGNORED_PREFIXES = (
    "kt_",
    "kt-",
    "a-",
    "a_",
    "arch",
    "s-",
    "s_",
    "str_",
    "kcs_",
    "dim",
    "axis",
    "grid",
    "truc",
    "khung",
    "hatch",
    "xref",
)

ARCH_IGNORED_TOKENS = {
    "tuong",
    "tường",
    "wall",
    "walls",
    "door",
    "doors",
    "cua",
    "cửa",
    "window",
    "furn",
    "furniture",
    "noithat",
    "tnoithat",
    "column",
    "cot",
    "cột",
    "beam",
    "dam",
    "dầm",
    "slab",
    "stair",
    "axis",
    "truc",
    "trục",
    "grid",
    "dim",
    "dims",
    "dimension",
    "hatch",
    "khung",
    "title",
    "titleblock",
    "border",
    "legend",
    "chugiai",
    "viewport",
    "xref",
    "table",
    "thay",
    "thấy",
    "cayxanh",
    "nettruc",
    "netthay",
    "netmanh",
    "netcat",
    "netkhuat",
    "loptrat",
    "betong",
    "ghichu",
    "cay",
    "cây",
    "steel",
    "sothep",
    "thongke",
    "netmo",
    "kichthuoc",
    "logo",
    "tuongrao",
    "sanvuon",
    "quyhoach",
}

LEGEND_OR_TITLE_BLOCK_KEYWORDS = (
    "title",
    "khung",
    "ktdien",
    "tnuoc",
    "tenbanve",
    "ten_ban_ve",
    "ten mau",
    "legend",
    "chu_giai",
    "chugiai",
    "border",
    "frame",
    "north",
    "scale",
    "arrow",
    "axis",
    "grid",
    "tim truc",
    "truc doc",
    "truc ngang",
    "schematic",
    "nguyen_ly",
    "so_do",
    "xref",
    "kien truc",
    "kientruc",
)

# Standard TCVN3 (ABC / .Vn*) single-byte to Unicode lookup table
_TCVN3_CHAR_MAP: dict[str, str] = {
    "µ": "à", "¸": "á", "¶": "ả", "·": "ã", "¹": "ạ",
    "¨": "ă", "»": "ằ", "¾": "ắ", "¼": "ẳ", "½": "ẵ", "Æ": "ặ",
    "©": "â", "Ç": "ầ", "Ê": "ấ", "È": "ẩ", "É": "ẫ", "Ë": "ậ",
    "®": "đ",
    "Ì": "è", "Ð": "é", "Î": "ẻ", "Ï": "ẽ", "Ñ": "ẹ",
    "ª": "ê", "Ò": "ề", "Õ": "ế", "Ó": "ể", "Ô": "ễ", "Ö": "ệ",
    "×": "ì", "Ý": "í", "Ø": "ỉ", "Ü": "ĩ", "Þ": "ị",
    "ß": "ò", "ã": "ó", "á": "ỏ", "â": "õ", "ä": "ọ",
    "«": "ô", "å": "ồ", "è": "ố", "æ": "ổ", "ç": "ỗ", "é": "ộ",
    "¬": "ơ", "ê": "ờ", "í": "ớ", "ë": "ở", "ì": "ỡ", "î": "ợ",
    "ï": "ù", "ó": "ú", "ñ": "ủ", "ò": "ũ", "ô": "ụ",
    "­": "ư", "õ": "ừ", "ø": "ứ", "ö": "ử", "÷": "ữ", "ù": "ự",
    "ú": "ỳ", "ý": "ý", "û": "ỷ", "ü": "ỹ", "þ": "ỵ",
    "¡": "Ă", "¢": "Â", "§": "Đ", "£": "Ê", "¤": "Ô", "¥": "Ơ", "¦": "Ư",
}

_TCVN3_SIGNATURE_CHARS = set("µ¸¶·¹¨»¾¼½Æ©ÇÊÈÉË®ªÒÕÓÔÖ«åèæçé¬êíëìî­õøö÷ù§¡¢£¤¥¦")

# VNI-Windows multi-character & single-character sequences (longest first)
_VNI_SEQUENCES: list[tuple[str, str]] = [
    ("aà", "ằ"), ("aá", "ắ"), ("aå", "ẳ"), ("aã", "ẵ"), ("aä", "ặ"),
    ("AÀ", "Ằ"), ("AÁ", "Ắ"), ("AÅ", "Ẳ"), ("AÃ", "Ẵ"), ("AÄ", "Ặ"),
    ("aè", "ằ"), ("aé", "ắ"), ("aê", "ẳ"), ("aë", "ẵ"), ("aï", "ạ"),
    ("aù", "á"), ("aø", "à"), ("aû", "ả"), ("aõ", "ã"), ("aï", "ạ"),
    ("AÙ", "Á"), ("AØ", "À"), ("AÛ", "Ả"), ("AÕ", "Ã"), ("AÏ", "Ạ"),
    ("aê", "ă"), ("aé", "ắ"), ("aè", "ằ"), ("aú", "ẳ"), ("aü", "ẵ"), ("aë", "ặ"),
    ("AÊ", "Ă"), ("AÉ", "Ắ"), ("AÈ", "Ằ"), ("AÚ", "Ẳ"), ("AÜ", "Ẵ"), ("AË", "Ặ"),
    ("aâ", "â"), ("aá", "ấ"), ("aà", "ầ"), ("aå", "ẩ"), ("aã", "ẫ"), ("aä", "ậ"),
    ("AÂ", "Â"), ("AÁ", "Ấ"), ("AÀ", "Ầ"), ("AÅ", "Ẩ"), ("AÃ", "Ẫ"), ("AÄ", "Ậ"),
    ("eù", "é"), ("eø", "è"), ("eû", "ẻ"), ("eõ", "ẽ"), ("eï", "ẹ"),
    ("EÙ", "É"), ("EØ", "È"), ("EÛ", "Ẻ"), ("EÕ", "Ẽ"), ("EÏ", "Ẹ"),
    ("eâ", "ê"), ("eá", "ế"), ("eà", "ề"), ("eå", "ể"), ("eã", "ễ"), ("eä", "ệ"),
    ("EÂ", "Ê"), ("EÁ", "Ế"), ("EÀ", "Ề"), ("EÅ", "Ể"), ("EÃ", "Ễ"), ("EÄ", "Ệ"),
    ("où", "ó"), ("oø", "ò"), ("oû", "ỏ"), ("oõ", "õ"), ("oï", "ọ"),
    ("OÙ", "Ó"), ("OØ", "Ò"), ("OÛ", "Ỏ"), ("OÕ", "Õ"), ("OÏ", "Ọ"),
    ("oâ", "ô"), ("oá", "ố"), ("oà", "ồ"), ("oå", "ổ"), ("oã", "ỗ"), ("oä", "ộ"),
    ("OÂ", "Ô"), ("OÁ", "Ố"), ("OÀ", "Ồ"), ("OÅ", "Ổ"), ("OÃ", "Ỗ"), ("OÄ", "Ộ"),
    ("ôù", "ớ"), ("ôø", "ờ"), ("ôû", "ở"), ("ôõ", "ỡ"), ("ôï", "ợ"),
    ("ÔÙ", "Ớ"), ("ÔØ", "Ờ"), ("ÔÛ", "Ở"), ("ÔÕ", "Ỡ"), ("ÔÏ", "Ợ"),
    ("uù", "ú"), ("uø", "ù"), ("uû", "ủ"), ("uõ", "ũ"), ("uï", "ụ"),
    ("UÙ", "Ú"), ("UØ", "Ù"), ("UÛ", "Ủ"), ("UÕ", "Ũ"), ("UÏ", "Ụ"),
    ("öù", "ứ"), ("öø", "ừ"), ("öû", "ử"), ("öõ", "ữ"), ("öï", "ự"),
    ("ÖÙ", "Ứ"), ("ÖØ", "Ừ"), ("ÖÛ", "Ử"), ("ÖÕ", "Ữ"), ("ÖÏ", "Ự"),
    ("yù", "ý"), ("yø", "ỳ"), ("yû", "ỷ"), ("yõ", "ỹ"), ("î", "ỵ"),
    ("YÙ", "Ý"), ("YØ", "Ỳ"), ("YÛ", "Ỷ"), ("YÕ", "Ỹ"), ("Î", "Ỵ"),
    ("í", "í"), ("ì", "ì"), ("æ", "ỉ"), ("ó", "ĩ"), ("ò", "ị"),
    ("Í", "Í"), ("Ì", "Ì"), ("Æ", "Ỉ"), ("Ó", "Ĩ"), ("Ò", "Ị"),
    ("ñ", "đ"), ("Ñ", "Đ"), ("ô", "ơ"), ("Ô", "Ơ"), ("ö", "ư"), ("Ö", "Ư"),
]

_UNICODE_VI_RE = re.compile(
    r"[ăâđêôơưĂÂĐÊÔƠƯ"
    r"àáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
    r"ÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]"
)
_DXF_UNICODE_ESC_RE = re.compile(r"\\U\+([0-9A-Fa-f]{4})", re.IGNORECASE)
_DXF_SPECIAL_SYMBOLS = (
    ("%%c", "Ø"),
    ("%%C", "Ø"),
    ("%%d", "°"),
    ("%%D", "°"),
    ("%%p", "±"),
    ("%%P", "±"),
    ("%%u", ""),
    ("%%U", ""),
    ("%%o", ""),
    ("%%O", ""),
)


def sanitize_utf8_text(raw: str) -> str:
    """Strip lone UTF-16 surrogates (e.g. from LibreDWG) and decode DXF \\U+XXXX & %%C escapes."""
    if not raw:
        return ""
    cleaned = raw.encode("utf-8", errors="ignore").decode("utf-8")
    if "\\U+" in cleaned or "\\u+" in cleaned:
        cleaned = _DXF_UNICODE_ESC_RE.sub(lambda m: chr(int(m.group(1), 16)), cleaned)
    if "%%" in cleaned:
        for seq, sym in _DXF_SPECIAL_SYMBOLS:
            if seq in cleaned:
                cleaned = cleaned.replace(seq, sym)
    return cleaned


_NON_LATIN1_VI_RE = re.compile(
    r"[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01A0\u01A1\u01AF\u01B0\u1EA0-\u1EF9]"
)
_TCVN3_FONT_RE = re.compile(r"(?:^|[\s/\\])(?:\.vn|vn|\.vh|vh)[a-z0-9_\-]|tcvn|abc")


def decode_vietnamese_cad_text(raw: str, font_name: str = "") -> str:
    """
    Sanitize DXF Unicode escapes/surrogates and convert legacy Vietnamese AutoCAD
    encodings (TCVN3/.Vn*/VN*/VH* and VNI) to Unicode when indicated by font metadata.
    Leaves already-valid multi-byte Unicode Vietnamese strings untouched.
    """
    if not raw:
        return ""

    text = sanitize_utf8_text(raw)
    if _NON_LATIN1_VI_RE.search(text):
        return text

    font_lower = (font_name or "").lower()
    is_vni_font = "vni" in font_lower
    is_tcvn3_font = bool(_TCVN3_FONT_RE.search(font_lower))

    if is_vni_font:
        out = text
        for src, dst in _VNI_SEQUENCES:
            if src in out:
                out = out.replace(src, dst)
        return out

    if is_tcvn3_font:
        return "".join(_TCVN3_CHAR_MAP.get(ch, ch) for ch in text)

    return text


def is_ignored_layer_name(layer_name: str, filter_architectural: bool = True) -> bool:
    """Return True if a CAD layer should be skipped (Defpoints or architectural/auxiliary layer)."""
    raw = sanitize_utf8_text(layer_name or "").strip().lower()
    if not raw:
        return False
    if raw in IGNORED_LAYERS:
        return True
    if not filter_architectural:
        return False

    # Strip XREF or AutoCAD Bound-XREF prefix ("XREF_NAME|LAYER" or "XREF_NAME$0$LAYER")
    local_name = re.split(r"\||\$[0-9]+\$", raw)[-1].lstrip("@")
    if local_name in IGNORED_LAYERS:
        return True
    if any(local_name.startswith(pref) for pref in ARCH_IGNORED_PREFIXES):
        return True
    if any(
        kw in local_name
        for kw in (
            "cay xanh",
            "nét tường",
            "net tuong",
            "nét text",
            "kich thuoc",
            "kích thước",
            "nét mờ",
            "net mo",
            "chỉ giới",
            "chi gioi",
            "block mau nha",
            "ten mau",
        )
    ):
        return True

    tokens = {tok for tok in re.split(r"[\s_\-.$|:/]+", local_name) if tok}
    return bool(tokens & ARCH_IGNORED_TOKENS)


def is_legend_or_title_block(block_name: str) -> bool:
    """Return True for non-M&E annotation/titleblock/legend/schematic blocks."""
    low = sanitize_utf8_text(block_name or "").strip().lower()
    if not low:
        return False
    return any(kw in low for kw in LEGEND_OR_TITLE_BLOCK_KEYWORDS)


@dataclass(slots=True)
class TextAnnotation:
    text: str
    x: float
    y: float
    layer: str


@dataclass(slots=True)
class BlockAggregate:
    layer_name: str
    block_name: str
    quantity_count: int
    nearest_text: Optional[str] = None
    nearest_text_distance_m: Optional[float] = None
    attributes: dict[str, Any] = field(default_factory=dict)
    sample_points_m: list[list[float]] = field(default_factory=list)
    vertical_layer_counts: dict[str, int] = field(default_factory=dict)
    sheet_breakdown: list[dict[str, Any]] = field(default_factory=list)
    mapped_item: str | None = None


@dataclass(slots=True)
class PolylineAggregate:
    layer_name: str
    entity_type: str  # POLYLINE / LINE / ARC / SPLINE (normalized to POLYLINE in DB)
    segment_count: int
    total_length_m: Decimal
    nearest_text: Optional[str] = None
    nearest_text_distance_m: Optional[float] = None
    bbox_m: Optional[list[float]] = None
    sheet_breakdown: list[dict[str, Any]] = field(default_factory=list)
    block_name: str | None = None


@dataclass(slots=True)
class ParsedCadResult:
    insunits: int
    unit_scale_to_m: float
    layers_found: list[str]
    block_aggregates: list[BlockAggregate]
    polyline_aggregates: list[PolylineAggregate]
    render_json: dict[str, Any]
    stats: dict[str, Any]
    warnings: list[CadWarning] = field(default_factory=list)
    sheets: list[SheetRegion] = field(default_factory=list)
    schedules: list[dict[str, Any]] = field(default_factory=list)


class CadParserService:
    """
    Pure-Python CAD geometry parser using ezdxf, shapely, and rtree.
    Strictly deterministic: handles drawing cleanup, architectural layer filtering,
    TCVN3/VNI Vietnamese decoding, block counting (ATTRIB-first), XREF/legend filtering,
    polyline length measurement by layer, and layer-aware nearest-text spatial lookup.
    """

    def __init__(
        self,
        max_text_search_radius_m: Optional[float] = None,
        curve_flattening_distance_m: Optional[float] = None,
        warning_config: CadWarningConfig = DEFAULT_CAD_WARNING_CONFIG,
    ) -> None:
        self.max_text_search_radius_m = (
            max_text_search_radius_m
            if max_text_search_radius_m is not None
            else settings.CAD_MAX_TEXT_SEARCH_RADIUS_M
        )
        self.curve_flattening_distance_m = (
            curve_flattening_distance_m
            if curve_flattening_distance_m is not None
            else settings.CAD_CURVE_FLATTENING_DISTANCE_M
        )
        self.warning_config = warning_config

    def parse_dxf_file(
        self,
        file_path: str | Path,
        unit_scale_override: Optional[float] = None,
        region_polygon_m: Optional[list[tuple[float, float]]] = None,
        include_frozen_layers: bool = False,
        filter_architectural_layers: bool = True,
        confirmed_units: int | None = None,
        sheets: list[SheetRegion] | None = None,
        block_rules: dict[str, dict[str, Any]] | None = None,
        drawing_id: UUID | None = None,
        refresh_sheet_metadata: bool = False,
        merged_route_layers: set[str] | None = None,
        outline_rules: dict[tuple[str, str], bool] | None = None,
    ) -> ParsedCadResult:
        """
        Parse a DXF file from disk, clean entities, count blocks, measure polylines
        grouped by layer, attach ATTRIB/nearest text annotations via R-tree, and produce
        lightweight 2D JSON for frontend rendering.
        """
        from app.services.cad_sheets import (SheetTakeoff, block_discipline, caption_scale, detect_sheets, fold,
                                              is_title_insert, scale_denominator)
        from app.services.cad_schedules import read_schedules

        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"DXF file not found: {path}")

        doc = ezdxf.readfile(str(path))
        msp = doc.modelspace()

        insunits = int(doc.header.get("$INSUNITS", 0) or 0)
        scale_to_m = INSUNITS_TO_METERS.get(insunits, INSUNITS_TO_METERS[0])
        if confirmed_units is not None:
            scale_to_m = INSUNITS_TO_METERS[confirmed_units]
        elif unit_scale_override is not None:
            scale_to_m = unit_scale_override
        warning_detector = CadWarningDetector(doc, scale_to_m, self.warning_config)

        region_poly: Optional[Polygon] = (
            Polygon(region_polygon_m) if region_polygon_m and len(region_polygon_m) >= 3 else None
        )

        style_fonts = self._collect_style_fonts(doc)
        detected = sheets is None
        if detected:
            sheets = detect_sheets(doc, scale_to_m, style_fonts, drawing_id)
        elif refresh_sheet_metadata:
            for sheet in sheets:
                ratio = scale_denominator(sheet.scale_text) or caption_scale(sheet.caption, sheet.type_guess)
                if ratio and sheet.scale_text is None:
                    sheet.scale_text = f"1:{ratio}"
                sheet.scale_denominator = ratio
        takeoff = SheetTakeoff(sheets, scale_to_m, settings.CAD_SHEET_DEDUP_TOLERANCE_M)
        frame_handles = {handle for sheet in sheets for handle in sheet.frame_handles}
        rules = {name.casefold(): rule for name, rule in (block_rules or {}).items()}
        active_layers, ignored_arch_layers = self._collect_active_layers(
            doc,
            include_frozen=include_frozen_layers,
            filter_architectural=filter_architectural_layers,
        )

        # 1. Extract TEXT & MTEXT (decoding TCVN3/VNI) and build R-tree spatial index (in meters)
        texts, text_rtree = self._build_text_index(
            msp, active_layers, scale_to_m, region_poly, style_fonts, filter_architectural_layers
        )
        candidates = {}
        outline_roots = []
        outline_choices = {(kind, name.casefold()): enabled for (kind, name), enabled in (outline_rules or {}).items()}
        raw_counts = defaultdict(int)
        for entity in msp.query("INSERT"):
            raw_layer = str(entity.dxf.layer)
            layer = sanitize_utf8_text(raw_layer)
            name = self._resolve_block_name(entity)
            rule = rules.get(name.casefold(), {})
            if is_title_insert(name) or is_legend_or_title_block(name) or self._is_xref_insert(doc, entity):
                continue
            if rule.get("action") == "ignore" or is_ignored_layer_name(layer, filter_architectural=False):
                continue
            if active_layers is not None and raw_layer not in active_layers and layer not in active_layers:
                if rule.get("action") != "map" or not is_ignored_layer_name(layer) or (
                    doc.layers.has_entry(raw_layer) and (
                        not doc.layers.get(raw_layer).is_on() or (not include_frozen_layers and doc.layers.get(raw_layer).is_frozen())
                    )
                ):
                    continue
            if outline_choices and sheets:
                target = ("block", name.casefold())
                if target not in outline_choices:
                    target = ("layer", layer.casefold())
                if outline_choices.get(target):
                    outline_roots.append((entity, layer, name, {"target_kind": target[0], "name": target[1]}))
            insert = entity.ocs().to_wcs(entity.dxf.insert) if sheets else entity.dxf.insert
            point = Point(float(insert.x) * scale_to_m, float(insert.y) * scale_to_m)
            if region_poly is not None and not region_poly.contains(point):
                continue
            sheet = takeoff.sheet_at(point) if sheets else None
            candidates[entity.dxf.handle] = (name, sheet, point, rule)
            if sheet is not None or not sheets:
                raw_counts[name.casefold()] += 1
        if detected or refresh_sheet_metadata:
            takeoff.infer_floors(((name.casefold(), sheet, point) for name, sheet, point, _ in candidates.values()),
                                 legacy=not detected)
        high_counts = {key: count for key, count in raw_counts.items() if count > 100 and rules.get(key, {}).get("action") != "map"}
        plans = {sheet.id for sheet in takeoff.included if sheet.type_guess == "plan"}
        unclassified = {name.casefold() for name, sheet, _, rule in candidates.values()
                        if sheet is not None and sheet.id in plans and block_discipline(rule) is None} if len(plans) > 1 else set()
        dedup, dedup_warnings = takeoff.resolve_repeats({handle: candidate for handle, candidate in candidates.items()
                                                       if candidate[0].casefold() not in high_counts and (
                                                           candidate[0].casefold() not in unclassified
                                                           or (candidate[1] is not None and candidate[1].id in plans))})
        block_sheets = defaultdict(dict)
        route_sheets = defaultdict(dict)
        route_parts = defaultdict(list)
        route_warnings = []
        pipe_circles = defaultdict(int)

        # 2. Extract and count INSERT blocks + measure linear entities
        block_buckets: dict[tuple[str, str], dict[str, Any]] = defaultdict(
            lambda: {
                "count": 0,
                "attributes": defaultdict(set),
                "points_m": [],
                "attrib_texts": [],
                "same_layer_texts": [],
                "fallback_texts": [],
                "same_layer_distances": [],
                "fallback_distances": [],
            }
        )
        polyline_buckets: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "count": 0,
                "length_m": 0.0,
                "same_layer_texts": [],
                "fallback_texts": [],
                "same_layer_distances": [],
                "fallback_distances": [],
                "min_x": math.inf,
                "min_y": math.inf,
                "max_x": -math.inf,
                "max_y": -math.inf,
            }
        )

        render_polylines: list[dict[str, Any]] = []
        render_blocks: list[dict[str, Any]] = []
        placements = []
        measured_routes = []
        layers_seen: set[str] = set()
        xref_blocks_skipped = 0
        legend_blocks_skipped = 0
        discipline_content_votes = Counter()
        layer_discipline_hints = {}

        global_min_x, global_min_y = math.inf, math.inf
        global_max_x, global_max_y = -math.inf, -math.inf

        flattening_raw = max(self.curve_flattening_distance_m / scale_to_m, 1e-4)

        for entity in msp:
            raw_layer = str(entity.dxf.layer) if entity.dxf.hasattr("layer") else "0"
            layer_name = sanitize_utf8_text(raw_layer)
            ignored_layer = is_ignored_layer_name(layer_name, filter_architectural=False)
            architectural_layer = not ignored_layer and is_ignored_layer_name(layer_name)
            dxftype = entity.dxftype()
            me_entity = warning_detector.observe_content(entity, layer_name, architectural_layer, ignored_layer)
            candidate = candidates.get(entity.dxf.handle) if dxftype == "INSERT" else None
            explicitly_mapped = candidate is not None and candidate[3].get("action") == "map"
            if ignored_layer or (filter_architectural_layers and architectural_layer and not explicitly_mapped):
                ignored_arch_layers.add(layer_name)
                if architectural_layer and me_entity and dxftype == "INSERT":
                    warning_detector.skipped_devices[layer_name] += 1
                continue
            if not explicitly_mapped and active_layers is not None and raw_layer not in active_layers and layer_name not in active_layers:
                continue
            if me_entity:
                if layer_name not in layer_discipline_hints:
                    layer_discipline_hints[layer_name] = discipline_hints(layer_name)
                discipline_content_votes.update(layer_discipline_hints[layer_name])

            if dxftype == "INSERT":
                if self._is_xref_insert(doc, entity):
                    xref_blocks_skipped += 1
                    continue

                block_name = self._resolve_block_name(entity)
                if is_legend_or_title_block(block_name) or is_title_insert(block_name):
                    legend_blocks_skipped += 1
                    continue

                if candidate is None:
                    continue
                block_name, sheet, point, rule = candidate
                x_m, y_m = point.x, point.y
                attribs = self._extract_insert_attribs(entity, style_fonts)
                render_blocks.append({"layer": layer_name, "name": block_name, "x": round(x_m, 3),
                                      "y": round(y_m, 3), "attribs": attribs})
                if (sheets and sheet is None) or block_name.casefold() in high_counts:
                    continue
                fallback_plan = block_name.casefold() in unclassified
                if fallback_plan and (sheet is None or sheet.id not in plans):
                    continue
                if sheet is not None:
                    breakdown = block_sheets[layer_name, block_name].setdefault(str(sheet.id), {
                        "sheet_id": str(sheet.id), "label": sheet.label, "count": 0, "saved_count": 0,
                        "floor": sheet.floor_guess, "workshop": sheet.workshop_guess,
                    })
                    if fallback_plan:
                        breakdown.setdefault("unclassified_plan_rule", "included_plan_floor_dedup")
                        breakdown.setdefault("unclassified_plan_count", 0)
                        breakdown.setdefault("unclassified_retained_handles", [])
                    if decision := dedup.get(entity.dxf.handle):
                        breakdown.setdefault("dedup_decisions", []).append(decision)
                        if not decision["retained"]:
                            breakdown["saved_count"] += 1
                            continue
                    breakdown["count"] += 1
                    breakdown.setdefault("count_positions_m", []).append([round(value, 6) for value in takeoff.relative(sheet, point)])
                    if fallback_plan:
                        breakdown["unclassified_plan_count"] += 1
                        breakdown["unclassified_retained_handles"].append(entity.dxf.handle)
                else:
                    breakdown = block_sheets[layer_name, block_name].setdefault(None, {
                        "sheet_id": None, "label": "Model space", "count": 0, "count_positions_m": [],
                    })
                    breakdown["count"] += 1
                    breakdown["count_positions_m"].append([round(x_m, 6), round(y_m, 6)])

                warning_detector.observe_insert(entity, layer_name, block_name)
                placements.append((layer_name, block_name, Point(x_m, y_m)))
                layers_seen.add(layer_name)
                attrib_summary = self._summarize_attribs(attribs)

                bucket = block_buckets[(layer_name, block_name)]
                bucket["count"] += 1
                for k, v in attribs.items():
                    if v:
                        bucket["attributes"][k].add(v)
                if len(bucket["points_m"]) < 50:
                    bucket["points_m"].append([round(x_m, 3), round(y_m, 3)])

                if attrib_summary:
                    bucket["attrib_texts"].append(attrib_summary)
                else:
                    nearest_txt, nearest_dist, same_layer = self._find_nearest_text_detailed(
                        x_m, y_m, texts, text_rtree, preferred_layer=layer_name
                    )
                    if nearest_txt:
                        if same_layer:
                            bucket["same_layer_texts"].append(nearest_txt)
                            if nearest_dist is not None:
                                bucket["same_layer_distances"].append(nearest_dist)
                        else:
                            bucket["fallback_texts"].append(nearest_txt)
                            if nearest_dist is not None:
                                bucket["fallback_distances"].append(nearest_dist)

                global_min_x = min(global_min_x, x_m)
                global_min_y = min(global_min_y, y_m)
                global_max_x = max(global_max_x, x_m)
                global_max_y = max(global_max_y, y_m)

            elif dxftype in LINE_TYPES:
                line_geom_m = self._entity_to_linestring_m(
                    entity, scale_to_m=scale_to_m, flattening_raw=flattening_raw
                )
                if line_geom_m is None or line_geom_m.length <= 1e-6:
                    continue

                measured = line_geom_m.intersection(region_poly) if region_poly is not None else line_geom_m
                render_polylines.append({"layer": layer_name, "type": dxftype, "length_m": round(measured.length, 4),
                                         "points": [[round(x, 3), round(y, 3)] for x, y in line_geom_m.coords]})
                if entity.dxf.handle in frame_handles:
                    continue
                parts = list(takeoff.route_parts(measured)) if sheets else [(None, measured)]
                seg_len_m = sum(part.length for _, part in parts)
                if seg_len_m <= 1e-6:
                    continue
                if dxftype == "CIRCLE":
                    if re.search(r"(?:^|[\W_])(?:PIPE|PIPING|ONG|CONDENSATE)(?=$|[\W_])", fold(layer_name)):
                        pipe_circles[layer_name] += 1
                    continue
                centroid = parts[0][1].centroid
                for sheet, part in parts:
                    measured_routes.append((layer_name, part))
                    if sheet is not None:
                        route_parts[layer_name, str(sheet.id)].append((entity.dxf.handle, part))
                        breakdown = route_sheets[layer_name].setdefault(str(sheet.id), {
                            "sheet_id": str(sheet.id), "label": sheet.label, "length_m": 0.0,
                        })
                        breakdown["length_m"] += part.length

                warning_detector.observe_line(entity, raw_layer, layer_name, line_geom_m, seg_len_m, architectural_layer)
                layers_seen.add(layer_name)
                nearest_txt, nearest_dist, same_layer = self._find_nearest_text_detailed(
                    centroid.x, centroid.y, texts, text_rtree, preferred_layer=layer_name
                )

                minx, miny, maxx, maxy = line_geom_m.bounds
                pb = polyline_buckets[layer_name]
                pb["count"] += 1
                pb["length_m"] += seg_len_m
                pb["min_x"] = min(pb["min_x"], minx)
                pb["min_y"] = min(pb["min_y"], miny)
                pb["max_x"] = max(pb["max_x"], maxx)
                pb["max_y"] = max(pb["max_y"], maxy)
                if nearest_txt:
                    if same_layer:
                        pb["same_layer_texts"].append(nearest_txt)
                        if nearest_dist is not None:
                            pb["same_layer_distances"].append(nearest_dist)
                    else:
                        pb["fallback_texts"].append(nearest_txt)
                        if nearest_dist is not None:
                            pb["fallback_distances"].append(nearest_dist)

                global_min_x = min(global_min_x, minx)
                global_min_y = min(global_min_y, miny)
                global_max_x = max(global_max_x, maxx)
                global_max_y = max(global_max_y, maxy)

        # 3. Build deterministic aggregates
        vertical_layers = associate_layers(placements, measured_routes, settings.CAD_VERTICAL_ASSOCIATION_TOLERANCE_M)
        block_aggregates: list[BlockAggregate] = []
        for (layer_name, block_name), data in sorted(block_buckets.items()):
            if data["attrib_texts"]:
                common_text = self._most_common_text(data["attrib_texts"])
                avg_dist: Optional[float] = 0.0
            elif data["same_layer_texts"]:
                common_text = self._most_common_text(data["same_layer_texts"])
                dists = data["same_layer_distances"]
                avg_dist = round(sum(dists) / len(dists), 3) if dists else None
            else:
                common_text = self._most_common_text(data["fallback_texts"])
                dists = data["fallback_distances"]
                avg_dist = round(sum(dists) / len(dists), 3) if dists else None

            attrs_serialized = {k: sorted(v) for k, v in data["attributes"].items()}
            block_aggregates.append(
                BlockAggregate(
                    layer_name=layer_name,
                    block_name=block_name,
                    quantity_count=data["count"],
                    nearest_text=common_text,
                    nearest_text_distance_m=avg_dist,
                    attributes=attrs_serialized,
                    sample_points_m=data["points_m"],
                    vertical_layer_counts=dict(vertical_layers[layer_name, block_name]),
                    sheet_breakdown=list(block_sheets[layer_name, block_name].values()),
                    mapped_item=rules[block_name.casefold()].get("item_name") if (
                        rules.get(block_name.casefold(), {}).get("action") == "map"
                    ) else None,
                )
            )

        polyline_aggregates: list[PolylineAggregate] = []
        from app.services.cad_route_overlap import overlap_length

        for layer_name, data in sorted(polyline_buckets.items()):
            use_merged = layer_name in (merged_route_layers or ())
            deduction_m = 0.0
            for sheet_id, row in route_sheets[layer_name].items():
                raw = row["length_m"]
                overlap, handles = overlap_length(route_parts[layer_name, sheet_id], settings.CAD_ROUTE_OVERLAP_TOLERANCE_M)
                overlap = min(overlap, raw)
                row.update(raw_length_m=round(raw, 4), merged_length_m=round(raw - overlap, 4),
                           overlapped_length_m=round(overlap, 4), length_rule="merged" if use_merged else "raw")
                if use_merged:
                    deduction_m += overlap
                    row["length_m"] = raw - overlap
                if row["overlapped_length_m"]:
                    row["overlap_source_handles"] = handles
                    route_warnings.append(CadWarning(
                        code="OVERLAPPING_ROUTE_SEGMENTS", severity="warning", layer=layer_name,
                        message=f"Tờ {row['label']}: {row['overlapped_length_m']} m tuyến trùng vết trên lớp {layer_name}.",
                        suggestion="Kiểm tra bản vẽ. Hai tuyến riêng có thể dùng chung vết; chỉ chọn chiều dài gộp khi đã xác minh.",
                        value={"sheet_id": sheet_id, "sheet": row["label"], "raw_length_m": row["raw_length_m"],
                               "merged_length_m": row["merged_length_m"], "overlapped_length_m": row["overlapped_length_m"],
                               "source_handles": handles}))
            if use_merged and route_sheets[layer_name]:
                route_warnings.append(CadWarning(code="MERGED_ROUTE_LENGTH_SELECTED", severity="warning", layer=layer_name,
                                                 message=f"Đang dùng chiều dài gộp cho lớp {layer_name}.",
                                                 suggestion="Rà soát chiều dài gốc và chiều dài gộp trước khi duyệt."))
            if data["same_layer_texts"]:
                common_text = self._most_common_text(data["same_layer_texts"])
                dists = data["same_layer_distances"]
            else:
                common_text = self._most_common_text(data["fallback_texts"])
                dists = data["fallback_distances"]
            avg_dist = round(sum(dists) / len(dists), 3) if dists else None
            bbox = (
                [
                    round(data["min_x"], 3),
                    round(data["min_y"], 3),
                    round(data["max_x"], 3),
                    round(data["max_y"], 3),
                ]
                if data["min_x"] < math.inf
                else None
            )
            polyline_aggregates.append(
                PolylineAggregate(
                    layer_name=layer_name,
                    entity_type="POLYLINE",
                    segment_count=data["count"],
                    total_length_m=Decimal(f"{max(0.0, data['length_m'] - deduction_m):.4f}"),
                    nearest_text=common_text,
                    nearest_text_distance_m=avg_dist,
                    bbox_m=bbox,
                    sheet_breakdown=[{**row, "length_m": round(row["length_m"], 4)}
                                     for row in route_sheets[layer_name].values()],
                )
            )

        bounds = (
            [
                round(global_min_x, 3),
                round(global_min_y, 3),
                round(global_max_x, 3),
                round(global_max_y, 3),
            ]
            if global_min_x < math.inf
            else [0.0, 0.0, 0.0, 0.0]
        )

        if sheets:
            bounds = [min(sheet.bounds[0] for sheet in sheets) * scale_to_m, min(sheet.bounds[1] for sheet in sheets) * scale_to_m,
                      max(sheet.bounds[2] for sheet in sheets) * scale_to_m, max(sheet.bounds[3] for sheet in sheets) * scale_to_m]
        render_json = {
            "units": "meters",
            "insunits": insunits,
            "scale_to_m": scale_to_m,
            "bounds_m": bounds,
            "layers": sorted(layers_seen),
            "blocks": render_blocks[:5000],
            "polylines": render_polylines[:10000],
            "texts": [
                {"text": t.text, "x": round(t.x, 3), "y": round(t.y, 3), "layer": t.layer}
                for t in texts[:2000]  # cap preview texts to keep viewer payload lightweight
            ],
        }

        stats = {
            "total_block_types": len(block_aggregates),
            "total_block_instances": sum(b.quantity_count for b in block_aggregates),
            "total_polyline_layers": len(polyline_aggregates),
            "total_polyline_length_m": float(
                sum((p.total_length_m for p in polyline_aggregates), Decimal("0.0"))
            ),
            "total_texts_indexed": len(texts),
            "xref_blocks_skipped": xref_blocks_skipped,
            "legend_blocks_skipped": legend_blocks_skipped,
            "ignored_arch_layers_count": len(ignored_arch_layers),
            "ignored_arch_layers": sorted(ignored_arch_layers)[:50],
            "sheet_takeoff": True,
            "sheet_scales": list(takeoff.scale_checks(confirmed_units if confirmed_units is not None else insunits)),
            "sheet_metadata_checked": True,
            "domain_content": dict(warning_detector.content),
            "discipline_content_votes": dict(discipline_content_votes),
            "discipline_sheet_votes": dict(Counter(hint for sheet in sheets if sheet.included and sheet.type_guess == "plan"
                                                   for hint in discipline_hints(sheet.caption))),
        }

        outline_warnings = []
        if outline_roots:
            from app.services.cad_outlines import measure_outlines, source_key

            outlines = measure_outlines(self, outline_roots, takeoff, flattening_raw, region_poly)
            for (layer, name), by_sheet in sorted(outlines.items()):
                breakdown, count, length = [], 0, 0.0
                for row in by_sheet.values():
                    groups = [group for _, group in sorted(row.pop("widths").items())]
                    sheet_length = sum(group["estimated_length_m"] for group in groups)
                    count += sum(group["retained_outline_count"] for group in groups)
                    length += sheet_length
                    for group in groups:
                        group["estimated_length_m"] = round(group["estimated_length_m"], 4)
                    breakdown.append({**row, "length_m": round(sheet_length, 4), "outline_widths": groups})
                synthetic_block = source_key(name)
                polyline_aggregates.append(PolylineAggregate(layer, "POLYLINE", count, Decimal(f"{length:.4f}"),
                                                             sheet_breakdown=breakdown, block_name=synthetic_block))
                outline_warnings.append(CadWarning(code="BLOCK_OUTLINE_ESTIMATE", severity="warning", layer=layer, block=synthetic_block,
                                                   message=f"Chiều dài trong block {name} được ước tính từ diện tích và bề rộng đường viền.",
                                                   suggestion="Kiểm tra bề rộng và đường tim. Phụ kiện và đoạn uốn chỉ là ước tính.",
                                                   value={"source_block": name, "length_m": round(length, 4), "outline_count": count}))
            stats["total_polyline_layers"] = len({line.layer_name for line in polyline_aggregates})
            stats["total_polyline_length_m"] = float(sum(line.total_length_m for line in polyline_aggregates))
        warnings = warning_detector.finish(empty=not block_aggregates and not polyline_aggregates)
        warnings.extend(takeoff.warnings(insunits, confirmed_units is not None))
        warnings.extend(dedup_warnings)
        for aggregate in block_aggregates:
            if aggregate.block_name.casefold() in unclassified:
                warnings.append(CadWarning(code="UNCLASSIFIED_PLAN_TAKEOFF", severity="warning", layer=aggregate.layer_name,
                                           block=aggregate.block_name,
                                           message=f"Block {aggregate.block_name} chưa phân loại. Đang dùng số vị trí đã gộp trùng trên các tờ mặt bằng được chọn.",
                                           suggestion="Xác nhận loại thiết bị và kiểm tra các ký hiệu nền trước khi duyệt.",
                                           value={"count": aggregate.quantity_count, "rule": "included_plan_floor_dedup"}))
        warnings.extend(route_warnings)
        warnings.extend(outline_warnings)
        schedules = read_schedules(msp, takeoff, style_fonts)
        for table in schedules:
            if table["confidence"] == "low":
                warnings.append(CadWarning(code="CAD_SCHEDULE_UNCERTAIN", severity="warning",
                                           message=f"Bảng thống kê trên tờ {table['sheet']} chưa đọc chắc chắn.",
                                           suggestion="Xem các ô gốc và kiểm tra bảng trong bản vẽ.",
                                           value={"sheet": table["sheet"], "table_id": table["id"]}))
        if not sheets:
            warnings.append(CadWarning(code="NO_SHEETS_DETECTED", severity="warning",
                                       message="Không tìm thấy khung tờ. Đã tính toàn bản vẽ, chưa gộp thiết bị trùng giữa các tờ.",
                                       suggestion="Kiểm tra tổng khối lượng và phạm vi bản vẽ trước khi chốt BOQ."))
        for layer, count in sorted(pipe_circles.items()):
            warnings.append(CadWarning(code="PIPE_CIRCLES_IGNORED", severity="info", layer=layer,
                                       message=f"Đã bỏ qua {count} đường tròn khi đo chiều dài ống trên lớp {layer}.",
                                       suggestion="Kiểm tra các ký hiệu tròn nếu cần bóc tách riêng.", value={"count": count}))
        names = {name.casefold(): name for name, _, _, _ in candidates.values()}
        for key, count in sorted(high_counts.items()):
            warnings.append(CadWarning(code="UNMAPPED_HIGH_COUNT_BLOCK", severity="warning", block=names[key],
                                       message=f"Block {names[key]} có {count} vị trí và đang chờ chọn hạng mục BOQ.",
                                       suggestion="Ánh xạ block tới hạng mục hoặc đánh dấu bỏ qua.", value={"count": count}))
        render_json["warnings"] = warnings
        return ParsedCadResult(
            insunits=insunits,
            unit_scale_to_m=scale_to_m,
            layers_found=sorted(layers_seen),
            block_aggregates=block_aggregates,
            polyline_aggregates=polyline_aggregates,
            render_json=render_json,
            stats=stats,
            warnings=warnings,
            sheets=sheets,
            schedules=schedules,
        )

    @staticmethod
    def _collect_style_fonts(doc: ezdxf.document.Drawing) -> dict[str, str]:
        fonts: dict[str, str] = {}
        if not hasattr(doc, "styles"):
            return fonts
        try:
            for style in doc.styles:
                name = str(style.dxf.name).lower()
                font = str(getattr(style.dxf, "font", "") or "")
                bigfont = str(getattr(style.dxf, "bigfont", "") or "")
                fonts[name] = f"{name} {font} {bigfont}".strip()
        except Exception:
            pass
        return fonts

    def _collect_active_layers(
        self,
        doc: ezdxf.document.Drawing,
        include_frozen: bool,
        filter_architectural: bool = True,
    ) -> tuple[Optional[set[str]], set[str]]:
        ignored_arch: set[str] = set()
        if not hasattr(doc, "layers"):
            return None, ignored_arch
        active: set[str] = set()
        for layer in doc.layers:
            raw_lname = str(layer.dxf.name)
            lname = sanitize_utf8_text(raw_lname)
            if is_ignored_layer_name(lname, filter_architectural=filter_architectural):
                ignored_arch.add(lname)
                continue
            if not layer.is_on():
                continue
            if not include_frozen and layer.is_frozen():
                continue
            active.add(raw_lname)
            active.add(lname)
        return active, ignored_arch

    def _build_text_index(
        self,
        msp: Any,
        active_layers: Optional[set[str]],
        scale_to_m: float,
        region_poly: Optional[Polygon],
        style_fonts: dict[str, str],
        filter_architectural: bool,
    ) -> tuple[list[TextAnnotation], rtree_index.Index]:
        texts: list[TextAnnotation] = []
        idx = rtree_index.Index()

        for entity in msp.query("TEXT MTEXT"):
            raw_layer = str(entity.dxf.layer) if entity.dxf.hasattr("layer") else "0"
            layer_name = sanitize_utf8_text(raw_layer)
            if is_ignored_layer_name(layer_name, filter_architectural=filter_architectural):
                continue
            if active_layers is not None and raw_layer not in active_layers and layer_name not in active_layers:
                continue

            style_name = str(entity.dxf.style).lower() if entity.dxf.hasattr("style") else ""
            font_hint = style_fonts.get(style_name, style_name)

            raw_text = ""
            if isinstance(entity, MText):
                raw_text = entity.plain_text().strip()
                pt = entity.dxf.insert
            elif isinstance(entity, Text):
                raw_text = str(entity.dxf.text).strip()
                pt = entity.dxf.insert
            else:
                continue

            decoded = decode_vietnamese_cad_text(raw_text, font_hint).strip()
            if not decoded:
                continue

            x_m = float(pt.x) * scale_to_m
            y_m = float(pt.y) * scale_to_m

            if region_poly is not None and not region_poly.contains(Point(x_m, y_m)):
                continue

            item_id = len(texts)
            texts.append(
                TextAnnotation(text=decoded, x=x_m, y=y_m, layer=layer_name)
            )
            idx.insert(item_id, (x_m, y_m, x_m, y_m))

        return texts, idx

    def _find_nearest_text(
        self,
        x_m: float,
        y_m: float,
        texts: list[TextAnnotation],
        idx: rtree_index.Index,
        preferred_layer: Optional[str] = None,
    ) -> tuple[Optional[str], Optional[float]]:
        txt, dist, _ = self._find_nearest_text_detailed(
            x_m, y_m, texts, idx, preferred_layer=preferred_layer
        )
        return txt, dist

    def _find_nearest_text_detailed(
        self,
        x_m: float,
        y_m: float,
        texts: list[TextAnnotation],
        idx: rtree_index.Index,
        preferred_layer: Optional[str] = None,
    ) -> tuple[Optional[str], Optional[float], bool]:
        if not texts:
            return None, None, False

        r = self.max_text_search_radius_m
        candidate_ids = list(idx.intersection((x_m - r, y_m - r, x_m + r, y_m + r)))
        if not candidate_ids:
            return None, None, False

        same_layer_text: Optional[str] = None
        same_layer_dist = math.inf
        any_layer_text: Optional[str] = None
        any_layer_dist = math.inf

        for cid in candidate_ids:
            t = texts[cid]
            dist = math.hypot(t.x - x_m, t.y - y_m)
            if dist > r:
                continue
            if preferred_layer is not None and t.layer == preferred_layer and dist < same_layer_dist:
                same_layer_dist = dist
                same_layer_text = t.text
            if dist < any_layer_dist:
                any_layer_dist = dist
                any_layer_text = t.text

        if same_layer_text is not None:
            return same_layer_text, round(same_layer_dist, 3), True
        if any_layer_text is not None:
            return any_layer_text, round(any_layer_dist, 3), False
        return None, None, False

    @staticmethod
    def _is_xref_insert(doc: ezdxf.document.Drawing, insert_entity: Insert) -> bool:
        try:
            blk = doc.blocks.get(insert_entity.dxf.name)
            if blk is not None and getattr(blk, "is_xref", False):
                return True
        except Exception:
            pass
        return False

    def _resolve_block_name(self, insert_entity: Insert) -> str:
        """Resolve effective block name, handling anonymous dynamic blocks (*U...) if present."""
        name = sanitize_utf8_text(str(insert_entity.dxf.name))
        if name.startswith("*U"):
            try:
                blk = insert_entity.block()
                if blk and hasattr(blk, "name") and not blk.name.startswith("*U"):
                    return sanitize_utf8_text(str(blk.name))
            except Exception:
                pass
        return name

    def _extract_insert_attribs(
        self, insert_entity: Insert, style_fonts: Optional[dict[str, str]] = None
    ) -> dict[str, str]:
        attribs: dict[str, str] = {}
        fonts = style_fonts or {}
        try:
            for attrib in insert_entity.attribs:
                tag = str(attrib.dxf.tag).strip()
                style_name = str(attrib.dxf.style).lower() if attrib.dxf.hasattr("style") else ""
                font_hint = fonts.get(style_name, style_name)
                val = decode_vietnamese_cad_text(str(attrib.dxf.text).strip(), font_hint).strip()
                if tag and val:
                    attribs[tag] = val
        except Exception:
            pass
        return attribs

    @staticmethod
    def _summarize_attribs(attribs: dict[str, str]) -> Optional[str]:
        """Build a clean semantic string from block ATTRIB tags, prioritizing technical specs."""
        if not attribs:
            return None
        ignored_tags = {"NO", "STT", "SEQ", "REV", "DATE"}
        meaningful = [
            f"{k}:{v}" if len(attribs) > 1 else v
            for k, v in attribs.items()
            if k.upper() not in ignored_tags and any(ch.isalnum() for ch in v)
        ]
        if not meaningful:
            return None
        return " | ".join(meaningful[:4])

    def _entity_to_linestring_m(
        self,
        entity: DXFEntity,
        scale_to_m: float,
        flattening_raw: float,
    ) -> Optional[LineString]:
        try:
            dxftype = entity.dxftype()
            if dxftype == "LINE":
                s = entity.dxf.start
                e = entity.dxf.end
                return LineString(
                    [(float(s.x) * scale_to_m, float(s.y) * scale_to_m),
                     (float(e.x) * scale_to_m, float(e.y) * scale_to_m)]
                )

            path = make_path(entity)
            pts = [
                (float(v.x) * scale_to_m, float(v.y) * scale_to_m)
                for v in path.flattening(distance=flattening_raw)
            ]
            if len(pts) < 2:
                return None
            return LineString(pts)
        except Exception as exc:
            logger.debug("Failed converting entity %s to LineString: %s", entity.dxftype(), exc)
            return None

    @staticmethod
    def _most_common_text(texts: list[str]) -> Optional[str]:
        if not texts:
            return None
        counts: dict[str, int] = defaultdict(int)
        for t in texts:
            counts[t] += 1
        return max(counts.items(), key=lambda kv: kv[1])[0]
