from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, computed_field, model_validator

from app.db.models import QuoteType
from app.services.cad_discipline import DrawingDiscipline
from app.services.cad_warnings import CadWarning
from app.services.units import norm_quantity_divisor


class ProjectCreate(BaseModel):
    code: str = Field(..., examples=["PRJ-2026-001"])
    name: str = Field(..., examples=["Tòa nhà Văn phòng Sunrise - Giai đoạn 1"])
    description: Optional[str] = None
    quote_type: QuoteType = Field(default=QuoteType.STATE, description="STATE (Nhà nước) | PRIVATE (Tư nhân)")
    province_code: str = Field(default="79", min_length=1, max_length=16, examples=["79"])
    pricing_date: Optional[date] = None
    default_ceiling_height_m: Decimal = Decimal("3.200")
    default_switch_height_m: Decimal = Decimal("1.400")
    default_socket_height_m: Decimal = Decimal("0.400")
    default_panel_height_m: Decimal = Decimal("1.600")


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    description: Optional[str]
    quote_type: str
    province_code: str
    pricing_date: date
    default_ceiling_height_m: Decimal
    default_switch_height_m: Decimal
    default_socket_height_m: Decimal
    default_panel_height_m: Decimal
    created_at: datetime


class ProjectModeUpdate(BaseModel):
    quote_type: QuoteType
    province_code: Optional[str] = Field(default=None, min_length=1, max_length=16)
    pricing_date: Optional[date] = None


class CommercialCharge(BaseModel):
    label: str = Field(min_length=1, max_length=140)
    kind: Literal["FIXED", "PERCENT"]
    value: Decimal = Field(ge=0, max_digits=16, decimal_places=4)


class CommercialQuoteOptions(BaseModel):
    sheets: list[str] = Field(min_length=1, max_length=30)
    vat_rate: Decimal = Field(default=Decimal("0.08"), ge=0, le=Decimal("0.5"))
    customer: str = Field(default="", max_length=255)
    validity: str = Field(default="", max_length=160)
    payment: str = Field(default="", max_length=500)
    charges: list[CommercialCharge] = Field(default_factory=list, max_length=20)


class ElevationConfigUpdate(BaseModel):
    ceiling_height_m: Decimal = Field(default=Decimal("3.200"), ge=0, le=20)
    fixture_mounting_height_m: Decimal = Field(default=Decimal("2.800"), ge=0, le=20)
    switch_height_m: Decimal = Field(default=Decimal("1.400"), ge=0, le=5)
    socket_height_m: Decimal = Field(default=Decimal("0.400"), ge=0, le=5)
    panel_height_m: Decimal = Field(default=Decimal("1.600"), ge=0, le=5)
    recalculate_immediately: bool = True


class DrawingStatusRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    floor_name: str
    filename: str
    file_format: str
    status: str
    celery_task_id: Optional[str]
    error_message: Optional[str]
    insunits: Optional[int]
    units_confirmed: Optional[int] = None
    discipline: DrawingDiscipline = "other"
    discipline_confirmed: bool = False
    unit_scale_to_m: Decimal
    elevation_config: dict[str, Any]
    parse_summary: dict[str, Any]
    warnings: list[CadWarning] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DrawingUnitsUpdate(BaseModel):
    units_confirmed: Literal[1, 2, 4, 5, 6]


class DrawingDisciplineUpdate(BaseModel):
    discipline: DrawingDiscipline | None


class ProjectRepeatReview(BaseModel):
    review_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    keep: UUID | Literal["keep_both"]
    confirmed_by: str = Field(min_length=1, max_length=128, pattern=r"\S")


class SheetEdit(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    label: str = Field(min_length=1, max_length=80)
    caption: str = Field(max_length=4000)
    bounds: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
    type_guess: Literal["plan", "detail", "schematic", "legend", "index", "unknown"]
    discipline_guess: str | None = Field(max_length=120)
    floor_guess: str | None = Field(max_length=120)
    workshop_guess: str | None = Field(max_length=120)
    scale_text: str | None = Field(max_length=80)
    included: bool
    confirmed: bool

    @model_validator(mode="after")
    def check_bounds(self):
        a, b, c, d = self.bounds
        if c <= a or d <= b:
            raise ValueError("Khung cần tọa độ tối đa lớn hơn tối thiểu.")
        return self


class SheetRead(SheetEdit):
    floor_inferred: bool = False
    scale_denominator: int | None = None
    detail_scale_denominators: list[int] = Field(default_factory=list)


class SheetConfirmation(BaseModel):
    sheet_id: UUID | None = None
    all_included: bool = False

    @model_validator(mode="after")
    def check_selection(self):
        if (self.sheet_id is not None) == self.all_included:
            raise ValueError("Chọn một tờ hoặc tất cả các tờ đang bóc tách.")
        return self


class CadBlockRuleEdit(BaseModel):
    block_name: str = Field(min_length=1, max_length=255)
    scope: Literal["project", "global"] = "project"
    action: Literal["default", "map", "ignore"] | None = None
    item_name: str | None = Field(default=None, max_length=250)
    device_class: Literal["switch", "socket", "tray", "lighting", "plumbing", "hvac", "electrical"] | None = None
    allowed_disciplines: list[DrawingDiscipline] | None = Field(default=None, max_length=4)
    deduplicate: bool = True

    @model_validator(mode="after")
    def check_item(self):
        if not self.block_name.strip():
            raise ValueError("Cần nhập tên block.")
        if self.action == "map" and not (self.item_name or "").strip():
            raise ValueError("Cần nhập tên hạng mục BOQ.")
        return self


class CadRouteRuleEdit(BaseModel):
    layer_name: str = Field(min_length=1, max_length=255)
    use_merged: bool
    confirmed_by: str = Field(min_length=1, max_length=128, pattern=r"\S")


class CadOutlineRuleRead(BaseModel):
    target_kind: Literal["block", "layer"]
    name: str = Field(min_length=1, max_length=255, pattern=r"\S")
    scope: Literal["project", "global"] = "project"
    enabled: bool


class CadOutlineRuleEdit(CadOutlineRuleRead):
    confirmed_by: str = Field(min_length=1, max_length=128, pattern=r"\S")


class CadScheduleSelection(BaseModel):
    table_id: UUID | None = None
    row_id: str | None = Field(default=None, min_length=1, max_length=1024)
    column: int | None = Field(default=None, ge=0)
    use_schedule: bool = False
    confirmed_by: str = Field(min_length=1, max_length=128, pattern=r"\S")

    @model_validator(mode="after")
    def check_selector(self):
        selection = (self.table_id, self.row_id, self.column)
        if any(value is None for value in selection) and (self.use_schedule or any(value is not None for value in selection)):
            raise ValueError("Chọn đủ bảng, dòng và cột hoặc bỏ liên kết.")
        return self


class BoqItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    drawing_id: UUID
    sheet_id: UUID | None = None
    sheet_breakdown: list[dict[str, Any]] | None = None
    schedule_comparison: dict[str, Any] | None = None
    system_category: str
    layer_name: str
    block_name: Optional[str]
    description: str
    specification: Optional[str] = None
    brand_origin: Optional[str] = None
    norm_code: str
    norm_unit: Optional[str] = None
    unit_mapping_needs_review: bool = False
    cad_review_required: bool = False
    cad_review_reasons: list[str] = Field(default_factory=list)
    project_suppressions: list[dict[str, Any]] = Field(default_factory=list)
    source_kb_item_id: Optional[UUID] = None
    mapping_source: str
    ai_confidence: Optional[float]
    ai_reason: Optional[str]
    unit: str
    horizontal_qty: Decimal
    vertical_qty: Decimal
    total_qty: Decimal
    calculation_formula: Optional[str]
    material_unit_price: Optional[Decimal] = None
    labor_unit_price: Optional[Decimal] = None
    market_material_price: Decimal = Decimal("0.00")
    market_labor_price: Decimal = Decimal("0.00")
    material_cost_state: Decimal = Decimal("0.00")
    labor_cost_state: Decimal = Decimal("0.00")
    machine_cost_state: Decimal = Decimal("0.00")
    material_cost: Decimal
    labor_cost: Decimal
    machine_cost: Decimal
    total_cost: Decimal
    is_approved: bool
    approved_by: Optional[str]

    @computed_field
    @property
    def norm_quantity(self) -> Decimal | None:
        return self.total_qty / norm_quantity_divisor(self.norm_unit) if self.norm_unit else None


class ApproveBoqRequest(BaseModel):
    norm_code: str = Field(..., description="Mã định mức được kỹ sư QS xác nhận/chọn.")
    approved_by: str = Field(default="QS_Engineer")
    save_to_memory: bool = True
    memory_scope_project_only: bool = False


class BoqItemUpdate(BaseModel):
    description: Optional[str] = None
    specification: Optional[str] = None
    brand_origin: Optional[str] = None
    unit: Optional[str] = None
    norm_code: Optional[str] = None
    total_qty: Optional[Decimal] = Field(default=None, ge=0)
    material_unit_price: Optional[Decimal] = Field(default=None, ge=0)
    labor_unit_price: Optional[Decimal] = Field(default=None, ge=0)


class NormCatalogCreate(BaseModel):
    norm_code: str
    name: str
    unit: str
    appendix_ref: str = "TT38/2026-TT-BXD-PL-III"
    category: str = "CHIẾU SÁNG & Ổ CẮM"
    work_content: Optional[str] = None
    material_norms: list[dict[str, Any]] = Field(default_factory=list)
    labor_norms: list[dict[str, Any]] = Field(default_factory=list)
    machine_norms: list[dict[str, Any]] = Field(default_factory=list)
    effective_from: date = date(2026, 1, 1)
    effective_to: Optional[date] = None
    province_code: Optional[str] = None


class NormCatalogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    norm_code: str
    name: str
    unit: str
    appendix_ref: str
    category: str
    effective_from: date
    effective_to: Optional[date]
    province_code: Optional[str]


class HistoricalQuoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_name: str
    province_code: str
    quote_date: date
    status: str
    quote_type: str
    file_path: str
    ingest_status: str
    celery_task_id: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime


class HistoricalQuoteSearchItem(BaseModel):
    id: UUID
    quote_id: UUID
    project_name: str
    province_code: str
    quote_date: date
    quote_status: str
    quote_type: str
    is_outdated: bool
    similarity_score: float
    system_type: Optional[str]
    norm_code: Optional[str] = None
    item_name: str
    specification: Optional[str]
    brand_origin: Optional[str]
    unit: Optional[str]
    material_unit_price: Decimal
    labor_unit_price: Decimal
    machine_unit_price: Decimal = Decimal("0.00")
