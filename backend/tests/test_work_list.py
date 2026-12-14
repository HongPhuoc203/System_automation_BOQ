from decimal import Decimal
from io import BytesIO
from uuid import uuid4

import pytest
from openpyxl import Workbook, load_workbook

from app.db.models import BoqItem, Drawing, HistoricalQuoteItem, Project, QuoteType, SystemCategory
from app.schemas.boq import CommercialQuoteOptions
from app.services.excel_exporter import ExcelExporterService
from app.services.work_list import (
    WorkListColumns, build_release_comparison, exact_matches, matches_price_context,
    project_quote_rows, read_work_rows, read_workbook,
)


def test_import_link_and_export_keeps_excel_quantity_and_detects_cad_revision(tmp_path):
    path = tmp_path / "list.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Work", "Spec", "Unit", "Quantity"])
    ws.append(["Pipe", "D25", "m", 42.480000000000004])
    ws.append(["Fitting detail", "", "piece", 4])
    ws.append(["Total", "", "VND", 999])
    wb.save(path)

    rows = read_work_rows(read_workbook(path), WorkListColumns(
        sheet=ws.title, first_row=2, description=1, specification=2, unit=3, quantity=4,
    ))
    assert len(rows) == 2
    assert rows[0]["list_quantity"] == "42.4800"
    drawing = Drawing(id=uuid4(), floor_name="Floor 1", filename="test.dxf")
    cad = BoqItem(
        id=uuid4(), drawing_id=drawing.id, description="Pipe", specification="D25", unit="m",
        system_category=SystemCategory.PLUMBING, norm_code="ABC", total_qty=Decimal("45"),
        horizontal_qty=Decimal("42"), vertical_qty=Decimal("3"),
        material_cost_state=Decimal("900"), labor_cost_state=Decimal("450"), machine_cost_state=Decimal("90"),
        market_material_price=Decimal("30"), market_labor_price=Decimal("15"),
    )
    assert exact_matches(rows[0], [cad]) == [str(cad.id)]
    rows[0]["decision"] = {
        "cad_ids": [str(cad.id)], "quantity_source": "LIST", "note": "Retain scheduled quantity",
    }
    rows[0]["prices"] = {"PRIVATE": {"material_price": "32"}}
    rows[1]["decision"] = {"quantity_source": "EXCLUDED"}
    project = Project(code="P1", name="Test", quote_type=QuoteType.PRIVATE, work_list=rows)
    draws = {drawing.id: drawing}
    items = project_quote_rows(project, [cad], draws)

    assert len(items) == 1
    assert cad.total_qty == Decimal("45")
    assert items[0].total_qty == Decimal("42.4800")
    assert items[0].total_cost == Decimal("1996.56")
    assert items[0].material_cost_state == Decimal("849.60")
    xlsx = ExcelExporterService().export_boq(project, items, QuoteType.PRIVATE, draws)
    wb_out = load_workbook(BytesIO(xlsx))
    assert wb_out.worksheets[0]["F5"].value == 42.48
    assert wb_out.worksheets[1]["I4"].value == 42.48

    rows[0]["decision"].update(quantity_source="CAD", confirmed_quantity="45")
    cad.total_qty = Decimal("46")
    with pytest.raises(ValueError, match="CAD"):
        project_quote_rows(project, [cad], draws)


def test_read_work_rows_rounds_repeating_decimal_excel_quantities(tmp_path):
    path = tmp_path / "repeating.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Work", "Spec", "Unit", "Quantity"])
    ws.append(["Giá treo ống gió", "", "Bộ", 13.333333333333334])
    ws.append(["Giá treo phụ", "", "Bộ", 3.3333333333333335])
    wb.save(path)

    rows = read_work_rows(read_workbook(path), WorkListColumns(
        sheet=ws.title, first_row=2, description=1, specification=2, unit=3, quantity=4,
    ))
    assert [row["list_quantity"] for row in rows] == ["13.3333", "3.3333"]


def test_package_components_remain_visible_without_a_second_charge():
    source = [
        ("A", "Điện", "", "", "", "", "", ""),
        ("I", "Tủ điện", "", "", "", "", "", ""),
        (1, "Tủ tổng", "", "Tủ", 1, 100, 25, 125),
        ("", "MCB", "Sino", "Cái", 2, 40, "", ""),
        ("II", "Chiếu sáng", "", "", "", "", "", ""),
        (1, "Đèn", "", "Bộ", 1, "", "", ""),
    ]
    rows = read_work_rows([("Điện", source, []), ("Nước", source, [])], WorkListColumns(
        sheet="Điện", first_row=3, line_code=1, description=2, brand=3, unit=4,
        quantity=5, material_price=6, labor_price=7, amount=8, system=SystemCategory.ELECTRICAL_POWER,
    ))
    panel, component, light = rows
    assert component["parent_row"] == panel["row_number"]
    assert [group["title"] for group in panel["group_path"]] == ["Điện", "Tủ điện"]
    assert [group["title"] for group in light["group_path"]] == ["Điện", "Chiếu sáng"]
    for row in rows:
        row["decision"] = {"quantity_source": "LIST", "cad_ids": [], "note": ""}
    light["decision"] = {"quantity_source": "EXCLUDED"}
    project = Project(code="Q", name="Example", quote_type=QuoteType.PRIVATE, work_list=rows)
    with pytest.raises(ValueError, match="tủ hoặc"):
        project_quote_rows(project, [], {})
    component["role"] = "INCLUDED"
    items = project_quote_rows(project, [], {}, require_private_prices=True)
    assert [item.total_cost for item in items] == [Decimal("125.00")]
    assert items[0].system_category == SystemCategory.ELECTRICAL_POWER

    options = CommercialQuoteOptions(sheets=["Điện"], customer="ABC", charges=[
        {"label": "Chi phí hồ sơ", "kind": "PERCENT", "value": 3},
        {"label": "Giàn giáo", "kind": "FIXED", "value": 20},
    ])
    output = ExcelExporterService().export_boq(project, items, QuoteType.PRIVATE, commercial=options)
    book = load_workbook(BytesIO(output))
    assert book.sheetnames == ["Tong hop", "Điện"]
    detail = book["Điện"]
    component_row = next(row for row in detail.iter_rows() if (row[1].value or "").strip() == "MCB")
    assert component_row[3].value == "Sino"
    assert component_row[10].value is None
    assert component_row[11].value == "Chỉ diễn giải"
    assert book["Tong hop"]["D6"].value == "=ROUND(D5*3/100,2)"
    assert book["Tong hop"]["D8"].value == "=SUM(D5:D7)"
    assert book["Tong hop"]["B11"].value.startswith("=IF(ROUND(D10,0)=")

    light["decision"] = {"quantity_source": "LIST", "cad_ids": [], "note": ""}
    with pytest.raises(ValueError, match="chưa có đơn giá"):
        project_quote_rows(project, [], {}, require_private_prices=True)
    light["prices"] = {"PRIVATE": {"labor_price": "0"}}
    assert project_quote_rows(project, [], {}, require_private_prices=True)[-1].total_cost == 0


def test_group_rate_ignores_other_rate_rows_and_context_rejects_same_size_in_wrong_group():
    rows = read_work_rows([("HVAC", [
        ("1", "Hộp gió", "", "", "", ""),
        ("", "1200x150", "Cái", 2, 100, 50),
        ("", "Vật tư phụ", "Lô", 1, "", ""),
        ("", "Chi phí lắp đặt", "Lô", 1, "", ""),
    ], [])], WorkListColumns(sheet="HVAC", first_row=2, line_code=1, description=2, unit=3,
                           quantity=4, material_price=5, labor_price=6))
    layout = HistoricalQuoteItem(item_name="1200x150", unit="Cái", system_type="Cửa gió")
    assert not matches_price_context(rows[0], layout)
    layout.system_type = "Hộp gió"
    assert matches_price_context(rows[0], layout)
    for row in rows:
        row["decision"] = {"quantity_source": "LIST", "cad_ids": [], "note": ""}
    rows[1]["group_rate"] = {"group_row": 1, "base": "MATERIAL", "percent": "5"}
    rows[2]["group_rate"] = {"group_row": 1, "base": "DIRECT", "percent": "2"}
    project = Project(code="G", name="Example", quote_type=QuoteType.PRIVATE, work_list=rows)
    items = project_quote_rows(project, [], {}, require_private_prices=True)
    assert [item.total_cost for item in items] == [Decimal("300"), Decimal("10"), Decimal("6")]
    blob = ExcelExporterService().export_boq(project, items, QuoteType.PRIVATE, grouped_private=True)
    sheet = load_workbook(BytesIO(blob))["HVAC"]
    assert sheet["G5"].value == "=ROUND((I4)*5/100,2)"
    assert sheet["G6"].value == "=ROUND((K4)*2/100,2)"


def test_release_comparison_tracks_diffs_missing_prices_included_and_out_of_scope():
    b1 = [
        ("A", "Điện", "", "", "", "", "", ""),
        ("I", "Tủ điện", "", "", "", "", "", ""),
        (1, "Tủ tổng", "", "Tủ", 1, 1000, 200, 1200),
        ("", "MCB 1P", "Sino", "Cái", 2, 100, "", ""),
        (2, "Đèn chưa giá", "", "Bộ", 3, "", "", ""),
    ]
    b2 = [
        ("I", "Cấp nước", "", "", "", "", "", ""),
        (1, "Đai treo ống", "VN", "Bộ", 20, "", 13390, 401700),
    ]
    b3 = [
        ("I", "Điều hòa", "", "", "", "", "", ""),
        (1, "Dàn nóng 10HP", "Daikin", "Dàn", "", 50000, 5000, 0),
        (2, "Dàn nóng 5HP", "Daikin", "Dàn", 2, 50000, 5000, 110000),
    ]
    sheets = [("B1", b1, []), ("B2", b2, []), ("B3", b3, [])]
    rows_b1 = read_work_rows(sheets, WorkListColumns(
        sheet="B1", first_row=3, line_code=1, description=2, brand=3, unit=4,
        quantity=5, material_price=6, labor_price=7, amount=8,
    ))
    rows_b2 = read_work_rows(sheets, WorkListColumns(
        sheet="B2", first_row=2, line_code=1, description=2, brand=3, unit=4,
        quantity=5, material_price=6, labor_price=7, amount=8,
    ))
    rows_b3 = read_work_rows(sheets, WorkListColumns(
        sheet="B3", first_row=2, line_code=1, description=2, brand=3, unit=4,
        quantity=5, material_price=6, labor_price=7, amount=8,
    ))
    all_rows = rows_b1 + rows_b2 + rows_b3
    # Panel package: r3 billable, r4 included
    rows_b1[0]["decision"] = {"quantity_source": "LIST", "cad_ids": [], "note": ""}
    rows_b1[1]["role"] = "INCLUDED"
    rows_b1[2]["decision"] = {"quantity_source": "LIST", "cad_ids": [], "note": ""}
    rows_b2[0]["decision"] = {"quantity_source": "LIST", "cad_ids": [], "note": ""}
    rows_b3[0]["decision"] = {"quantity_source": "EXCLUDED", "cad_ids": [], "note": "Đổi sang 5HP"}
    rows_b3[1]["decision"] = {"quantity_source": "LIST", "cad_ids": [], "note": ""}

    project = Project(code="BN-CMP", name="BN Compare", quote_type=QuoteType.PRIVATE, work_list=all_rows)

    # 1. Scope = B1 + B2 only (B3 must be OUT_OF_SCOPE and excluded from summary totals)
    cmp_b12 = build_release_comparison(project, [], {}, scope_sheets=["B1", "B2"])
    assert cmp_b12["scope_sheets"] == ["B1", "B2"]
    assert cmp_b12["summary"]["source_total"] == "402900.00"
    assert cmp_b12["summary"]["quoted_total"] == "269000.00"
    assert cmp_b12["summary"]["delta"] == "-133900.00"
    assert cmp_b12["summary"]["billable_count"] == 3
    assert cmp_b12["summary"]["included_count"] == 1
    assert cmp_b12["summary"]["missing_price_count"] == 1
    assert cmp_b12["summary"]["amount_diff_count"] == 1
    assert cmp_b12["summary"]["out_of_scope_count"] == 2

    by_desc = {r["description"]: r for r in cmp_b12["rows"]}
    assert by_desc["Tủ tổng"]["primary_status"] == "MATCHED"
    assert by_desc["MCB 1P"]["primary_status"] == "INCLUDED"
    assert by_desc["Đèn chưa giá"]["primary_status"] == "MISSING_PRICE"
    assert by_desc["Đai treo ống"]["primary_status"] == "AMOUNT_DIFF"
    assert by_desc["Đai treo ống"]["amount_delta"] == "-133900.00"
    assert by_desc["Dàn nóng 5HP"]["primary_status"] == "OUT_OF_SCOPE"
    assert by_desc["Dàn nóng 10HP"]["primary_status"] == "OUT_OF_SCOPE"

    # 2. Scope = B1 + B2 + B3 and QS resolves B2 material price = 6695
    rows_b2[0]["prices"] = {"PRIVATE": {"material_price": "6695", "labor_price": "13390"}}
    rows_b2[0]["decision"]["note"] = "Bổ sung ĐG vật tư 6695 theo ĐG tổng file nguồn"
    cmp_all = build_release_comparison(project, [], {}, scope_sheets=["B1", "B2", "B3"])
    assert cmp_all["summary"]["source_total"] == "512900.00"
    assert cmp_all["summary"]["quoted_total"] == "512900.00"
    assert cmp_all["summary"]["delta"] == "0.00"
    assert cmp_all["summary"]["amount_diff_count"] == 0
    assert cmp_all["summary"]["out_of_scope_count"] == 1  # only B3 r1 EXCLUDED
    b2_row = next(r for r in cmp_all["rows"] if r["description"] == "Đai treo ống")
    assert b2_row["primary_status"] == "MATCHED"
    assert b2_row["price_source"] == "MANUAL"
    assert "6695" in b2_row["decision_note"]
