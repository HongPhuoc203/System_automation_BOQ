import ezdxf
import pytest

from app.services.cad_parser import CadParserService
from outline_fixture import make_outline_fixture


@pytest.mark.parametrize("scope_rules", [
    {("layer", "CAD_OUTLINES"): True},
    {("block", "LINE_CASSETTE"): True, ("block", "BEND_HOST"): True},
])
def test_outlines_measure_transformed_runs_and_elbow_only_when_selected(tmp_path, scope_rules):
    path = tmp_path / "outlines.dxf"
    make_outline_fixture(path)
    parser = CadParserService()
    default = parser.parse_dxf_file(path)
    assert not default.polyline_aggregates

    measured = parser.parse_dxf_file(path, outline_rules=scope_rules)
    assert {item.block_name: item.quantity_count for item in measured.block_aggregates} == {
        item.block_name: item.quantity_count for item in default.block_aggregates
    }
    parts = {part["outline_source_block"]: part for row in measured.polyline_aggregates for part in row.sheet_breakdown}
    assert set(parts) == {"LINE_CASSETTE", "BEND_HOST"}
    straight, = parts["LINE_CASSETTE"]["outline_widths"]
    assert straight["width_mm"] == 100
    assert straight["raw_outline_count"] == 4
    assert straight["retained_outline_count"] == 2
    assert [source["estimated_length_m"] for source in straight["sources"] if source["retained"]] == pytest.approx([4, 4], rel=.02)
    bend, = parts["BEND_HOST"]["outline_widths"]
    assert bend["estimated_length_m"] == pytest.approx(5, rel=.02)
    assert bend["sources"][0]["depth"] == 2
    assert sum(w["code"] == "BLOCK_OUTLINE_ESTIMATE" for w in measured.warnings) == 2


def test_outline_inside_frame_counts_when_its_insert_origin_is_outside(tmp_path):
    path = tmp_path / "outside-origin.dxf"
    make_outline_fixture(path)
    doc = ezdxf.readfile(path)
    model = doc.modelspace()
    for insert in list(model.query("INSERT")):
        model.delete_entity(insert)
    block = doc.blocks.new("REMOTE_ORIGIN")
    block.add_lwpolyline([(2000, 0), (6000, 0), (6000, 100), (2000, 100)], close=True)
    model.add_blockref("REMOTE_ORIGIN", (-1000, 4000), dxfattribs={"layer": "CAD_OUTLINES"})
    doc.saveas(path)
    measured = CadParserService().parse_dxf_file(path, outline_rules={("block", "REMOTE_ORIGIN"): True})
    route, = measured.polyline_aggregates
    assert float(route.total_length_m) == pytest.approx(4)
    assert not any(w["code"] == "EMPTY_RESULT" for w in measured.warnings)
