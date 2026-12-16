from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any, Literal, Optional
from uuid import UUID

import litellm
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.embeddings import embed_single_text
from app.services.units import is_compatible_cad_unit
from app.db.models import (
    EntityType,
    ExtractedEntity,
    MappingMemory,
    MappingSource,
    NormCatalog,
    SystemCategory,
)

logger = logging.getLogger(__name__)


class NormMatchDecision(BaseModel):
    """Strict Pydantic Structured Output enforced on LLM mapping responses."""

    system_category: Literal[
        "LIGHTING", "POWER_SOCKET", "ELECTRICAL_POWER", "HVAC", "PLUMBING", "UNKNOWN"
    ] = Field(
        description="Semantic M&E system classification for the CAD entity."
    )
    selected_norm_code: str = Field(
        description="Must be an exact norm_code from the provided candidate list, or 'UNMAPPED'."
    )
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(description="Brief Vietnamese technical rationale.")


class AiNormMapperService:
    """
    AI Semantic Classifier & Norm Matcher.
    Priority order:
      1) MappingMemory (human-approved mappings, project-scoped then global)
      2) Hybrid RAG over versioned NormCatalog (pgvector + PostgreSQL FTS)
      3) LiteLLM Structured Output constrained strictly to retrieved candidate norm_codes
         (falls back to UNMAPPED if no match or LLM unavailable).
    """

    def map_entity(
        self,
        db: Session,
        entity: ExtractedEntity,
        project_id: UUID,
        pricing_date: date,
        province_code: str,
    ) -> tuple[Optional[NormCatalog], str, MappingSource, SystemCategory, Optional[float], str]:
        # 1. Check MappingMemory first (never call LLM if already learned)
        memory = self._lookup_memory(db, project_id, entity)
        if memory is not None:
            norm = db.get(NormCatalog, memory.norm_id)
            if norm is not None and is_compatible_cad_unit(entity.entity_type, norm.unit):
                memory.hit_count += 1
                memory.last_used_at = datetime.now(timezone.utc)
                sys_cat = self._infer_system_category_heuristic(entity, norm.category)
                return (
                    norm,
                    norm.norm_code,
                    MappingSource.MEMORY,
                    sys_cat,
                    1.0,
                    f"Khớp từ MappingMemory (đã dùng {memory.hit_count} lần).",
                )

        # 2. Hybrid RAG search in versioned NormCatalog
        query_text = self._build_entity_query_text(entity)
        candidates = self._hybrid_search_norms(
            db=db,
            query_text=query_text,
            pricing_date=pricing_date,
            province_code=province_code,
            entity_type=entity.entity_type,
            limit=8,
        )

        if not candidates:
            sys_cat = self._infer_system_category_heuristic(entity, "")
            return (
                None,
                "UNMAPPED",
                MappingSource.UNMAPPED,
                sys_cat,
                0.0,
                "Không tìm thấy mã định mức còn hiệu lực và phù hợp đơn vị đo từ CAD.",
            )

        # 3. Call LLM with Pydantic Structured Output constrained to candidate codes
        decision = self._ask_llm_for_match(entity, candidates)
        candidate_map = {c.norm_code: c for c in candidates}

        if (
            decision is not None
            and decision.selected_norm_code != "UNMAPPED"
            and decision.selected_norm_code in candidate_map
        ):
            chosen = candidate_map[decision.selected_norm_code]
            return (
                chosen,
                chosen.norm_code,
                MappingSource.AI_RAG,
                SystemCategory(decision.system_category),
                decision.confidence,
                decision.reason,
            )

        sys_cat = (
            SystemCategory(decision.system_category)
            if decision is not None
            else self._infer_system_category_heuristic(entity, "")
        )
        reason = (
            decision.reason
            if decision is not None
            else "LLM không chọn được mã phù hợp từ danh sách ứng viên RAG -> UNMAPPED."
        )
        return None, "UNMAPPED", MappingSource.UNMAPPED, sys_cat, 0.0, reason

    def _lookup_memory(
        self, db: Session, project_id: UUID, entity: ExtractedEntity
    ) -> Optional[MappingMemory]:
        stmt = (
            select(MappingMemory)
            .where(
                and_(
                    or_(
                        MappingMemory.project_id == project_id,
                        MappingMemory.project_id.is_(None),
                    ),
                    MappingMemory.entity_type == entity.entity_type,
                    MappingMemory.cad_block_rule.is_(None),
                    MappingMemory.layer_name == entity.layer_name,
                    MappingMemory.block_name == entity.block_name,
                )
            )
            .order_by(
                MappingMemory.project_id.is_(None),  # project-specific first
                MappingMemory.hit_count.desc(),
            )
            .limit(1)
        )
        return db.execute(stmt).scalar_one_or_none()

    def _hybrid_search_norms(
        self,
        db: Session,
        query_text: str,
        pricing_date: date,
        province_code: str,
        entity_type: str,
        limit: int = 8,
    ) -> list[NormCatalog]:
        validity_filter = and_(
            NormCatalog.effective_from <= pricing_date,
            or_(
                NormCatalog.effective_to.is_(None),
                NormCatalog.effective_to >= pricing_date,
            ),
            or_(
                NormCatalog.province_code.is_(None),
                NormCatalog.province_code == province_code,
            ),
        )

        def compatible(stmt) -> list[NormCatalog]:
            candidates = db.execute(stmt.limit(limit * 4)).scalars()
            return [norm for norm in candidates if is_compatible_cad_unit(entity_type, norm.unit)][:limit]

        # Full-text search candidates
        fts_stmt = (
            select(NormCatalog)
            .where(
                and_(
                    validity_filter,
                    NormCatalog.search_vector.op("@@")(func.plainto_tsquery("simple", query_text)),
                )
            )
        )
        fts_results = compatible(fts_stmt)

        # Vector similarity search if embedding model is configured & embeddings exist
        vec_results: list[NormCatalog] = []
        query_emb = self._embed_query(query_text)
        if query_emb is not None:
            vec_stmt = (
                select(NormCatalog)
                .where(and_(validity_filter, NormCatalog.embedding.is_not(None)))
                .order_by(NormCatalog.embedding.cosine_distance(query_emb))
            )
            vec_results = compatible(vec_stmt)

        # Merge via simple Reciprocal Rank Fusion (RRF)
        scores: dict[UUID, float] = {}
        by_id: dict[UUID, NormCatalog] = {}
        for rank, item in enumerate(vec_results, start=1):
            by_id[item.id] = item
            scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (60 + rank)
        for rank, item in enumerate(fts_results, start=1):
            by_id[item.id] = item
            scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (60 + rank)

        if not by_id:
            # Fallback ILIKE keyword scan on active norms
            tokens = [t for t in query_text.replace("_", " ").replace("-", " ").split() if len(t) >= 2]
            if tokens:
                ilike_clauses = [NormCatalog.search_text.ilike(f"%{tok}%") for tok in tokens[:5]]
                fallback_stmt = (
                    select(NormCatalog)
                    .where(and_(validity_filter, or_(*ilike_clauses)))
                )
                return compatible(fallback_stmt)
            return []

        ranked_ids = sorted(scores.keys(), key=lambda nid: scores[nid], reverse=True)
        return [by_id[nid] for nid in ranked_ids[:limit]]

    def _embed_query(self, text_value: str) -> Optional[list[float]]:
        return embed_single_text(text_value)

    def _ask_llm_for_match(
        self, entity: ExtractedEntity, candidates: list[NormCatalog]
    ) -> Optional[NormMatchDecision]:
        candidate_payload = [
            {
                "norm_code": c.norm_code,
                "name": c.name,
                "unit": c.unit,
                "appendix_ref": c.appendix_ref,
                "category": c.category,
            }
            for c in candidates
        ]
        allowed_codes = [c.norm_code for c in candidates] + ["UNMAPPED"]

        system_prompt = (
            "Bạn là kỹ sư dự toán cơ điện M&E Việt Nam (Thông tư 38/2026/TT-BXD). "
            "Nhiệm vụ: phân loại hệ thống (LIGHTING / POWER_SOCKET / ELECTRICAL_POWER / HVAC / PLUMBING / UNKNOWN) "
            "và chọn ĐÚNG 1 mã định mức từ danh sách `candidates` được cung cấp. "
            "TUYỆT ĐỐI KHÔNG tự bịa mã ngoài danh sách `candidates`, KHÔNG tính toán khối lượng. "
            "Nếu không có mã nào phù hợp chắc chắn, trả về selected_norm_code = 'UNMAPPED'."
        )
        user_prompt = json.dumps(
            {
                "entity": {
                    "entity_type": entity.entity_type.value,
                    "layer_name": entity.layer_name,
                    "block_name": entity.block_name,
                    "nearest_text": entity.nearest_text,
                    "attributes": entity.attributes,
                },
                "allowed_norm_codes": allowed_codes,
                "candidates": candidate_payload,
            },
            ensure_ascii=False,
        )

        try:
            response = litellm.completion(
                model=settings.LITELLM_CHAT_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format=NormMatchDecision,
                temperature=0.0,
            )
            raw_content = response.choices[0].message.content
            decision = NormMatchDecision.model_validate_json(raw_content)
            if decision.selected_norm_code not in allowed_codes:
                decision.selected_norm_code = "UNMAPPED"
            return decision
        except Exception as exc:
            logger.warning("LLM matching failed (%s); returning UNMAPPED.", exc)
            return None

    @staticmethod
    def _build_entity_query_text(entity: ExtractedEntity) -> str:
        parts = [
            entity.layer_name or "",
            entity.block_name or "",
            entity.nearest_text or "",
            " ".join(str(v) for v in (entity.attributes or {}).values()),
        ]
        return " ".join(p for p in parts if p).strip()

    @staticmethod
    def _infer_system_category_heuristic(
        entity: ExtractedEntity, norm_category: str
    ) -> SystemCategory:
        raw = f"{entity.layer_name} {entity.block_name or ''} {entity.nearest_text or ''} {norm_category}".lower()
        blob = raw.replace("_", " ").replace("-", " ")
        tokens = set(blob.split())

        if any(k in blob for k in ("light", "lamp", "chieu sang", "chiếu sáng", "switch", "cong tac", "công tắc", "pvc d16", "pvc d20")) or bool(tokens & {"den", "đèn", "led"}):
            return SystemCategory.LIGHTING
        if any(k in blob for k in ("socket", "power socket", "o cam", "ổ cắm", "plug", "receptacle", "pvc d25", "pvc d32")):
            return SystemCategory.POWER_SOCKET
        if any(k in blob for k in ("hvac", "vrf", "vrv", "fcu", "ahu", "cassette", "dieu hoa", "điều hòa", "ong gio", "ống gió", "ong dong", "ống đồng", "bo chia gas", "bộ chia gas", "duct", "diffuser", "grille", "outdoor")) or ("ac" in tokens):
            return SystemCategory.HVAC
        if any(k in blob for k in ("plumb", "water", "drain", "nuoc", "nước", "cap nuoc", "thoat nuoc", "ppr", "upvc")):
            return SystemCategory.PLUMBING
        if any(k in blob for k in ("mccb", "acb", "tu dien", "tủ điện", "cap nguon", "cấp nguồn", "xlpe", "cap dong luc", "cable tray", "mang cap", "máng cáp", "busway", "e line", "electric")) or ("panel" in tokens):
            return SystemCategory.ELECTRICAL_POWER
        return SystemCategory.UNKNOWN
