import ezdxf
import pytest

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
