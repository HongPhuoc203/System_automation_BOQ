import ezdxf
import pytest
from decimal import Decimal
from unittest.mock import Mock

from app.db.models import BoqItem, Project, QuoteType
from app.services.cad_parser import CadParserService
from app.services.calculator import BoqCalculatorService, QuantityCalcResult


@pytest.mark.parametrize("item_name, winner, rule", [
    ("Công tắc đơn", "S03", "discipline_match"),
    ("Thiết bị HVAC", "S01", "no_matching_sheet"),
    (None, "S01", "unknown_device_class"),
])
def test_repeated_placement_retains_the_best_discipline_with_trace(tmp_path, item_name, winner, rule):
    path = tmp_path / "discipline.dxf"
    doc = ezdxf.new()
    doc.units = 4
    model = doc.modelspace()
    doc.layers.new("FRAME")
    doc.layers.new("DEVICES")
    doc.blocks.new("SYMBOL_012").add_circle((0, 0), 30)
    handles = []
    for index, discipline in enumerate(("MÁNG CÁP", "CHIẾU SÁNG", "CÔNG TẮC")):
        x = index * 18_000
        model.add_lwpolyline([(x, 0), (x + 14_000, 0), (x + 14_000, 10_000), (x, 10_000)],
                             close=True, dxfattribs={"layer": "FRAME"})
        model.add_mtext(f"MẶT BẰNG {discipline} TẦNG 1", dxfattribs={"insert": (x+1000, 1000), "char_height": 100})
        handles.append(model.add_blockref("SYMBOL_012", (x+2000, 3000), dxfattribs={"layer": "DEVICES"}).dxf.handle)
    doc.saveas(path)

    mapping = {"SYMBOL_012": {"action": "map", "item_name": item_name}} if item_name else {}
    result = CadParserService().parse_dxf_file(path, block_rules=mapping)
    item, = result.block_aggregates
    assert item.quantity_count == 1
    assert {row["label"]: row["count"] for row in item.sheet_breakdown} == {
        sheet: int(sheet == winner) for sheet in ("S01", "S02", "S03")
    }
    decisions = [decision for row in item.sheet_breakdown for decision in row["dedup_decisions"]]
    assert {decision["source_handle"] for decision in decisions} == set(handles)
    assert {decision["winner_handle"] for decision in decisions} == {handles[int(winner[-1]) - 1]}
    assert {decision["rule"] for decision in decisions} == {rule}
    assert any(warning["code"] == "CAD_DEDUP_DISCIPLINE_REVIEW" for warning in result.warnings) == (rule != "discipline_match")
    if item_name is None:
        assert sum(part["unclassified_plan_count"] for part in item.sheet_breakdown) == 1
        assert all(part["unclassified_plan_rule"] == "included_plan_floor_dedup" for part in item.sheet_breakdown)
        assert {h for part in item.sheet_breakdown for h in part["unclassified_retained_handles"]} == {handles[0]}
        assert any(w["code"] == "UNCLASSIFIED_PLAN_TAKEOFF" and w["block"] == item.block_name for w in result.warnings)
    else:
        assert all("unclassified_plan_count" not in part for part in item.sheet_breakdown)


def test_unclassified_plan_fallback_still_withholds_high_count_and_excluded_layers(tmp_path):
    path = tmp_path / "unclassified-withheld.dxf"
    from sheet_fixture import make_sheet_fixture

    make_sheet_fixture(path)
    doc = ezdxf.readfile(path)
    doc.blocks.new("NUMEROUS").add_circle((0, 0), 30)
    doc.layers.new("A-DECORATION")
    model = doc.modelspace()
    for index in range(101):
        model.add_blockref("NUMEROUS", (2000 + index * 40, 8000), dxfattribs={"layer": "ME_DEVICE"})
    model.add_blockref("NUMEROUS", (4_000, 5_000), dxfattribs={"layer": "A-DECORATION"})
    model.add_blockref("WC", (4_000, 5_000), dxfattribs={"layer": "A-DECORATION"})
    doc.saveas(path)
    result = CadParserService().parse_dxf_file(path)
    assert not any(row.block_name == "NUMEROUS" or row.layer_name == "A-DECORATION" for row in result.block_aggregates)
    assert any(w["code"] == "UNMAPPED_HIGH_COUNT_BLOCK" and w["block"] == "NUMEROUS" and w["value"]["count"] == 101
               for w in result.warnings)


@pytest.mark.parametrize("second, merged", [
    ([(2000, 3000.5), (6000, 3000.5)], 4),
    ([(4000, 3000), (8000, 3000)], 6),
    ([(2000, 3002), (6000, 3002)], 8),
])
def test_route_overlap_keeps_raw_by_default_and_reports_both_values(tmp_path, second, merged):
    path = tmp_path / "routes.dxf"
    doc = ezdxf.new()
    doc.units = 4
    model = doc.modelspace()
    doc.layers.new("ME_ROUTE")
    doc.layers.new("FRAME")
    model.add_lwpolyline([(0, 0), (14_000, 0), (14_000, 10_000), (0, 10_000)], close=True,
                         dxfattribs={"layer": "FRAME"})
    model.add_mtext("MẶT BẰNG TẦNG 1", dxfattribs={"insert": (1000, 1000), "char_height": 100})
    handles = [model.add_lwpolyline(points, dxfattribs={"layer": "ME_ROUTE"}).dxf.handle
               for points in ([(2000, 3000), (6000, 3000)], second)]
    doc.saveas(path)

    parser = CadParserService()
    result = parser.parse_dxf_file(path)
    route, = result.polyline_aggregates
    breakdown, = route.sheet_breakdown
    assert route.total_length_m == Decimal(8)
    assert breakdown["raw_length_m"] == 8
    assert breakdown["merged_length_m"] == merged
    assert breakdown["overlapped_length_m"] == 8 - merged
    assert breakdown["length_rule"] == "raw"
    warnings = [w for w in result.warnings if w["code"] == "OVERLAPPING_ROUTE_SEGMENTS"]
    assert bool(warnings) == (merged != 8)
    if warnings:
        assert warnings[0]["value"]["overlapped_length_m"] == 8 - merged
        assert set(warnings[0]["value"]["source_handles"]) == set(handles)

    applied = parser.parse_dxf_file(path, merged_route_layers={"ME_ROUTE"})
    route, = applied.polyline_aggregates
    assert route.total_length_m == Decimal(merged)
    assert route.sheet_breakdown[0]["length_rule"] == "merged"


@pytest.mark.parametrize("shape", ["jitter", "irregular", "notes"])
def test_schedule_reader_recovers_explicit_cells_or_preserves_raw_text(tmp_path, shape):
    path = tmp_path / "schedule.dxf"
    doc = ezdxf.new()
    doc.units = 4
    doc.layers.new("FRAME")
    model = doc.modelspace()
    model.add_lwpolyline([(0, 0), (14_000, 0), (14_000, 10_000), (0, 10_000)], close=True,
                         dxfattribs={"layer": "FRAME"})
    model.add_mtext("MẶT BẰNG TẦNG 1", dxfattribs={"insert": (1000, 1000), "char_height": 100})
    if shape != "notes":
        model.add_text("BẢNG THỐNG KÊ ĐƯỜNG ỐNG", dxfattribs={"insert": (1900, 8400), "height": 100})
    fixture = [("STT", "Đường kính", "Chiều dài", "ĐVT"), ("1", "Ø22", "12,75", "m"), ("2", "Ø32", "8", "m")]
    if shape == "notes":
        fixture = [("Lắp treo", "Cao độ", "Theo bản vẽ", "Kiểm tra"), ("1", " chú ý", "12", "m"), ("2", "Ø32", "8", "m")]
    quantity_handles = []
    for row, values in enumerate(fixture):
        for column, value in enumerate(values):
            x = 1800 + column * 1500 + ((column + row) % 3 - 1) * 8
            y = 8000 - row * 400 + ((column + 2 * row) % 3 - 1) * 12
            if shape == "irregular" and row and column == 2:
                x += 550
            entity = model.add_text(value, dxfattribs={"insert": (x, y), "height": 100})
            if row and column == 2:
                quantity_handles.append(entity.dxf.handle)
    doc.saveas(path)

    result = CadParserService().parse_dxf_file(path)
    tables = result.schedules
    if shape == "notes":
        assert tables == []
        return
    table, = tables
    assert table["sheet_id"] == str(result.sheets[0].id)
    if shape == "irregular":
        assert table["confidence"] == "low" and table["rows"] == []
        assert set(quantity_handles) <= {cell["handle"] for cell in table["raw_cells"]}
        assert any(warning["code"] == "CAD_SCHEDULE_UNCERTAIN" for warning in result.warnings)
    else:
        assert table["confidence"] == "high"
        assert [cell["text"] for cell in table["header"]] == list(fixture[0])
        assert table["numeric_columns"] == [2]
        quantities = [row["cells"][2] for row in table["rows"]]
        assert [(cell["value"], cell["unit"], cell["handle"]) for cell in quantities] == [
            ("12.75", "m", quantity_handles[0]), ("8", "m", quantity_handles[1]),
        ]


def test_schedule_quantity_is_opt_in_and_reverts_to_measured_when_stale():
    measured = QuantityCalcResult(Decimal(10), Decimal(2), Decimal(12), "10 + 2")
    project = Project(quote_type=QuoteType.PRIVATE)
    item = BoqItem(description="Synthetic pipe", unit="m", horizontal_qty=Decimal(10), vertical_qty=Decimal(2),
                   total_qty=Decimal(12), cad_schedule_reference={"value": "20", "use_schedule": False, "sheet": "S01"})

    def refresh():
        BoqCalculatorService.refresh_boq_quantities(Mock(), item, project, measured)
        assert item.horizontal_qty + item.vertical_qty == Decimal(12)
        assert not item.has_manual_quantity

    refresh()
    assert item.total_qty == Decimal(12)
    item.cad_schedule_reference = {**item.cad_schedule_reference, "use_schedule": True}
    refresh()
    assert item.total_qty == Decimal(20)
    refresh()
    assert item.total_qty == Decimal(20)
    item.cad_schedule_reference = {**item.cad_schedule_reference, "stale": True}
    refresh()
    assert item.total_qty == Decimal(12)
