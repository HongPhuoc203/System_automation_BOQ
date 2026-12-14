import io
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

from openpyxl import Workbook, load_workbook

from app.db.models import BoqItem, Drawing, Project, QuoteType, SystemCategory
from app.services.calculator import BoqCalculatorService
from app.services.excel_exporter import ExcelExporterService
from app.services.quote_kb_service import OUTDATED_THRESHOLD_DAYS, QuoteKbService


def test_parse_private_and_state_excel_sheets(tmp_path: Path) -> None:
    # 1. PRIVATE quote Excel
    priv_path = tmp_path / "private_quote.xlsx"
    wb_priv = Workbook()
    ws_priv = wb_priv.active
    ws_priv.title = "Bao gia Dien"
    ws_priv.append(["CÔNG TY CƠ ĐIỆN ABC"])
    ws_priv.append(
        [
            "STT",
            "Tên hạng mục vật tư",
            "Thông số kỹ thuật",
            "Hãng / Xuất xứ",
            "ĐVT",
            "Đơn giá vật tư",
            "Đơn giá nhân công",
        ]
    )
    ws_priv.append(["I", "HỆ THỐNG CHIẾU SÁNG", None, None, None, None, None])
    ws_priv.append(
        [1, "Đèn LED Downlight âm trần 18W", "IP44, 4000K", "Philips / TQ", "cái", "185,000", 35000]
    )
    wb_priv.save(priv_path)

    svc = QuoteKbService()
    priv_rows = svc._parse_excel_workbook(priv_path, quote_type=QuoteType.PRIVATE)
    assert len(priv_rows) == 1
    assert priv_rows[0]["brand_origin"] == "Philips / TQ"
    assert priv_rows[0]["material_unit_price"] == Decimal("185000.00")
    assert priv_rows[0]["labor_unit_price"] == Decimal("35000.00")

    # 2. STATE quote Excel
    state_path = tmp_path / "state_quote.xlsx"
    wb_state = Workbook()
    ws_state = wb_state.active
    ws_state.title = "Du toan"
    ws_state.append(["DỰ TOÁN CÔNG TRÌNH NHÀ NƯỚC"])
    ws_state.append(["STT", "Mã hiệu", "Tên công việc", "ĐVT", "ĐG VL", "ĐG NC", "ĐG Máy"])
    ws_state.append([1, "BA.11101", "Lắp đặt đèn LED âm trần <= 24W", "cái", 173000, 45600, 1200])
    wb_state.save(state_path)

    state_rows = svc._parse_excel_workbook(state_path, quote_type=QuoteType.STATE)
    assert len(state_rows) == 1
    assert state_rows[0]["norm_code"] == "BA.11101"
    assert state_rows[0]["material_unit_price"] == Decimal("173000.00")
    assert state_rows[0]["labor_unit_price"] == Decimal("45600.00")
    assert state_rows[0]["machine_unit_price"] == Decimal("1200.00")


def test_state_and_private_calculators_and_excel_export() -> None:
    project = Project(id=uuid.uuid4(), code="PRJ-01", name="Test Project", province_code="79")
    drawing = Drawing(
        id=uuid.uuid4(),
        project_id=project.id,
        floor_name="Tầng 1",
        filename="floor1.dxf",
    )
    item = BoqItem(
        id=uuid.uuid4(),
        drawing_id=drawing.id,
        system_category=SystemCategory.LIGHTING,
        layer_name="E-LIGHT",
        block_name="LED_18W",
        description="Đèn LED Downlight 18W",
        specification="IP44, 4000K",
        brand_origin="Philips",
        norm_code="BA.11101",
        unit="cái",
        horizontal_qty=Decimal("10.0000"),
        vertical_qty=Decimal("0.0000"),
        total_qty=Decimal("10.0000"),
        calculation_formula="Đếm block = 10",
        market_material_price=Decimal("200000.00"),
        market_labor_price=Decimal("40000.00"),
        material_cost_state=Decimal("1730000.00"),
        labor_cost_state=Decimal("456000.00"),
        machine_cost_state=Decimal("14000.00"),
        material_cost=Decimal("1730000.00"),
        labor_cost=Decimal("456000.00"),
        machine_cost=Decimal("14000.00"),
        total_cost=Decimal("2200000.00"),
        resource_breakdown={"materials": [], "labor": [], "machines": []},
    )

    state_summary = BoqCalculatorService.calculate_state_boq([item])
    assert state_summary.direct_total == Decimal("2200000.00")
    assert state_summary.grand_total_after_tax > state_summary.pre_tax_total

    private_summary = BoqCalculatorService.calculate_private_boq([item], vat_rate=0.08)
    assert private_summary.total_material_cost == Decimal("2000000.00")
    assert private_summary.total_labor_cost == Decimal("400000.00")
    assert private_summary.subtotal_before_tax == Decimal("2400000.00")
    assert private_summary.vat_amount == Decimal("192000.00")
    assert private_summary.grand_total_after_tax == Decimal("2592000.00")

    exporter = ExcelExporterService()
    state_xlsx = exporter.export_boq(project, [item], QuoteType.STATE, {drawing.id: drawing})
    wb_s = load_workbook(io.BytesIO(state_xlsx))
    assert wb_s.sheetnames == [
        "Du toan chi tiet VL-NC-M",
        "Bang tong hop kinh phi",
        "Dien giai khoi luong",
    ]
    ws_s1 = wb_s["Du toan chi tiet VL-NC-M"]
    assert str(ws_s1.cell(row=ws_s1.max_row, column=10).value).startswith("=SUMIF(")
    assert ws_s1.column_dimensions["A"].width <= 20
    ws_s2 = wb_s["Bang tong hop kinh phi"]
    assert str(ws_s2["E4"].value).startswith("=SUM(")
    assert str(ws_s2["E15"].value) == "=E13+E14"

    priv_xlsx = exporter.export_boq(project, [item], QuoteType.PRIVATE, {drawing.id: drawing})
    wb_p = load_workbook(io.BytesIO(priv_xlsx))
    assert wb_p.sheetnames == [
        "Bang bao gia chao thau",
        "Dien giai khoi luong",
    ]
    ws_p1 = wb_p["Bang bao gia chao thau"]
    assert ws_p1["I5"].value == "=ROUND(F5*G5,2)"
    assert ws_p1["J5"].value == "=ROUND(F5*H5,2)"
    assert ws_p1["K5"].value == "=I5+J5"
    assert str(ws_p1["K6"].value).startswith("=SUM(")
    assert ws_p1.column_dimensions["A"].width <= 20


def test_parse_two_row_merged_headers_and_skip_summary_sheet(tmp_path: Path, monkeypatch) -> None:
    xlsx_path = tmp_path / "bg_like_quote.xlsx"
    wb = Workbook()

    # Summary sheet (must be skipped)
    ws_sum = wb.active
    ws_sum.title = "Tổng "
    ws_sum.append(["CÔNG TY ABC"])
    ws_sum.append(["STT", "Nội dung", "Giá trị trước thuế", "Thuế VAT 8%", "Giá trị sau thuế"])
    ws_sum.append([1, "Bảng 1: Nhà máy số 3", 1300000000, 104000000, 1404000000])

    # Detail sheet with 2-row merged header ("Đơn giá" over "Vật tư | Nhân công | Tổng")
    ws_det = wb.create_sheet("Nhà máy số 3")
    ws_det.append(["BẢNG 1 BÁO GIÁ HỆ THỐNG ĐIỀU HÒA"])
    ws_det.append(["STT", "Nội Dung", "Chủng loại/Mã hiệu", "ĐVT", "SL", "Đơn giá", None, None, "Thành tiền"])
    ws_det.merge_cells("F2:H2")
    ws_det.append([None, None, None, None, None, "Vật tư", "Nhân công", "Tổng", None])
    ws_det.append(["II", "LẮP ĐẶT THIẾT BỊ", None, None, None, None, None, None, None])
    ws_det.append([1, "Dàn lạnh cassette 14kW", "Daikin", "dàn\n ", 30, None, 550000, 550000, 16500000])
    ws_det.append([2, "Ống đồng Ø15.9", "Toàn Phát", "m", 216, 190150.73, 42848, 232998.73, 50327725])
    # Unpriced panel sub-item (must be skipped)
    ws_det.append([None, "MCCB 3P 50A", "Schneider", "cái", 4, None, None, None, None])
    # Footer summary row with label in col 0 (must be skipped)
    ws_det.append(["TỔNG ", None, None, None, None, None, None, None, 66827725])
    wb.save(xlsx_path)

    svc = QuoteKbService()
    monkeypatch.setattr(svc, "_detect_columns_with_llm", lambda *args, **kwargs: None)
    rows = svc._parse_excel_workbook(xlsx_path, quote_type=QuoteType.PRIVATE)
    assert len(rows) == 2
    assert rows[0]["item_name"] == "Dàn lạnh cassette 14kW"
    assert rows[0]["brand_origin"] == "Daikin"
    assert rows[0]["unit"] == "dàn"
    assert rows[0]["material_unit_price"] == Decimal("0.00")
    assert rows[0]["labor_unit_price"] == Decimal("550000.00")
    assert rows[1]["material_unit_price"] == Decimal("190150.73")
    assert rows[1]["labor_unit_price"] == Decimal("42848.00")


def test_outdated_threshold_logic() -> None:
    today = date.today()
    old_date = today - timedelta(days=OUTDATED_THRESHOLD_DAYS + 1)
    assert (today - old_date).days > OUTDATED_THRESHOLD_DAYS


def test_project_mode_switch_preserves_quantities_and_pricing_sources() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.v1.endpoints.drawings import router
    from app.db.session import get_async_db

    project = Project(
        id=uuid.uuid4(), code="MODE", name="Mode test", quote_type=QuoteType.STATE,
        province_code="79", pricing_date=date(2026, 12, 9),
        created_at=datetime.now(timezone.utc), default_ceiling_height_m=Decimal("3.2"),
        default_switch_height_m=Decimal("1.4"), default_socket_height_m=Decimal("0.4"),
        default_panel_height_m=Decimal("1.6"),
    )
    item = BoqItem(
        id=uuid.uuid4(), horizontal_qty=Decimal("8"), vertical_qty=Decimal("2"),
        total_qty=Decimal("10"), norm_code="BA.11101",
        material_cost_state=Decimal("100"), labor_cost_state=Decimal("40"),
        machine_cost_state=Decimal("20"), market_material_price=Decimal("30"),
        market_labor_price=Decimal("5"), is_approved=True,
    )
    unpriced = BoqItem(
        total_qty=Decimal("2"), material_cost_state=Decimal("40"),
        labor_cost_state=Decimal("10"), machine_cost_state=Decimal("0"),
    )
    db = AsyncMock()
    db.get.return_value = project
    db.scalars.return_value = [item, unpriced]
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_async_db] = lambda: db
    client = TestClient(app)
    url = f"/api/v1/projects/{project.id}"

    missing_context = client.post("/api/v1/projects", json={"code": "P1", "name": "Missing context", "quote_type": "STATE"})
    assert missing_context.status_code == 422

    response = client.patch(url, json={"quote_type": "PRIVATE"})
    assert response.status_code == 200
    assert response.json()["quote_type"] == "PRIVATE"
    assert item.total_cost == Decimal("350.00")
    assert item.machine_cost == 0
    assert item.machine_cost_state == 20
    assert unpriced.total_cost == 0
    assert BoqCalculatorService.calculate_private_boq([unpriced]).subtotal_before_tax == 0

    response = client.patch(url, json={"quote_type": "STATE"})
    assert response.status_code == 200
    assert response.json()["quote_type"] == "STATE"
    assert item.total_cost == Decimal("160.00")
    assert item.machine_cost == 20
    assert unpriced.total_cost == 50
    assert item.market_material_price == 30
    assert (item.horizontal_qty, item.vertical_qty, item.total_qty) == (8, 2, 10)
    assert item.norm_code == "BA.11101"
    assert item.is_approved
    assert db.commit.await_count == 2
