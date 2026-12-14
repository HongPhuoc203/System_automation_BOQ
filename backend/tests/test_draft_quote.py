from datetime import date
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from openpyxl import load_workbook

from app.db.models import BoqItem, Drawing, HistoricalQuote, HistoricalQuoteItem, Project, QuoteType
from app.services.draft_quote import draft_rows
from app.services.excel_exporter import ExcelExporterService


def test_draft_uses_list_and_safe_cad_matches_without_saving_provisional_values():
    def line(number, name, unit="m", quantity=None, material=None):
        return {
            "id": str(uuid4()), "filename": "test.xlsx", "sheet": "Điện", "row_number": number,
            "description": name, "unit": unit, "specification": "", "decision": None,
            "list_quantity": quantity, "source_prices": {"material_price": material},
            "group_path": [{"row_number": 1, "title": "Tầng 1"}],
        }

    switch = line(2, "Công tắc đơn", "Bộ", "5", "100")
    socket = line(3, "Ổ cắm đơn", "Bộ", None, "200")
    box = line(4, "Đế âm", "Cái", None, "50")
    unknown = line(5, "Ống D25")
    unpriced = line(6, "Ống D20")
    duct = line(7, "Máng cáp", "m", "4")
    cabinet = line(8, "Tủ điện", "Tủ", "1", "1000")
    cabinet["source_amount"] = "1000"
    component = line(9, "MCCB", "Cái", "2", "999")
    component["parent_row"] = 8
    drawing = Drawing(id=uuid4(), floor_name="Tầng 1")

    def item(name, qty, unit="m"):
        return BoqItem(id=uuid4(), drawing_id=drawing.id, layer_name="ME", description=name,
                       unit=unit, total_qty=Decimal(qty), market_material_price=Decimal(0),
                       market_labor_price=Decimal(0))

    cad = [item("Ổ cắm đơn", 3, "Bộ"), item("Ống D25", 12), item("Ống D25", 18), item("Ống D20", 6)]
    kb = HistoricalQuoteItem(id=uuid4(), item_name="Máng cáp", unit="m", system_type="Tầng 1",
                            material_unit_price=Decimal(100), labor_unit_price=Decimal(50))
    quote = HistoricalQuote(project_name="Test KB", quote_date=date.today())
    project = Project(code="D", name="Draft", quote_type=QuoteType.PRIVATE,
                      work_list=[switch, socket, box, unknown, unpriced, duct, cabinet, component])
    draft = draft_rows(project, cad, {drawing.id: drawing}, ["Điện"], [(kb, quote)])
    rows = {row["description"]: row for row in draft["rows"]}
    assert rows["Công tắc đơn"]["draft_quantity_source"] == "LIST"
    assert rows["Ổ cắm đơn"]["draft_quantity_source"] == "CAD"
    assert rows["Đế âm"]["draft_quantity_source"] == "RULE"
    assert rows["Đế âm"]["quoted_quantity"] == "8"
    assert rows["Ống D25"]["draft_amount"] is None
    assert rows["Ống D20"]["quoted_quantity"] == "6"
    assert rows["Ống D20"]["draft_amount"] is None
    assert rows["Máng cáp"]["price_source"] == "KB"
    assert rows["MCCB"]["effective_role"] == "INCLUDED"
    assert draft["summary"] == {
        "amount": "3100.00", "billable": 7, "priced": 5,
        "pending_quantity": 1, "pending_price": 1, "review": 0,
    }
    assert all(row["decision"] is None for row in project.work_list)
    workbook = load_workbook(BytesIO(ExcelExporterService().export_work_list_draft(project, draft)))
    assert workbook["Tong hop"]["G4"].value == 3100
    assert workbook["Khoi luong va gia"]["N6"].value is None
    assert workbook["Khoi luong va gia"]["N7"].value is None
