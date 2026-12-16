from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional, Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import BoqItem, Drawing, NormCatalog, Project, QuoteType, SystemCategory, UnitPrice
from app.services.units import norm_quantity_divisor


@dataclass(slots=True)
class ElevationConfig:
    """Manual elevation parameters for Phase 1 MVP (Lighting & Sockets)."""

    ceiling_height_m: Decimal = Decimal("3.200")
    fixture_mounting_height_m: Decimal = Decimal("2.800")
    switch_height_m: Decimal = Decimal("1.400")
    socket_height_m: Decimal = Decimal("0.400")
    # TODO(audit B.2): Apply panel_height_m and floor_height_m when routing rules support them.
    panel_height_m: Decimal = Decimal("1.600")

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "ElevationConfig":
        if not data:
            return cls()
        return cls(
            ceiling_height_m=Decimal(str(data.get("ceiling_height_m", "3.200"))),
            fixture_mounting_height_m=Decimal(
                str(data.get("fixture_mounting_height_m", "2.800"))
            ),
            switch_height_m=Decimal(str(data.get("switch_height_m", "1.400"))),
            socket_height_m=Decimal(str(data.get("socket_height_m", "0.400"))),
            panel_height_m=Decimal(str(data.get("panel_height_m", "1.600"))),
        )

    @classmethod
    def for_drawing(cls, drawing: Drawing, project: Project) -> "ElevationConfig":
        defaults = {
            "ceiling_height_m": project.default_ceiling_height_m,
            "switch_height_m": project.default_switch_height_m,
            "socket_height_m": project.default_socket_height_m,
            "panel_height_m": project.default_panel_height_m,
        }
        return cls.from_dict(drawing.elevation_config or {key: value for key, value in defaults.items() if value is not None})


@dataclass(slots=True)
class QuantityCalcResult:
    horizontal_qty: Decimal
    vertical_qty: Decimal
    total_qty: Decimal
    formula: str


@dataclass(slots=True)
class CostCalcResult:
    material_cost: Decimal
    labor_cost: Decimal
    machine_cost: Decimal
    total_cost: Decimal
    resource_breakdown: dict[str, Any]


@dataclass(slots=True)
class StateBoqSummary:
    """Summary of Vietnamese State BOQ estimation (VL/NC/M + indirect costs + VAT)."""

    direct_material_cost: Decimal
    direct_labor_cost: Decimal
    direct_machine_cost: Decimal
    direct_total: Decimal
    general_cost: Decimal
    temporary_housing_cost: Decimal
    other_indirect_cost: Decimal
    total_indirect_cost: Decimal
    taxable_income: Decimal
    pre_tax_total: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    grand_total_after_tax: Decimal
    rates_applied: dict[str, Decimal] = field(default_factory=dict)


@dataclass(slots=True)
class PrivateBoqLineSummary:
    boq_item_id: str
    material_unit_price: Decimal
    labor_unit_price: Decimal
    material_amount: Decimal
    labor_amount: Decimal
    line_total: Decimal


@dataclass(slots=True)
class PrivateBoqSummary:
    """Summary of Private commercial BOQ estimation (Material + Labor + VAT)."""

    total_material_cost: Decimal
    total_labor_cost: Decimal
    subtotal_before_tax: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    grand_total_after_tax: Decimal
    lines: list[PrivateBoqLineSummary] = field(default_factory=list)


DEFAULT_STATE_INDIRECT_RATES: dict[str, Decimal] = {
    "general_cost": Decimal("0.065"),       # Chi phí chung (6.5% trên T)
    "temporary_housing": Decimal("0.011"),  # Nhà tạm & điều hành thi công (1.1% trên T)
    "other_indirect": Decimal("0.020"),     # Chi phí không xác định khối lượng từ thiết kế (2.0% trên T)
    "pre_tax_income": Decimal("0.055"),     # Thu nhập chịu thuế tính trước (5.5% trên T + GT)
    "vat": Decimal("0.080"),                # Thuế GTGT (8% mặc định)
}


class BoqCalculatorService:
    """
    Pure-Python deterministic calculator for vertical cable/conduit drops,
    VL/NC/M norm consumption, State indirect-cost summary, and Private commercial totals.
    """

    @staticmethod
    def store_state_cost(item: BoqItem, cost: CostCalcResult) -> None:
        item.material_cost_state = cost.material_cost
        item.labor_cost_state = cost.labor_cost
        item.machine_cost_state = cost.machine_cost
        previous_mapping = (item.resource_breakdown or {}).get("previous_unit_mapping")
        item.resource_breakdown = (
            {**cost.resource_breakdown, "previous_unit_mapping": previous_mapping}
            if previous_mapping else cost.resource_breakdown
        )

    @staticmethod
    def state_unit_price(item: BoqItem, group: str) -> Decimal:
        rows = (item.resource_breakdown or {}).get(group, [])
        direct_price = next(
            (row["unit_price"] for row in rows if str(row.get("code", "")).startswith("KB-")),
            None,
        )
        if direct_price is not None:
            return Decimal(str(direct_price))
        cost = {
            "materials": item.material_cost_state,
            "labor": item.labor_cost_state,
            "machines": item.machine_cost_state,
        }[group]
        if not item.total_qty:
            return Decimal("0.00")
        return (cost / item.total_qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @classmethod
    def refresh_boq_quantities(cls, db: Session, item: BoqItem, project: Project, quantities: QuantityCalcResult) -> None:
        manual_quantity = item.has_manual_quantity
        groups = ("materials", "labor", "machines")
        breakdown = item.resource_breakdown or {}
        direct_pricing = item.material_unit_price is not None or item.labor_unit_price is not None or any(
            str(row.get("code", "")).startswith("KB-") for group in groups for row in breakdown.get(group, [])
        )
        if direct_pricing:
            material, labor, machine = (cls.state_unit_price(item, group) for group in groups)

        item.horizontal_qty = quantities.horizontal_qty
        item.vertical_qty = quantities.vertical_qty
        if not manual_quantity:
            schedule = item.cad_schedule_reference or {}
            if schedule and schedule.get("plan_formula") != quantities.formula:
                item.cad_schedule_reference = {**schedule, "plan_formula": quantities.formula}
            if schedule.get("use_schedule") and not schedule.get("stale"):
                item.total_qty = Decimal(schedule["value"])
                item.calculation_formula = f"Bảng thống kê: {schedule['sheet']} · {item.total_qty} {item.unit}"
            else:
                item.total_qty = quantities.total_qty
                item.calculation_formula = quantities.formula
        elif item.user_modified_quantity is not True:
            item.user_modified_quantity = True

        if direct_pricing:
            cost = cls.calculate_kb_item_costs(
                total_qty=item.total_qty, item_name=item.description, unit=item.unit,
                material_unit_price=item.material_unit_price if item.material_unit_price is not None else material,
                labor_unit_price=item.labor_unit_price if item.labor_unit_price is not None else labor,
                machine_unit_price=machine,
            )
        else:
            norm = db.get(NormCatalog, item.norm_id) if item.norm_id else None
            cost = cls.calculate_norm_costs(db, norm, item.total_qty, project.province_code, project.pricing_date)
        cls.store_state_cost(item, cost)
        cls.apply_quote_mode(item, project.quote_type)

    @staticmethod
    def apply_quote_mode(item: BoqItem, quote_type: QuoteType) -> None:
        if quote_type == QuoteType.PRIVATE:
            item.material_cost = (item.total_qty * (item.market_material_price or 0)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            item.labor_cost = (item.total_qty * (item.market_labor_price or 0)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            item.machine_cost = Decimal("0.00")
        else:
            item.material_cost = item.material_cost_state
            item.labor_cost = item.labor_cost_state
            item.machine_cost = item.machine_cost_state
        item.total_cost = item.material_cost + item.labor_cost + item.machine_cost

    @staticmethod
    def calculate_vertical_and_total(
        entity_type: str,
        system_category: SystemCategory,
        quantity_count: int,
        horizontal_length_m: Decimal,
        elevations: ElevationConfig,
        drop_points_count: int = 0,
        layer_name: str = "",
        nearest_text: Optional[str] = None,
    ) -> QuantityCalcResult:
        """
        Compute deterministic horizontal + vertical quantities.
        - For BLOCK entities: quantity is block count (vertical = 0).
        - For POLYLINE wiring/conduit runs: add vertical drops based on elevation config.
        """
        if entity_type == "BLOCK":
            qty = Decimal(quantity_count)
            return QuantityCalcResult(
                horizontal_qty=qty,
                vertical_qty=Decimal("0.0000"),
                total_qty=qty,
                formula=f"Đếm block = {quantity_count}",
            )

        hint = f"{layer_name} {nearest_text or ''}".lower()
        drop_height_per_point = Decimal("0.000")
        drop_reason = "không có đoạn đứng"

        if drop_points_count > 0:
            if system_category == SystemCategory.POWER_SOCKET or any(
                kw in hint for kw in ("socket", "o cam", "ổ cắm", "power", "oc")
            ):
                drop_height_per_point = max(
                    elevations.ceiling_height_m - elevations.socket_height_m,
                    Decimal("0.000"),
                )
                drop_reason = (
                    f"trần ({elevations.ceiling_height_m}m) - ổ cắm ({elevations.socket_height_m}m)"
                )
            elif any(kw in hint for kw in ("switch", "cong tac", "công tắc", "ct")):
                drop_height_per_point = max(
                    elevations.ceiling_height_m - elevations.switch_height_m,
                    Decimal("0.000"),
                )
                drop_reason = (
                    f"trần ({elevations.ceiling_height_m}m) - công tắc ({elevations.switch_height_m}m)"
                )
            elif system_category == SystemCategory.LIGHTING:
                drop_height_per_point = max(
                    elevations.ceiling_height_m - elevations.fixture_mounting_height_m,
                    Decimal("0.000"),
                )
                drop_reason = (
                    f"trần ({elevations.ceiling_height_m}m) - đèn ({elevations.fixture_mounting_height_m}m)"
                )

        vertical_m = (drop_height_per_point * Decimal(drop_points_count)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        horiz_m = horizontal_length_m.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        total_m = (horiz_m + vertical_m).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

        if vertical_m > 0:
            formula = (
                f"{horiz_m}m (ngang) + {drop_points_count} điểm × {drop_height_per_point}m "
                f"[{drop_reason}] = {total_m}m"
            )
        else:
            formula = f"{horiz_m}m (ngang)"

        return QuantityCalcResult(
            horizontal_qty=horiz_m,
            vertical_qty=vertical_m,
            total_qty=total_m,
            formula=formula,
        )

    @staticmethod
    def calculate_norm_costs(
        db: Session,
        norm: Optional[NormCatalog],
        total_qty: Decimal,
        province_code: str,
        pricing_date: date,
    ) -> CostCalcResult:
        """
        Compute Material (VL), Labor (NC), Machine (M) quantities and VND costs
        strictly from versioned NormCatalog & UnitPrice records.
        """
        if norm is None or total_qty <= 0:
            return CostCalcResult(
                material_cost=Decimal("0.00"),
                labor_cost=Decimal("0.00"),
                machine_cost=Decimal("0.00"),
                total_cost=Decimal("0.00"),
                resource_breakdown={"materials": [], "labor": [], "machines": []},
            )

        norm_divisor = norm_quantity_divisor(norm.unit)
        norm_factor = total_qty / norm_divisor

        def resolve_price(resource_code: str) -> Decimal:
            stmt = (
                select(UnitPrice.unit_price)
                .where(
                    and_(
                        UnitPrice.resource_code == resource_code,
                        UnitPrice.province_code == province_code,
                        UnitPrice.effective_from <= pricing_date,
                        or_(
                            UnitPrice.effective_to.is_(None),
                            UnitPrice.effective_to >= pricing_date,
                        ),
                    )
                )
                .order_by(UnitPrice.effective_from.desc())
                .limit(1)
            )
            price = db.execute(stmt).scalar_one_or_none()
            return Decimal(str(price)) if price is not None else Decimal("0.00")

        def compute_group(items: list[dict[str, Any]]) -> tuple[Decimal, list[dict[str, Any]]]:
            group_total = Decimal("0.00")
            rows: list[dict[str, Any]] = []
            for item in items or []:
                code = str(item.get("code", ""))
                name = str(item.get("name", ""))
                unit = str(item.get("unit", ""))
                norm_qty = Decimal(str(item.get("qty", 0)))
                consumed_qty = (norm_factor * norm_qty).quantize(
                    Decimal("0.0001"), rounding=ROUND_HALF_UP
                )
                unit_price = resolve_price(code)
                amount = (consumed_qty * unit_price).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                group_total += amount
                rows.append(
                    {
                        "code": code,
                        "name": name,
                        "unit": unit,
                        "norm_qty": float(norm_qty),
                        "consumed_qty": float(consumed_qty),
                        "unit_price": float(unit_price),
                        "amount": float(amount),
                    }
                )
            return group_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), rows

        vl_cost, vl_rows = compute_group(norm.material_norms)
        nc_cost, nc_rows = compute_group(norm.labor_norms)
        m_cost, m_rows = compute_group(norm.machine_norms)
        total = (vl_cost + nc_cost + m_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return CostCalcResult(
            material_cost=vl_cost,
            labor_cost=nc_cost,
            machine_cost=m_cost,
            total_cost=total,
            resource_breakdown={
                "materials": vl_rows,
                "labor": nc_rows,
                "machines": m_rows,
            },
        )

    @staticmethod
    def calculate_kb_item_costs(
        total_qty: Decimal,
        material_unit_price: Decimal,
        labor_unit_price: Decimal,
        item_name: str,
        unit: str,
        machine_unit_price: Decimal = Decimal("0.00"),
    ) -> CostCalcResult:
        """
        Pure-Python deterministic calculation when copying unit prices
        from HistoricalQuoteItem while preserving DWG-extracted quantities.
        """
        qty = total_qty if total_qty > 0 else Decimal("0.0000")
        mat_price = material_unit_price or Decimal("0.00")
        lab_price = labor_unit_price or Decimal("0.00")
        mac_price = machine_unit_price or Decimal("0.00")

        vl_cost = (qty * mat_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        nc_cost = (qty * lab_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        m_cost = (qty * mac_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total = (vl_cost + nc_cost + m_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return CostCalcResult(
            material_cost=vl_cost,
            labor_cost=nc_cost,
            machine_cost=m_cost,
            total_cost=total,
            resource_breakdown={
                "materials": [
                    {
                        "code": "KB-VL",
                        "name": f"{item_name} (Vật tư)",
                        "unit": unit,
                        "norm_qty": 1.0,
                        "consumed_qty": float(qty),
                        "unit_price": float(mat_price),
                        "amount": float(vl_cost),
                    }
                ],
                "labor": [
                    {
                        "code": "KB-NC",
                        "name": f"{item_name} (Nhân công lắp đặt)",
                        "unit": unit,
                        "norm_qty": 1.0,
                        "consumed_qty": float(qty),
                        "unit_price": float(lab_price),
                        "amount": float(nc_cost),
                    }
                ],
                "machines": [
                    {
                        "code": "KB-M",
                        "name": f"{item_name} (Ca máy)",
                        "unit": unit,
                        "norm_qty": 1.0,
                        "consumed_qty": float(qty),
                        "unit_price": float(mac_price),
                        "amount": float(m_cost),
                    }
                ]
                if mac_price > 0
                else [],
            },
        )

    @staticmethod
    def calculate_state_boq(
        boq_items: Sequence[BoqItem],
        indirect_cost_rates: Optional[dict[str, Decimal | float]] = None,
    ) -> StateBoqSummary:
        """
        Pure-Python State BOQ aggregation (Dự toán Nhà nước):
        Computes direct VL/NC/M totals and indirect cost breakdown by configured rates.
        """
        rates = dict(DEFAULT_STATE_INDIRECT_RATES)
        if indirect_cost_rates:
            for k, v in indirect_cost_rates.items():
                rates[k] = Decimal(str(v))

        vl = Decimal("0.00")
        nc = Decimal("0.00")
        m = Decimal("0.00")
        for item in boq_items:
            vl += Decimal(str(item.material_cost_state or 0))
            nc += Decimal(str(item.labor_cost_state or 0))
            m += Decimal(str(item.machine_cost_state or 0))

        vl = vl.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        nc = nc.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        m = m.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        direct_total = (vl + nc + m).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        general_cost = (direct_total * rates["general_cost"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        temporary_housing = (direct_total * rates["temporary_housing"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        other_indirect = (direct_total * rates["other_indirect"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total_indirect = (general_cost + temporary_housing + other_indirect).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        taxable_income = ((direct_total + total_indirect) * rates["pre_tax_income"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        pre_tax_total = (direct_total + total_indirect + taxable_income).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        vat_rate = rates["vat"]
        vat_amount = (pre_tax_total * vat_rate).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        grand_total = (pre_tax_total + vat_amount).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        return StateBoqSummary(
            direct_material_cost=vl,
            direct_labor_cost=nc,
            direct_machine_cost=m,
            direct_total=direct_total,
            general_cost=general_cost,
            temporary_housing_cost=temporary_housing,
            other_indirect_cost=other_indirect,
            total_indirect_cost=total_indirect,
            taxable_income=taxable_income,
            pre_tax_total=pre_tax_total,
            vat_rate=vat_rate,
            vat_amount=vat_amount,
            grand_total_after_tax=grand_total,
            rates_applied=rates,
        )

    @staticmethod
    def calculate_private_boq(
        boq_items: Sequence[BoqItem],
        vat_rate: Decimal | float = Decimal("0.08"),
    ) -> PrivateBoqSummary:
        """
        Pure-Python Private BOQ aggregation (Báo giá Tư nhân thương mại):
        Computes Material & Labor totals from market prices, pre-tax subtotal, and VAT.
        """
        vat = Decimal(str(vat_rate))
        total_mat = Decimal("0.00")
        total_lab = Decimal("0.00")
        lines: list[PrivateBoqLineSummary] = []

        for item in boq_items:
            qty = Decimal(str(item.total_qty or 0))
            mat_unit = Decimal(str(item.market_material_price or 0))
            lab_unit = Decimal(str(item.market_labor_price or 0))
            mat_amt = (qty * mat_unit).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            lab_amt = (qty * lab_unit).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            line_total = (mat_amt + lab_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            total_mat += mat_amt
            total_lab += lab_amt

            lines.append(
                PrivateBoqLineSummary(
                    boq_item_id=str(item.id),
                    material_unit_price=mat_unit,
                    labor_unit_price=lab_unit,
                    material_amount=mat_amt,
                    labor_amount=lab_amt,
                    line_total=line_total,
                )
            )

        total_mat = total_mat.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_lab = total_lab.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal = (total_mat + total_lab).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        vat_amount = (subtotal * vat).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        grand_total = (subtotal + vat_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return PrivateBoqSummary(
            total_material_cost=total_mat,
            total_labor_cost=total_lab,
            subtotal_before_tax=subtotal,
            vat_rate=vat,
            vat_amount=vat_amount,
            grand_total_after_tax=grand_total,
            lines=lines,
        )

calculate_state_boq = BoqCalculatorService.calculate_state_boq
calculate_private_boq = BoqCalculatorService.calculate_private_boq
