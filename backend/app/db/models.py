from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.db.base import Base
from app.services.cad_discipline import guess_discipline


class TimestampMixin:
    """Reusable created_at / updated_at columns."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class CadFileFormat(str, enum.Enum):
    DWG = "DWG"
    DXF = "DXF"


class DrawingStatus(str, enum.Enum):
    PENDING = "PENDING"
    CONVERTING = "CONVERTING"
    PARSING = "PARSING"
    PARSED = "PARSED"
    MAPPING = "MAPPING"
    MAPPED = "MAPPED"
    CALCULATED = "CALCULATED"
    FAILED = "FAILED"


class EntityType(str, enum.Enum):
    BLOCK = "BLOCK"
    POLYLINE = "POLYLINE"
    LINE = "LINE"
    ARC = "ARC"
    SPLINE = "SPLINE"


class SystemCategory(str, enum.Enum):
    LIGHTING = "LIGHTING"                  # Hệ chiếu sáng
    POWER_SOCKET = "POWER_SOCKET"          # Hệ ổ cắm
    ELECTRICAL_POWER = "ELECTRICAL_POWER"  # Điện động lực / Cáp / Tủ điện
    HVAC = "HVAC"                          # Điều hòa không khí & Thông gió
    PLUMBING = "PLUMBING"                  # Cấp thoát nước
    UNKNOWN = "UNKNOWN"


class ResourceType(str, enum.Enum):
    MATERIAL = "MATERIAL"  # Vật liệu (VL)
    LABOR = "LABOR"        # Nhân công (NC)
    MACHINE = "MACHINE"    # Ca máy thi công (M)


class MappingSource(str, enum.Enum):
    MEMORY = "MEMORY"            # Tra cứu từ MappingMemory đã duyệt
    AI_RAG = "AI_RAG"            # Ghép qua pgvector RAG + LLM Structured Output
    MANUAL = "MANUAL"            # Kỹ sư QS chọn/sửa thủ công
    HISTORICAL_KB = "HISTORICAL_KB"  # Copy từ Kho tri thức báo giá cũ
    UNMAPPED = "UNMAPPED"        # Không tìm thấy định mức phù hợp


class HistoricalQuoteStatus(str, enum.Enum):
    WON = "WON"              # Báo giá đã trúng thầu
    REFERENCE = "REFERENCE"  # Báo giá tham khảo


class QuoteIngestStatus(str, enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class QuoteType(str, enum.Enum):
    STATE = "STATE"      # Dự án Nhà nước (định mức & đơn giá tỉnh)
    PRIVATE = "PRIVATE"  # Dự án Tư nhân (giá thị trường & báo giá thương mại)


# ==============================================================================
# 1. Project
# ==============================================================================
class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    work_list: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSONB, nullable=True)
    cad_merged_route_layers: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    cad_repeat_decisions: Mapped[Optional[dict[str, str]]] = mapped_column(JSONB)
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Chế độ dự án mặc định: Nhà nước (STATE) hoặc Tư nhân (PRIVATE)
    quote_type: Mapped[QuoteType] = mapped_column(
        SAEnum(QuoteType, native_enum=False, length=16),
        nullable=False,
        default=QuoteType.STATE,
        index=True,
    )

    # Mã tỉnh/thành phố theo hành chính VN để tra đơn giá địa phương (VD: "79"=TP.HCM, "01"=Hà Nội)
    province_code: Mapped[str] = mapped_column(
        String(16), nullable=False, default=settings.DEFAULT_PROVINCE_CODE, index=True
    )
    # Ngày chốt áp dụng định mức & đơn giá cho dự án
    pricing_date: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=func.current_date()
    )

    # Thông số cao độ mặc định phục vụ tính chiều dài đứng (đơn vị: mét)
    default_ceiling_height_m: Mapped[Decimal] = mapped_column(
        Numeric(8, 3), nullable=False, default=Decimal("3.200")
    )
    default_switch_height_m: Mapped[Decimal] = mapped_column(
        Numeric(8, 3), nullable=False, default=Decimal("1.400")
    )
    default_socket_height_m: Mapped[Decimal] = mapped_column(
        Numeric(8, 3), nullable=False, default=Decimal("0.400")
    )
    default_panel_height_m: Mapped[Decimal] = mapped_column(
        Numeric(8, 3), nullable=False, default=Decimal("1.600")
    )

    drawings: Mapped[list["Drawing"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    mapping_memories: Mapped[list["MappingMemory"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


# ==============================================================================
# 2. Drawing
# ==============================================================================
class Drawing(TimestampMixin, Base):
    __tablename__ = "drawings"
    __table_args__ = (UniqueConstraint("project_id", "content_sha256", name="uq_drawings_project_content"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    floor_name: Mapped[str] = mapped_column(String(128), nullable=False, default="Tầng 1")
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[CadFileFormat] = mapped_column(
        SAEnum(CadFileFormat, native_enum=False, length=16), nullable=False
    )

    # Object storage (MinIO) keys
    raw_s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    dxf_s3_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    render_json_s3_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    excel_s3_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    # Pipeline status
    status: Mapped[DrawingStatus] = mapped_column(
        SAEnum(DrawingStatus, native_enum=False, length=32),
        nullable=False,
        default=DrawingStatus.PENDING,
        index=True,
    )
    celery_task_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # CAD unit metadata & manual elevation overrides
    insunits: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    units_confirmed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    discipline_override: Mapped[Optional[str]] = mapped_column(String(12))
    unit_scale_to_m: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.001000")
    )
    # Cấu hình cao độ riêng cho từng bản vẽ/tầng (nhập tay ở MVP Giai đoạn 1)
    # VD: {"ceiling_height_m": 3.4, "fixture_mounting_height_m": 2.9, "switch_height_m": 1.4, "socket_height_m": 0.4, "panel_height_m": 1.6}
    elevation_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    parse_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)

    @property
    def discipline(self) -> str:
        return self.discipline_override or guess_discipline(self.filename, self.parse_summary)

    @property
    def discipline_confirmed(self) -> bool:
        return self.discipline_override is not None

    project: Mapped["Project"] = relationship(back_populates="drawings")
    extracted_entities: Mapped[list["ExtractedEntity"]] = relationship(
        back_populates="drawing", cascade="all, delete-orphan"
    )
    boq_items: Mapped[list["BoqItem"]] = relationship(
        back_populates="drawing", cascade="all, delete-orphan"
    )


# ==============================================================================
# 3. ExtractedEntity (Raw geometric aggregation from ezdxf/shapely/rtree)
# ==============================================================================
class Sheet(Base):
    __tablename__ = "cad_sheets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    drawing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("drawings.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    caption: Mapped[str] = mapped_column(Text)
    bounds: Mapped[list[float]] = mapped_column(JSONB)
    frame_handles: Mapped[list[str]] = mapped_column(JSONB, default=list)
    type_guess: Mapped[str] = mapped_column(String(24))
    discipline_guess: Mapped[Optional[str]] = mapped_column(String(120))
    floor_guess: Mapped[Optional[str]] = mapped_column(String(120))
    workshop_guess: Mapped[Optional[str]] = mapped_column(String(120))
    scale_text: Mapped[Optional[str]] = mapped_column(String(80))
    scale_denominator: Mapped[Optional[int]] = mapped_column(Integer)
    floor_inferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    detail_scale_denominators: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    frame_corners: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    schedules: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    included: Mapped[bool] = mapped_column(Boolean)
    confirmed: Mapped[bool] = mapped_column(Boolean)


class ExtractedEntity(TimestampMixin, Base):
    __tablename__ = "extracted_entities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False, index=True
    )

    entity_type: Mapped[EntityType] = mapped_column(
        SAEnum(EntityType, native_enum=False, length=32), nullable=False, index=True
    )
    layer_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    block_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)

    # Nhãn ngữ nghĩa vùng/hệ thống được phân loại bởi AI hoặc rule
    system_category: Mapped[SystemCategory] = mapped_column(
        SAEnum(SystemCategory, native_enum=False, length=32),
        nullable=False,
        default=SystemCategory.UNKNOWN,
    )
    region_label: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    # Pure geometry metrics (tuyệt đối không để AI tính)
    quantity_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    length_m: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )

    # Nearest text found via R-tree spatial index
    nearest_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    nearest_text_distance_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Block ATTRIBs, sample handles, bounding boxes
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    geometry_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    drawing: Mapped["Drawing"] = relationship(back_populates="extracted_entities")
    boq_items: Mapped[list["BoqItem"]] = relationship(back_populates="extracted_entity")


# ==============================================================================
# 4. NormCatalog (Định mức nhà nước TT 38/2026/TT-BXD - Phụ lục III, IV, VII)
#    Versioned Data + pgvector + PostgreSQL Full-Text Search (Hybrid RAG)
# ==============================================================================
class NormCatalog(TimestampMixin, Base):
    __tablename__ = "norm_catalogs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    norm_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False)

    # Tham chiếu văn bản/phụ lục: VD "TT38/2026-TT-BXD-PL-III", "TT38/2026-TT-BXD-PL-IV", "TT38/2026-TT-BXD-PL-VII"
    appendix_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    work_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Định mức hao phí chuẩn trên 1 đơn vị tính định mức (JSONB)
    # material_norms: [{"code": "VT.001", "name": "...", "unit": "m", "qty": 1.02}]
    # labor_norms:    [{"code": "NC.3.5/7", "name": "Nhân công bậc 3,5/7", "unit": "công", "qty": 0.15}]
    # machine_norms:  [{"code": "M.001", "name": "...", "unit": "ca", "qty": 0.02}]
    material_norms: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    labor_norms: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    machine_norms: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )

    # Versioned Data: hiệu lực định mức & phạm vi tỉnh/thành (NULL = định mức chung toàn quốc)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    province_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # Hybrid search fields: Full-text (TSVECTOR) + Vector embedding (pgvector)
    search_text: Mapped[str] = mapped_column(Text, nullable=False)
    search_vector: Mapped[Optional[Any]] = mapped_column(TSVECTOR, nullable=True)
    embedding: Mapped[Optional[list[float]]] = mapped_column(
        Vector(settings.EMBEDDING_DIMENSION), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "norm_code",
            "effective_from",
            "province_code",
            name="uq_norm_code_effective_province",
        ),
        Index(
            "ix_norm_catalog_validity",
            "effective_from",
            "effective_to",
            "province_code",
        ),
        Index(
            "ix_norm_catalog_search_vector",
            "search_vector",
            postgresql_using="gin",
        ),
        Index(
            "ix_norm_catalog_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


# ==============================================================================
# 5. UnitPrice (Đơn giá vật liệu, nhân công, ca máy theo địa phương & phiên bản)
# ==============================================================================
class UnitPrice(TimestampMixin, Base):
    __tablename__ = "unit_prices"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    resource_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_type: Mapped[ResourceType] = mapped_column(
        SAEnum(ResourceType, native_enum=False, length=16), nullable=False, index=True
    )
    resource_name: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    # Versioned Data + Địa phương
    province_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    price_source: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "resource_code",
            "province_code",
            "effective_from",
            name="uq_unit_price_resource_province_effective",
        ),
        Index(
            "ix_unit_price_lookup",
            "resource_code",
            "province_code",
            "effective_from",
            "effective_to",
        ),
    )


# ==============================================================================
# 6. BoqItem (Kết quả bóc tách khối lượng & chi phí VL/NC/M)
# ==============================================================================
class BoqItem(TimestampMixin, Base):
    __tablename__ = "boq_items"
    __table_args__ = (UniqueConstraint(
        "drawing_id", "layer_name", "block_name", name="uq_boq_drawing_layer_block", postgresql_nulls_not_distinct=True,
    ),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    extracted_entity_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("extracted_entities.id", ondelete="SET NULL"), nullable=True
    )
    sheet_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("cad_sheets.id", ondelete="SET NULL"))
    sheet_breakdown: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    cad_schedule_reference: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    sheet_excluded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cad_rule_previous_description: Mapped[Optional[str]] = mapped_column(Text)

    system_category: Mapped[SystemCategory] = mapped_column(
        SAEnum(SystemCategory, native_enum=False, length=32),
        nullable=False,
        default=SystemCategory.UNKNOWN,
    )
    layer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    block_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    specification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    brand_origin: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Mapping tới NormCatalog hoặc HistoricalQuoteItem
    norm_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("norm_catalogs.id", ondelete="SET NULL"), nullable=True
    )
    norm_unit: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    norm_code: Mapped[str] = mapped_column(String(64), nullable=False, default="UNMAPPED", index=True)
    source_kb_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("historical_quote_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    mapping_source: Mapped[MappingSource] = mapped_column(
        SAEnum(MappingSource, native_enum=False, length=24),
        nullable=False,
        default=MappingSource.UNMAPPED,
    )
    ai_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ai_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Khối lượng thuần toán học/hình học (Python calculator tính)
    unit: Mapped[str] = mapped_column(String(64), nullable=False, default="cái")
    horizontal_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    vertical_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    total_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    calculation_formula: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    user_modified_quantity: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Đơn giá áp dụng (khi copy từ Historical KB hoặc nhập trực tiếp)
    material_unit_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    labor_unit_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    user_set_unit_price: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Nhóm Tư nhân: đơn giá thị trường & thương mại
    market_material_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    market_labor_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )

    # Nhóm Nhà nước: chi phí trực tiếp theo định mức & đơn giá tỉnh
    material_cost_state: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    labor_cost_state: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    machine_cost_state: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )

    # Chi phí tổng hợp đang active trên dòng BOQ (VND)
    material_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    labor_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    machine_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    total_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )

    # Chi tiết phân tích vật tư VL/NC/M để xuất Excel Sheet 1
    resource_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    # Phê duyệt của kỹ sư QS
    is_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    drawing: Mapped["Drawing"] = relationship(back_populates="boq_items")
    extracted_entity: Mapped[Optional["ExtractedEntity"]] = relationship(
        back_populates="boq_items"
    )
    norm: Mapped[Optional["NormCatalog"]] = relationship()
    source_kb_item: Mapped[Optional["HistoricalQuoteItem"]] = relationship()

    @property
    def unit_mapping_needs_review(self) -> bool:
        return self.norm_id is None and bool((self.resource_breakdown or {}).get("previous_unit_mapping"))

    @property
    def has_manual_quantity(self) -> bool:
        return bool(
            self.user_modified_quantity or (self.calculation_formula or "").startswith("Chỉnh tay")
            or (self.total_qty is not None and self.total_qty != self.horizontal_qty + self.vertical_qty
                and not (self.calculation_formula or "").startswith("Bảng thống kê: "))
        )


# ==============================================================================
class CadExportOverride(Base):
    __tablename__ = "cad_export_overrides"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    export_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    confirmed_by: Mapped[str] = mapped_column(String(128), nullable=False)
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CadQuantityAudit(Base):
    __tablename__ = "cad_quantity_audits"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    confirmed_by: Mapped[str] = mapped_column(String(128), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CadOutlineRule(Base):
    __tablename__ = "cad_outline_rules"
    __table_args__ = (UniqueConstraint("project_id", "target_kind", "name", name="uq_cad_outline_rule",
                                       postgresql_nulls_not_distinct=True),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    target_kind: Mapped[str] = mapped_column(String(8), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)


# 7. MappingMemory (Bộ nhớ ghép mã đã duyệt - ưu tiên tra trước khi gọi LLM)
# ==============================================================================
class MappingMemory(TimestampMixin, Base):
    __tablename__ = "mapping_memories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # NULL = dùng chung toàn hệ thống; có project_id = ưu tiên riêng cho dự án
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )

    entity_type: Mapped[EntityType] = mapped_column(
        SAEnum(EntityType, native_enum=False, length=32), nullable=False
    )
    layer_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    block_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    text_pattern: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    norm_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("norm_catalogs.id", ondelete="CASCADE"), nullable=True
    )
    cad_block_rule: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB(none_as_null=True))
    norm_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    project: Mapped[Optional["Project"]] = relationship(back_populates="mapping_memories")
    norm: Mapped["NormCatalog"] = relationship()

    __table_args__ = (
        Index("uq_mapping_memory_cad_block_rule", "project_id", "block_name", unique=True,
              postgresql_nulls_not_distinct=True, postgresql_where=cad_block_rule.is_not(None)),
        Index(
            "ix_mapping_memory_lookup",
            "project_id",
            "entity_type",
            "layer_name",
            "block_name",
        ),
    )


class WorkListMappingMemory(Base):
    """Confirmed Work List links have their own signature space within mapping memory."""

    __tablename__ = "work_list_mapping_memories"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    cad_signature: Mapped[str] = mapped_column(Text, index=True, nullable=False)
    line_signature: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False)
    project_evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    last_project: Mapped[str] = mapped_column(String(255), nullable=False)


# ==============================================================================
# 8. HistoricalQuote & HistoricalQuoteItem (Kho tri thức báo giá cũ)
# ==============================================================================
class HistoricalQuote(Base):
    __tablename__ = "historical_quotes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    province_code: Mapped[str] = mapped_column(
        String(16), nullable=False, default=settings.DEFAULT_PROVINCE_CODE, index=True
    )
    quote_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[HistoricalQuoteStatus] = mapped_column(
        SAEnum(HistoricalQuoteStatus, native_enum=False, length=24),
        nullable=False,
        default=HistoricalQuoteStatus.REFERENCE,
        index=True,
    )
    quote_type: Mapped[QuoteType] = mapped_column(
        SAEnum(QuoteType, native_enum=False, length=16),
        nullable=False,
        default=QuoteType.PRIVATE,
        index=True,
    )
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)  # MinIO S3 key

    ingest_status: Mapped[QuoteIngestStatus] = mapped_column(
        SAEnum(QuoteIngestStatus, native_enum=False, length=24),
        nullable=False,
        default=QuoteIngestStatus.PENDING,
        index=True,
    )
    celery_task_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    items: Mapped[list["HistoricalQuoteItem"]] = relationship(
        back_populates="quote", cascade="all, delete-orphan"
    )


class HistoricalQuoteItem(Base):
    __tablename__ = "historical_quote_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("historical_quotes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    system_type: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    norm_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    item_name: Mapped[str] = mapped_column(Text, nullable=False)
    specification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    brand_origin: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)

    material_unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    labor_unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )
    machine_unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0.00")
    )

    # Hybrid Search: Full-text (TSVECTOR) + pgvector cosine similarity
    search_text: Mapped[str] = mapped_column(Text, nullable=False)
    search_vector: Mapped[Optional[Any]] = mapped_column(TSVECTOR, nullable=True)
    embedding: Mapped[Optional[list[float]]] = mapped_column(
        Vector(settings.EMBEDDING_DIMENSION), nullable=True
    )
    raw_row_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    quote: Mapped["HistoricalQuote"] = relationship(back_populates="items")

    __table_args__ = (
        Index(
            "ix_historical_quote_items_search_vector",
            "search_vector",
            postgresql_using="gin",
        ),
        Index(
            "ix_historical_quote_items_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

