from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.work_list import resolve_quantity


def line(description="Ống cấp nước D27", unit="m", quantity="12", **fields):
    return {"id": str(uuid4()), "description": description, "unit": unit, "list_quantity": quantity,
            "specification": "", "sheet": "Danh mục", "row_number": 4, "decision": None, **fields}


def family(description="Ống cấp nước D27", unit="m", quantity="12", **fields):
    return SimpleNamespace(id=uuid4(), drawing_id=uuid4(), layer_name="ME NUOC", block_name=None,
                           description=description, specification="", unit=unit, total_qty=Decimal(quantity),
                           system_category="PLUMBING", cad_schedule_reference=None, sheet_breakdown=[
                               {"sheet_id": str(uuid4()), "label": "S01", "length_m": float(quantity)}], **fields)


def test_unit_aliases_are_safe_in_confirmed_quantity():
    item = family("Bồn vệ sinh", "cái", "4")
    row = line("Bồn vệ sinh", "bộ", decision={"cad_ids": [str(item.id)], "quantity_source": "CAD"})
    assert resolve_quantity(row, {str(item.id): item})[0] == Decimal(4)
    with pytest.raises(ValueError):
        resolve_quantity({**row, "unit": "100 bộ"}, {str(item.id): item})


def test_rank_uses_dimensions_text_and_memory_without_mutating_rows():
    from app.services.cad_work_links import family_signature, line_signature, rank_suggestions, text_features

    assert text_features("Ống D27 Ø12,7 1×1.5 W50 H200X50")[1] == {"d27", "d12.7", "1x1.5", "w50", "h200x50"}
    item = family()
    exact, wrong, incompatible = line(), line("Ống cấp nước D34"), line(unit="cái")
    rows = [wrong, incompatible, exact]
    ranked = rank_suggestions(rows, [item], {})
    assert [pair["line_id"] for pair in ranked["by_family"][str(item.id)]] == [exact["id"], wrong["id"]]
    assert ranked["by_line"][exact["id"]][0]["suggestion"] is True
    memory = {(family_signature(item), line_signature(exact), "m"): {"project": "Previous project", "confirmations": 3}}
    learned = rank_suggestions(rows, [item], memory)["by_line"][exact["id"]][0]
    assert learned["learned"]["project"] == "Previous project"
    assert learned["score"] > ranked["by_line"][exact["id"]][0]["score"]
    assert all(row["decision"] is None for row in rows)


def test_confirmation_sums_families_and_requires_manual_quantity_acknowledgement():
    from app.services.cad_work_links import ConfirmLinks, confirm_links

    a, b = family(quantity="4"), family(quantity="8")
    row = line(decision={"quantity_source": "ADJUSTED", "adjusted_quantity": "99", "cad_ids": [], "note": "manual"})
    items = {str(item.id): item for item in (a, b)}
    change = {"line_id": row["id"], "parts": [{"cad_id": iid} for iid in items]}
    request = ConfirmLinks(confirmed_by="Engineer", revision="fixture", lines=[change])
    with pytest.raises(ValueError, match="thủ công"):
        confirm_links([row], items, request)
    request.lines[0].replace_manual = True
    updates = confirm_links([row], items, request)
    assert updates[0]["decision"]["confirmed_quantity"] == "12"
    assert len(updates[0]["decision"]["cad_link"]["parts"]) == 2
    assert resolve_quantity(updates[0], items)[0] == Decimal(12)
    a.total_qty = Decimal(5)
    with pytest.raises(ValueError, match="đã thay đổi"):
        resolve_quantity(updates[0], items)


def test_explicit_split_prevents_double_use_and_over_allocation():
    from app.services.cad_work_links import ConfirmLinks, confirm_links

    item = family(quantity="10")
    first, second = line(), line("Ống cấp nước D27 đoạn nhánh")
    items = {str(item.id): item}
    changes = [{"line_id": row["id"], "parts": [{"cad_id": str(item.id)}]} for row in (first, second)]
    request = ConfirmLinks(confirmed_by="Engineer", revision="fixture", lines=changes)
    with pytest.raises(ValueError, match="phân bổ"):
        confirm_links([first, second], items, request)
    for change, amount in zip(changes, ("4", "7")):
        change["parts"][0]["split_quantity"] = amount
        change["note"] = "Phân bổ theo phạm vi đã đo"
    request = ConfirmLinks(confirmed_by="Engineer", revision="fixture", lines=changes)
    with pytest.raises(ValueError, match="phân bổ"):
        confirm_links([first, second], items, request)
    request.lines[1].parts[0].split_quantity = Decimal(6)
    resolved = confirm_links([first, second], items, request)
    assert [resolve_quantity(row, items)[0] for row in resolved] == [4, 6]


def test_sheet_split_preserves_attribution_and_disallows_reuse():
    from app.services.cad_work_links import ConfirmLinks, confirm_links

    item = family(quantity="10")
    sheets = [{"sheet_id": str(uuid4()), "label": label, "length_m": value} for label, value in (("A", 4), ("B", 6))]
    item.sheet_breakdown = sheets
    first, second = line(), line()
    changes = [{"line_id": row["id"], "note": "Allocated by sheet", "parts": [
        {"cad_id": str(item.id), "split_quantity": str(sheet["length_m"]), "sheet_ids": [sheet["sheet_id"]]}
    ]} for row, sheet in zip((first, second), sheets, strict=True)]
    items = {str(item.id): item}
    request = ConfirmLinks(confirmed_by="Engineer", revision="fixture", lines=changes)
    actual = confirm_links([first, second], items, request)
    assert [row["decision"]["cad_link"]["parts"][0]["contributing_sheets"] for row in actual] == [[sheet] for sheet in sheets]
    changes[1]["parts"][0].update(split_quantity="4", sheet_ids=[sheets[0]["sheet_id"]])
    with pytest.raises(ValueError, match="phân bổ"):
        confirm_links([first, second], items, ConfirmLinks(confirmed_by="Engineer", revision="fixture", lines=changes))


@pytest.mark.parametrize("output", ["PRIVATE", "STATE"])
def test_export_uses_formulas_for_confirmed_link_quantities(output):
    from io import BytesIO
    from openpyxl import load_workbook
    from app.db.models import BoqItem, Drawing, Project, QuoteType, SystemCategory
    from app.services.cad_work_links import ConfirmLinks, confirm_links
    from app.services.excel_exporter import excel_exporter_service
    from app.services.work_list import project_quote_rows

    drawing = Drawing(id=uuid4(), floor_name="Tầng 1", filename="Takeoff.dxf")
    item = BoqItem(id=uuid4(), drawing_id=drawing.id, description="Ống D27", layer_name="Pipe", unit="m",
                   system_category=SystemCategory.PLUMBING, total_qty=Decimal(10), horizontal_qty=Decimal(10),
                   vertical_qty=Decimal(0), norm_code="UNMAPPED", market_material_price=Decimal(120),
                   sheet_breakdown=[{"sheet_id": str(uuid4()), "label": "S01", "length_m": 10}])
    original = line(brand="")
    payload = ConfirmLinks(confirmed_by="Engineer", revision="fixture",
                           lines=[{"line_id": original["id"], "parts": [{"cad_id": str(item.id)}]}])
    rows = confirm_links([original], {str(item.id): item}, payload)
    project = Project(name="Test", code="LINK", quote_type=QuoteType(output), province_code="79", work_list=rows)
    drawings = {drawing.id: drawing}
    boq = project_quote_rows(project, [item], drawings)
    workbook = load_workbook(BytesIO(excel_exporter_service.export_boq(project, boq, project.quote_type, drawings)))
    sources = workbook["Nguon CAD"]
    assert (sources["E2"].value, sources["G2"].value, sources["H2"].value) == ("S01", 10, "=G2")
    quantity_cell = "F5" if output == "PRIVATE" else "G5"
    assert workbook.worksheets[0][quantity_cell].value == "=SUM('Nguon CAD'!H2:H2)"
