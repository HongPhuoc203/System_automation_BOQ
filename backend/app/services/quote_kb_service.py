from __future__ import annotations

import json
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

import litellm
from openpyxl import load_workbook
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.embeddings import generate_embeddings
from app.db.models import (
    HistoricalQuote,
    HistoricalQuoteItem,
    HistoricalQuoteStatus,
    QuoteIngestStatus,
    QuoteType,
)
from app.db.session import SyncSessionLocal

logger = logging.getLogger(__name__)

OUTDATED_THRESHOLD_DAYS = 180

SUMMARY_ROW_PREFIXES = (
    "tổng cộng",
    "tong cong",
    "tổng",
    "cộng",
    "vat",
    "thuế",
    "total",
    "subtotal",
    "grand total",
)


class ExcelColumnMapping(BaseModel):
    """Strict Pydantic Structured Output for LLM column detection on Excel quote sheets."""

    is_quote_sheet: bool = Field(
        description="True if the sheet contains an M&E quotation/BOQ table with items and prices."
    )
    header_row_index: int = Field(
        ge=1,
        le=25,
        description="1-based row index of the bottom-most column header row within the first 25 rows.",
    )
    system_type_col: Optional[int] = Field(
        default=None, description="0-based column index for M&E system category, if dedicated."
    )
    norm_code_col: Optional[int] = Field(
        default=None,
        description="0-based column index for state norm code (Mã hiệu / Mã định mức), used when quote_type=STATE.",
    )
    item_name_col: Optional[int] = Field(
        default=None, description="0-based column index for item description / name."
    )
    specification_col: Optional[int] = Field(
        default=None, description="0-based column index for technical specification / model."
    )
    brand_origin_col: Optional[int] = Field(
        default=None, description="0-based column index for brand / manufacturer / origin."
    )
    unit_col: Optional[int] = Field(
        default=None, description="0-based column index for unit of measurement (ĐVT)."
    )
    material_unit_price_col: Optional[int] = Field(
        default=None, description="0-based column index for material unit price (ĐG VL / ĐG Vật tư)."
    )
    labor_unit_price_col: Optional[int] = Field(
        default=None, description="0-based column index for labor unit price (ĐG NC / ĐG Nhân công)."
    )
    machine_unit_price_col: Optional[int] = Field(
        default=None,
        description="0-based column index for machine unit price (ĐG Máy), used when quote_type=STATE.",
    )


class HistoricalQuoteMetadata(BaseModel):
    project_name: str
    province_code: str = settings.DEFAULT_PROVINCE_CODE
    quote_date: date
    status: HistoricalQuoteStatus = HistoricalQuoteStatus.REFERENCE
    quote_type: QuoteType = QuoteType.PRIVATE
    file_path: str


class QuoteKbService:
    """
    Historical Quote Knowledge Base service supporting both STATE and PRIVATE quote forms:
      - Ingest heterogeneous Excel quote files using quote_type-aware LLM Structured Output
        column detection + batch embeddings + TSVECTOR full-text indexing.
      - Hybrid Search (pgvector cosine similarity + PostgreSQL full-text search) with
        optional quote_type filter and outdated flag (> 180 days).
    """

    def ingest_historical_excel(
        self,
        file_path: str | Path,
        quote_type: QuoteType | str,
        metadata: HistoricalQuoteMetadata | dict[str, Any],
        db: Optional[Session] = None,
        quote_id: Optional[UUID] = None,
    ) -> HistoricalQuote:
        """
        Parse an Excel quotation workbook according to quote_type (STATE vs PRIVATE),
        detect column indices from the first 10 rows using LLM Structured Output,
        embed item descriptions, and bulk-persist HistoricalQuoteItem rows.
        """
        resolved_type = (
            quote_type if isinstance(quote_type, QuoteType) else QuoteType(str(quote_type))
        )
        meta_dict = (
            metadata.model_dump() if isinstance(metadata, HistoricalQuoteMetadata) else dict(metadata)
        )
        meta_dict["quote_type"] = resolved_type
        meta = HistoricalQuoteMetadata.model_validate(meta_dict)

        own_session = db is None
        session = db or SyncSessionLocal()
        try:
            if quote_id is not None:
                quote = session.get(HistoricalQuote, quote_id)
                if quote is None:
                    raise ValueError(f"HistoricalQuote {quote_id} not found.")
                quote.quote_type = resolved_type
            else:
                quote = HistoricalQuote(
                    project_name=meta.project_name,
                    province_code=meta.province_code,
                    quote_date=meta.quote_date,
                    status=meta.status,
                    quote_type=resolved_type,
                    file_path=meta.file_path,
                    ingest_status=QuoteIngestStatus.PROCESSING,
                )
                session.add(quote)
                session.flush()

            quote.ingest_status = QuoteIngestStatus.PROCESSING
            session.commit()

            parsed_rows = self._parse_excel_workbook(Path(file_path), quote_type=resolved_type)
            if not parsed_rows:
                quote.ingest_status = QuoteIngestStatus.COMPLETED
                session.commit()
                return quote

            embed_inputs = [
                self._build_embedding_text(
                    r["norm_code"], r["item_name"], r["specification"], r["brand_origin"]
                )
                for r in parsed_rows
            ]
            embeddings = self._generate_embeddings_batched(embed_inputs)

            items_to_insert: list[HistoricalQuoteItem] = []
            for idx, row in enumerate(parsed_rows):
                search_text = " ".join(
                    p
                    for p in (
                        row["norm_code"],
                        row["system_type"],
                        row["item_name"],
                        row["specification"],
                        row["brand_origin"],
                        row["unit"],
                    )
                    if p
                ).strip()

                items_to_insert.append(
                    HistoricalQuoteItem(
                        quote_id=quote.id,
                        system_type=row["system_type"],
                        norm_code=row["norm_code"],
                        item_name=row["item_name"],
                        specification=row["specification"],
                        brand_origin=row["brand_origin"],
                        unit=row["unit"],
                        material_unit_price=row["material_unit_price"],
                        labor_unit_price=row["labor_unit_price"],
                        machine_unit_price=row["machine_unit_price"],
                        search_text=search_text,
                        search_vector=func.to_tsvector("simple", search_text),
                        embedding=embeddings[idx] if embeddings is not None else None,
                        raw_row_json=row["raw_row_json"],
                    )
                )

            session.add_all(items_to_insert)
            quote.ingest_status = QuoteIngestStatus.COMPLETED
            quote.error_message = None
            session.commit()
            session.refresh(quote)
            return quote
        except Exception as exc:
            session.rollback()
            if quote_id is not None:
                failed_quote = session.get(HistoricalQuote, quote_id)
                if failed_quote is not None:
                    failed_quote.ingest_status = QuoteIngestStatus.FAILED
                    failed_quote.error_message = str(exc)
                    session.commit()
            raise
        finally:
            if own_session:
                session.close()

    def search_similar_items(
        self,
        query_text: str,
        quote_type: Optional[QuoteType] = None,
        top_k: int = 5,
        unit: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> list[dict[str, Any]]:
        """
        Hybrid Search (pgvector cosine similarity + PostgreSQL full-text search)
        over HistoricalQuoteItem joined with HistoricalQuote.
        Filter by `quote_type` when specified; pass `quote_type=None` to search across
        both STATE and PRIVATE historical quotes.
        """
        clean_query = query_text.strip()
        if not clean_query:
            return []

        own_session = db is None
        session = db or SyncSessionLocal()
        try:
            filters = []
            if quote_type is not None:
                filters.append(HistoricalQuote.quote_type == quote_type)
            if unit and unit.strip():
                filters.append(func.lower(HistoricalQuoteItem.unit) == unit.strip().lower())

            candidate_limit = max(top_k * 4, 20)
            today = date.today()

            # 1. Vector similarity candidates
            vec_scores: dict[UUID, float] = {}
            rows_by_id: dict[UUID, tuple[HistoricalQuoteItem, HistoricalQuote]] = {}

            query_embs = self._generate_embeddings_batched([clean_query])
            query_emb = query_embs[0] if query_embs else None

            if query_emb is not None:
                dist_expr = HistoricalQuoteItem.embedding.cosine_distance(query_emb)
                vec_stmt = (
                    select(HistoricalQuoteItem, HistoricalQuote, (1.0 - dist_expr).label("cos_sim"))
                    .join(HistoricalQuote, HistoricalQuoteItem.quote_id == HistoricalQuote.id)
                    .where(and_(HistoricalQuoteItem.embedding.is_not(None), *filters))
                    .order_by(dist_expr.asc())
                    .limit(candidate_limit)
                )
                for item, quote, cos_sim in session.execute(vec_stmt).all():
                    rows_by_id[item.id] = (item, quote)
                    vec_scores[item.id] = max(0.0, min(1.0, float(cos_sim or 0.0)))

            # 2. Full-text search candidates
            fts_scores: dict[UUID, float] = {}
            ts_query = func.plainto_tsquery("simple", clean_query)
            fts_rank_expr = func.ts_rank_cd(HistoricalQuoteItem.search_vector, ts_query)
            fts_stmt = (
                select(HistoricalQuoteItem, HistoricalQuote, fts_rank_expr.label("fts_rank"))
                .join(HistoricalQuote, HistoricalQuoteItem.quote_id == HistoricalQuote.id)
                .where(and_(HistoricalQuoteItem.search_vector.op("@@")(ts_query), *filters))
                .order_by(fts_rank_expr.desc())
                .limit(candidate_limit)
            )
            for item, quote, fts_rank in session.execute(fts_stmt).all():
                rows_by_id[item.id] = (item, quote)
                raw_rank = float(fts_rank or 0.0)
                fts_scores[item.id] = raw_rank / (raw_rank + 1.0) if raw_rank > 0 else 0.0

            # 3. Token ILIKE fallback when vector & FTS return no candidates
            if not rows_by_id:
                tokens = [t for t in re.split(r"[\s,;/\-_]+", clean_query) if len(t) >= 2]
                if tokens:
                    ilike_clauses = [
                        HistoricalQuoteItem.search_text.ilike(f"%{tok}%") for tok in tokens[:6]
                    ]
                    fb_stmt = (
                        select(HistoricalQuoteItem, HistoricalQuote)
                        .join(HistoricalQuote, HistoricalQuoteItem.quote_id == HistoricalQuote.id)
                        .where(and_(or_(*ilike_clauses), *filters))
                        .limit(candidate_limit)
                    )
                    for item, quote in session.execute(fb_stmt).all():
                        rows_by_id[item.id] = (item, quote)
                        haystack = item.search_text.lower()
                        matched = sum(1 for tok in tokens if tok.lower() in haystack)
                        fts_scores[item.id] = matched / len(tokens)

            if not rows_by_id:
                return []

            # 4. Combine Hybrid scores
            results: list[dict[str, Any]] = []
            for item_id, (item, quote) in rows_by_id.items():
                v_score = vec_scores.get(item_id)
                f_score = fts_scores.get(item_id, 0.0)
                hybrid_score = (0.75 * v_score + 0.25 * f_score) if v_score is not None else f_score

                age_days = (today - quote.quote_date).days
                results.append(
                    {
                        "id": item.id,
                        "quote_id": quote.id,
                        "project_name": quote.project_name,
                        "province_code": quote.province_code,
                        "quote_date": quote.quote_date,
                        "quote_status": quote.status.value,
                        "quote_type": quote.quote_type.value,
                        "is_outdated": age_days > OUTDATED_THRESHOLD_DAYS,
                        "similarity_score": round(hybrid_score, 4),
                        "system_type": item.system_type,
                        "norm_code": item.norm_code,
                        "item_name": item.item_name,
                        "specification": item.specification,
                        "brand_origin": item.brand_origin,
                        "unit": item.unit,
                        "material_unit_price": item.material_unit_price,
                        "labor_unit_price": item.labor_unit_price,
                        "machine_unit_price": item.machine_unit_price,
                    }
                )

            results.sort(key=lambda r: r["similarity_score"], reverse=True)
            return results[:top_k]
        finally:
            if own_session:
                session.close()

    def _parse_excel_workbook(
        self, file_path: Path, quote_type: QuoteType = QuoteType.PRIVATE
    ) -> list[dict[str, Any]]:
        if not file_path.exists():
            raise FileNotFoundError(f"Excel file not found: {file_path}")

        sheets_data = self._load_workbook_sheets(file_path)
        extracted: list[dict[str, Any]] = []

        for sheet_name, all_rows, merged_ranges in sheets_data:
            if not all_rows:
                continue

            preview_rows = self._propagate_merged_preview(all_rows[:25], merged_ranges)
            col_map = self._detect_columns_with_llm(sheet_name, preview_rows, quote_type)
            if not self._is_valid_column_mapping(col_map):
                col_map = self._heuristic_detect_columns(preview_rows, quote_type)

            if not self._is_valid_column_mapping(col_map):
                logger.info("Skipping non-quote sheet '%s'", sheet_name)
                continue

            assert col_map is not None
            header_idx_0 = max(0, col_map.header_row_index - 1)
            # If the row right below header_idx_0 is a sub-header row (e.g. VT/NC/T), advance start
            if header_idx_0 + 1 < len(preview_rows) and self._looks_like_subheader_row(
                preview_rows[header_idx_0 + 1]
            ):
                header_idx_0 += 1

            header_row = preview_rows[header_idx_0] if header_idx_0 < len(preview_rows) else ()
            col_headers = [
                re.sub(r"\s+", " ", str(c)).strip() if c is not None and str(c).strip() else f"col_{i}"
                for i, c in enumerate(header_row[:20])
            ]

            current_system = sheet_name.strip()
            for r_idx in range(header_idx_0 + 1, len(all_rows)):
                row = all_rows[r_idx]
                if not row or all(cell is None or str(cell).strip() == "" for cell in row[:20]):
                    continue

                if self._is_summary_row(row):
                    continue

                item_name = self._get_str_cell(row, col_map.item_name_col)
                if not item_name:
                    continue

                lower_name = item_name.lower()
                if any(lower_name.startswith(prefix) for prefix in SUMMARY_ROW_PREFIXES):
                    continue

                if re.fullmatch(r"\d+(\.\d+)?", item_name):
                    continue

                norm_code = self._get_str_cell(row, col_map.norm_code_col)
                unit = self._get_str_cell(row, col_map.unit_col)
                mat_price = self._parse_decimal(row, col_map.material_unit_price_col)
                lab_price = self._parse_decimal(row, col_map.labor_unit_price_col)
                mac_price = self._parse_decimal(row, col_map.machine_unit_price_col)
                spec = self._get_str_cell(row, col_map.specification_col)
                brand = self._get_str_cell(row, col_map.brand_origin_col)
                explicit_sys = self._get_str_cell(row, col_map.system_type_col)

                # Detect section header rows (e.g., "I. HỆ THỐNG CHIẾU SÁNG", "III. ỐNG GAS")
                if mat_price == 0 and lab_price == 0 and mac_price == 0:
                    if not unit and not norm_code and len(item_name) <= 120:
                        current_system = item_name
                    # Skip unpriced sub-components (e.g. panel BOM items rolled up into parent)
                    continue

                raw_json: dict[str, Any] = {
                    "_sheet": sheet_name.strip(),
                    "_row": r_idx + 1,
                    "_quote_type": quote_type.value,
                }
                for c_i, val in enumerate(row[:20]):
                    key = col_headers[c_i] if c_i < len(col_headers) else f"col_{c_i}"
                    if val is not None and str(val).strip() != "":
                        raw_json[key] = (
                            val.isoformat()
                            if hasattr(val, "isoformat")
                            else (float(val) if isinstance(val, Decimal) else val)
                        )

                extracted.append(
                    {
                        "system_type": explicit_sys or current_system,
                        "norm_code": norm_code,
                        "item_name": item_name,
                        "specification": spec,
                        "brand_origin": brand,
                        "unit": unit,
                        "material_unit_price": mat_price,
                        "labor_unit_price": lab_price,
                        "machine_unit_price": mac_price,
                        "raw_row_json": raw_json,
                    }
                )

        return extracted

    @staticmethod
    def _load_workbook_sheets(
        file_path: Path,
    ) -> list[tuple[str, list[tuple[Any, ...]], list[tuple[int, int, int, int]]]]:
        """
        Load sheets from .xlsx/.xlsm (openpyxl) or legacy .xls (xlrd).
        Returns list of (sheet_name, rows, merged_ranges_0based[(r1, r2_excl, c1, c2_excl)]).
        """
        ext = file_path.suffix.lower()
        sheets: list[tuple[str, list[tuple[Any, ...]], list[tuple[int, int, int, int]]]] = []

        if ext == ".xls":
            import xlrd

            wb = xlrd.open_workbook(str(file_path), formatting_info=False)
            for sheet in wb.sheets():
                max_c = min(sheet.ncols, 30)
                rows = [
                    tuple(sheet.cell_value(r, c) for c in range(max_c))
                    for r in range(sheet.nrows)
                ]
                merged = [
                    (r1, r2, c1, min(c2, max_c))
                    for (r1, r2, c1, c2) in getattr(sheet, "merged_cells", [])
                    if c1 < max_c
                ]
                sheets.append((sheet.name, rows, merged))
            return sheets

        wb = load_workbook(filename=str(file_path), data_only=True, read_only=False)
        try:
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                max_c = min(ws.max_column or 0, 30)
                if max_c == 0 or (ws.max_row or 0) == 0:
                    continue
                rows = list(ws.iter_rows(min_col=1, max_col=max_c, values_only=True))
                merged = [
                    (rng.min_row - 1, rng.max_row, rng.min_col - 1, min(rng.max_col, max_c))
                    for rng in ws.merged_cells.ranges
                    if rng.min_col - 1 < max_c
                ]
                sheets.append((sheet_name, rows, merged))
        finally:
            wb.close()
        return sheets

    @staticmethod
    def _propagate_merged_preview(
        preview_rows: list[tuple[Any, ...]],
        merged_ranges: list[tuple[int, int, int, int]],
    ) -> list[tuple[Any, ...]]:
        """Fill merged cells horizontally/vertically in preview rows so multi-row headers are visible."""
        if not preview_rows or not merged_ranges:
            return preview_rows
        grid = [list(r) for r in preview_rows]
        max_r = len(grid)
        for r1, r2, c1, c2 in merged_ranges:
            if r1 >= max_r or c1 >= len(grid[r1]):
                continue
            anchor_val = grid[r1][c1]
            if anchor_val is None or str(anchor_val).strip() == "":
                continue
            for rr in range(r1, min(r2, max_r)):
                for cc in range(c1, min(c2, len(grid[rr]))):
                    if grid[rr][cc] is None or str(grid[rr][cc]).strip() == "":
                        grid[rr][cc] = anchor_val
        return [tuple(r) for r in grid]

    @staticmethod
    def _is_valid_column_mapping(col_map: Optional[ExcelColumnMapping]) -> bool:
        if col_map is None or not col_map.is_quote_sheet or col_map.item_name_col is None:
            return False
        return any(
            c is not None
            for c in (
                col_map.material_unit_price_col,
                col_map.labor_unit_price_col,
                col_map.machine_unit_price_col,
            )
        )

    @staticmethod
    def _looks_like_subheader_row(row: tuple[Any, ...]) -> bool:
        tokens = [
            re.sub(r"\s+", " ", str(c)).strip().lower()
            for c in row[:20]
            if c is not None and str(c).strip() != ""
        ]
        if not tokens:
            return False
        sub_kw = {
            "vật tư", "vat tu", "vt", "vật liệu", "vl",
            "nhân công", "nhan cong", "nc",
            "máy", "ca máy", "tổng", "tong", "t", "thiết bị", "tb",
        }
        hits = sum(
            1
            for tok in tokens
            if tok in sub_kw or any(k in tok for k in ("vật tư", "nhân công", "đơn giá"))
        )
        return hits >= 2

    @staticmethod
    def _is_summary_row(row: tuple[Any, ...]) -> bool:
        for cell in row[:3]:
            if cell is None:
                continue
            low = re.sub(r"\s+", " ", str(cell)).strip().lower()
            if not low:
                continue
            if any(low.startswith(prefix) for prefix in SUMMARY_ROW_PREFIXES):
                return True
        return False

    def _detect_columns_with_llm(
        self,
        sheet_name: str,
        preview_rows: list[tuple[Any, ...]],
        quote_type: QuoteType,
    ) -> Optional[ExcelColumnMapping]:
        formatted_rows = []
        for row_num, row in enumerate(preview_rows, start=1):
            indexed_cells = {
                str(col_idx): str(val).strip()
                for col_idx, val in enumerate(row[:20])
                if val is not None and str(val).strip() != ""
            }
            if indexed_cells:
                formatted_rows.append({"row_index_1based": row_num, "cells_0based": indexed_cells})

        if not formatted_rows:
            return None

        if quote_type == QuoteType.STATE:
            mode_guidance = (
                "File đầu vào thuộc loại DỰ ÁN NHÀ NƯỚC (`STATE`). "
                "Hãy ưu tiên tìm chính xác các cột: `Mã hiệu` / `Mã định mức` (`norm_code_col`), "
                "`Tên công việc` (`item_name_col`), `ĐVT` (`unit_col`), "
                "`ĐG VL` / `Đơn giá vật liệu` (`material_unit_price_col`), "
                "`ĐG NC` / `Đơn giá nhân công` (`labor_unit_price_col`), "
                "và `ĐG Máy` / `Đơn giá ca máy` (`machine_unit_price_col`)."
            )
        else:
            mode_guidance = (
                "File đầu vào thuộc loại DỰ ÁN TƯ NHÂN (`PRIVATE`). "
                "Hãy ưu tiên tìm chính xác các cột: `Tên hạng mục` / `Mô tả` (`item_name_col`), "
                "`Thông số kỹ thuật` / `Quy cách` (`specification_col`), "
                "`Hãng / Xuất xứ` (`brand_origin_col`), `ĐVT` (`unit_col`), "
                "`ĐG Vật tư` (`material_unit_price_col`), `ĐG Nhân công` (`labor_unit_price_col`). "
                "Nếu bảng chỉ có 1 cột đơn giá chung thì ánh xạ vào `material_unit_price_col`."
            )

        system_prompt = (
            "Bạn là chuyên gia đọc bảng dự toán/báo giá cơ điện M&E Excel tại Việt Nam. "
            f"{mode_guidance} "
            "Từ các dòng đầu tiên của sheet (có thể có tiêu đề gộp 2 dòng như 'Đơn giá' ở dòng trên và "
            "'Vật tư / Nhân công / Tổng' hoặc 'VT / NC / T' ở dòng dưới), hãy xác định xem đây có phải sheet "
            "báo giá chi tiết không (bỏ qua sheet tổng hợp không có cột đơn giá), "
            "dòng tiêu đề cuối cùng trước dòng dữ liệu (1-based `header_row_index`) và chỉ số cột (0-based) tương ứng. "
            "Không tự bịa chỉ số ngoài các cột có trong dữ liệu."
        )
        user_prompt = json.dumps(
            {
                "sheet_name": sheet_name,
                "quote_type": quote_type.value,
                "preview_rows": formatted_rows,
            },
            ensure_ascii=False,
        )

        try:
            resp = litellm.completion(
                model=settings.LITELLM_CHAT_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format=ExcelColumnMapping,
                temperature=0.0,
            )
            return ExcelColumnMapping.model_validate_json(resp.choices[0].message.content)
        except Exception as exc:
            logger.info("LLM column detection unavailable (%s); falling back to heuristic.", exc)
            return None

    @staticmethod
    def _heuristic_detect_columns(
        preview_rows: list[tuple[Any, ...]],
        quote_type: QuoteType = QuoteType.PRIVATE,
    ) -> Optional[ExcelColumnMapping]:
        """
        Deterministic fallback header detector supporting both single-row and
        two-row merged headers (e.g. 'Đơn giá' over 'Vật tư | Nhân công | Tổng' or 'VT | NC | T').
        """
        best_row_idx: Optional[int] = None
        best_score = 0
        best_cols: dict[str, Optional[int]] = {}

        def _norm_cell(val: Any) -> str:
            if val is None:
                return ""
            return re.sub(r"\s+", " ", str(val)).strip().lower()

        def _score_row_pair(
            r_idx: int,
            top_row: tuple[Any, ...],
            sub_row: Optional[tuple[Any, ...]],
        ) -> tuple[int, int, dict[str, Optional[int]]]:
            cols: dict[str, Optional[int]] = {
                "system_type_col": None,
                "norm_code_col": None,
                "item_name_col": None,
                "specification_col": None,
                "brand_origin_col": None,
                "unit_col": None,
                "material_unit_price_col": None,
                "labor_unit_price_col": None,
                "machine_unit_price_col": None,
            }
            score = 0
            used_sub = False
            max_cols = max(len(top_row), len(sub_row) if sub_row else 0)

            for c_idx in range(min(max_cols, 20)):
                top_txt = _norm_cell(top_row[c_idx]) if c_idx < len(top_row) else ""
                sub_txt = _norm_cell(sub_row[c_idx]) if (sub_row and c_idx < len(sub_row)) else ""
                combined = f"{top_txt} {sub_txt}".strip() if sub_txt and sub_txt != top_txt else top_txt
                if not combined:
                    continue

                # Skip total/amount columns ("thành tiền", "giá trị trước thuế", "thuế vat")
                if any(k in combined for k in ("thành tiền", "thanh tien", "giá trị", "thuế vat", "vat")):
                    continue

                # Handle sub-header price splits under "đơn giá"
                if sub_txt and any(p in top_txt for p in ("đơn giá", "don gia", "đg", "unit price")):
                    if cols["material_unit_price_col"] is None and sub_txt in (
                        "vật tư", "vat tu", "vt", "vật liệu", "vl", "thiết bị", "tb", "material"
                    ):
                        cols["material_unit_price_col"] = c_idx
                        score += 3
                        used_sub = True
                        continue
                    if cols["labor_unit_price_col"] is None and sub_txt in (
                        "nhân công", "nhan cong", "nc", "lắp đặt", "labor"
                    ):
                        cols["labor_unit_price_col"] = c_idx
                        score += 3
                        used_sub = True
                        continue
                    if quote_type == QuoteType.STATE and cols["machine_unit_price_col"] is None and sub_txt in (
                        "máy", "ca máy", "máy tc", "m", "machine"
                    ):
                        cols["machine_unit_price_col"] = c_idx
                        score += 3
                        used_sub = True
                        continue
                    if sub_txt in ("tổng", "tong", "t", "cộng", "total"):
                        used_sub = True
                        continue

                if quote_type == QuoteType.STATE and cols["norm_code_col"] is None and any(
                    k in combined for k in ("mã hiệu", "mã định mức", "mã đm", "norm code")
                ):
                    cols["norm_code_col"] = c_idx
                    score += 3
                elif cols["item_name_col"] is None and any(
                    k in combined
                    for k in (
                        "tên vật tư",
                        "tên hạng mục",
                        "tên công việc",
                        "tên công tác",
                        "danh mục công tác",
                        "nội dung công việc",
                        "hạng mục",
                        "mô tả",
                        "nội dung",
                        "item name",
                        "description",
                    )
                ):
                    cols["item_name_col"] = c_idx
                    score += 3
                elif cols["brand_origin_col"] is None and any(
                    k in combined
                    for k in (
                        "chủng loại",
                        "xuất xứ",
                        "nhãn hiệu",
                        "hãng",
                        "brand",
                        "origin",
                        "manufacturer",
                        "mã hiệu",
                    )
                ):
                    cols["brand_origin_col"] = c_idx
                    score += 2
                elif cols["specification_col"] is None and any(
                    k in combined for k in ("quy cách", "thông số", "kỹ thuật", "specification", "spec", "model")
                ):
                    cols["specification_col"] = c_idx
                    score += 2
                elif cols["unit_col"] is None and any(k in combined for k in ("đvt", "đơn vị", "unit")):
                    cols["unit_col"] = c_idx
                    score += 2
                elif (
                    quote_type == QuoteType.STATE
                    and cols["machine_unit_price_col"] is None
                    and any(k in combined for k in ("đg máy", "đơn giá máy", "ca máy", "máy tc", "machine"))
                ):
                    cols["machine_unit_price_col"] = c_idx
                    score += 2
                elif cols["labor_unit_price_col"] is None and (
                    (
                        any(k in combined for k in ("đg nc", "đg nhân công", "nhân công", "lắp đặt", "labor"))
                        and any(p in combined for p in ("đg", "đơn giá", "giá", "price", "rate"))
                    )
                    or combined in ("đg nc", "nc", "nhân công")
                ):
                    cols["labor_unit_price_col"] = c_idx
                    score += 2
                elif cols["material_unit_price_col"] is None and (
                    (
                        any(k in combined for k in ("đg vl", "vật tư", "vật liệu", "thiết bị", "material"))
                        and any(p in combined for p in ("đg", "đơn giá", "giá", "price", "rate"))
                    )
                    or combined in ("đg vl", "vl", "vt", "vật tư", "đơn giá", "unit price", "đơn giá (vnđ)")
                ):
                    cols["material_unit_price_col"] = c_idx
                    score += 2
                elif cols["system_type_col"] is None and any(k in combined for k in ("hệ thống", "system")):
                    cols["system_type_col"] = c_idx
                    score += 1

            effective_header_row = r_idx + 1 if used_sub else r_idx
            return score, effective_header_row, cols

        for r_idx, row in enumerate(preview_rows, start=1):
            next_row = preview_rows[r_idx] if r_idx < len(preview_rows) else None
            sub_candidate = next_row if (next_row and QuoteKbService._looks_like_subheader_row(next_row)) else None
            score, eff_row, cols = _score_row_pair(r_idx, row, sub_candidate)

            has_price = any(
                cols[k] is not None
                for k in ("material_unit_price_col", "labor_unit_price_col", "machine_unit_price_col")
            )
            if score > best_score and cols["item_name_col"] is not None and has_price:
                best_score = score
                best_row_idx = eff_row
                best_cols = cols

        if best_row_idx is None or best_score < 5:
            return None

        return ExcelColumnMapping(
            is_quote_sheet=True,
            header_row_index=best_row_idx,
            **best_cols,
        )

    @staticmethod
    def _generate_embeddings_batched(
        texts: list[str], batch_size: int = 32
    ) -> Optional[list[list[float]]]:
        if not texts:
            return []
        try:
            return generate_embeddings(texts, batch_size=batch_size)
        except Exception as exc:
            logger.info("Embedding generation skipped (%s); FTS search remains active.", exc)
            return None

    @staticmethod
    def _build_embedding_text(
        norm_code: Optional[str],
        item_name: str,
        specification: Optional[str],
        brand_origin: Optional[str],
    ) -> str:
        raw = f"{norm_code or ''} {item_name} {specification or ''} {brand_origin or ''}"
        return re.sub(r"\s+", " ", raw).strip()

    @staticmethod
    def _get_str_cell(row: tuple[Any, ...], col_idx: Optional[int]) -> Optional[str]:
        if col_idx is None or col_idx < 0 or col_idx >= len(row):
            return None
        val = row[col_idx]
        if val is None:
            return None
        s = re.sub(r"\s+", " ", str(val)).strip()
        return s if s else None

    @staticmethod
    def _parse_decimal(row: tuple[Any, ...], col_idx: Optional[int]) -> Decimal:
        if col_idx is None or col_idx < 0 or col_idx >= len(row):
            return Decimal("0.00")
        val = row[col_idx]
        if val is None or isinstance(val, bool):
            return Decimal("0.00")
        if isinstance(val, (int, float, Decimal)):
            try:
                return Decimal(str(val)).quantize(Decimal("0.01"))
            except InvalidOperation:
                return Decimal("0.00")
        cleaned = re.sub(r"[^\d.\-]", "", str(val).replace(",", ""))
        if not cleaned or cleaned in {"-", "."}:
            return Decimal("0.00")
        try:
            return Decimal(cleaned).quantize(Decimal("0.01"))
        except InvalidOperation:
            return Decimal("0.00")


quote_kb_service = QuoteKbService()
