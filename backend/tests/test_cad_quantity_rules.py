import ezdxf
import pytest
from decimal import Decimal

from app.services.cad_parser import CadParserService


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
