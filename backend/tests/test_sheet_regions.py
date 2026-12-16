from decimal import Decimal
from math import pi
from pathlib import Path

import pytest
import ezdxf
from ezdxf.math import Matrix44

from app.services.cad_parser import CadParserService
from sheet_fixture import make_sheet_fixture


def test_no_frames_warns_that_whole_drawing_counts_are_used():
    path = Path(__file__).parent / "fixtures" / "bad_drawings" / "clean.dxf"
    parsed = CadParserService().parse_dxf_file(path)
    warning, = [w for w in parsed.warnings if w["code"] == "NO_SHEETS_DETECTED"]
    assert warning["severity"] == "warning"
    assert "trùng" in warning["message"]


def test_rotated_frames_clip_routes_and_deduplicate_at_local_positions(tmp_path):
    path = tmp_path / "rotated.dxf"
    make_sheet_fixture(path)
    doc = ezdxf.readfile(path)
    for entity in doc.modelspace():
        kind = entity.dxftype()
        if kind == "LWPOLYLINE":
            x = list(entity.get_points("xy"))[0][0]
        elif kind == "LINE":
            x = entity.dxf.start.x + 1000
        else:
            x = entity.dxf.insert.x
        origin = x // 18_000 * 18_000
        rotation = (0.32, 1.21, pi / 2, 0.0, 0.32)[int(origin // 18_000)]
        entity.transform(Matrix44.translate(-origin, 0, 0) @ Matrix44.z_rotate(rotation)
                         @ Matrix44.translate(origin * 2, 0, 0))
    doc.saveas(path)
    parsed = CadParserService().parse_dxf_file(path, block_rules={"SCOOTER": {"action": "ignore"}})
    assert len(parsed.sheets) == 5
    wc, = parsed.block_aggregates
    assert wc.quantity_count == 9
    pipe, = parsed.polyline_aggregates
    assert pipe.total_length_m == Decimal("28")


def test_printed_scale_formats_ignore_secondary_detail_scales(tmp_path):
    path = tmp_path / "printed-scales.dxf"
    doc = ezdxf.new()
    doc.units = 4
    model = doc.modelspace()
    for index, scale in enumerate(("1/300", "1:300", "TL 1/300", "TỈ LỆ: 1/300", "TỶ LỆ 1/300", "SCALE 1:300")):
        x = index * 150_000
        model.add_lwpolyline([(x, 0), (x+126_000, 0), (x+126_000, 89_100), (x, 89_100)], close=True)
        model.add_mtext(f"MẶT BẰNG TẦNG 2   {scale}    2层平面图   比例: 1/300",
                        dxfattribs={"insert": (x+1000, 1000), "char_height": 100})
        model.add_mtext("CHI TIẾT ĐƯỜNG ỐNG TL 1:25",
                        dxfattribs={"insert": (x+2000, 20_000), "char_height": 100})
    x = 900_000
    model.add_lwpolyline([(x, 0), (x+126_000, 0), (x+126_000, 89_100), (x, 89_100)], close=True)
    for text, y in (("MẶT BẰNG TẦNG 2", 1000), ("1/300", 1350), ("CHI TIẾT", 20_000), ("TL 1/25", 20_350)):
        model.add_mtext(text, dxfattribs={"insert": (x+1000, y), "char_height": 100})
    doc.saveas(path)
    parsed = CadParserService().parse_dxf_file(path)
    assert [sheet.scale_text for sheet in parsed.sheets] == ["1:300"] * 7
    assert [sheet.scale_denominator for sheet in parsed.sheets] == [300] * 7
    assert [sheet.detail_scale_denominators for sheet in parsed.sheets] == [[25]] * 7
    assert all(check["paper_format"] == "A3" and check["error_pct"] <= 1.05
               for check in parsed.stats["sheet_scales"])


def test_circles_on_pipe_layers_do_not_add_to_route_length(tmp_path):
    path = tmp_path / "circle.dxf"
    make_sheet_fixture(path)
    doc = ezdxf.readfile(path)
    doc.modelspace().add_circle((3000, 4000), 1000, dxfattribs={"layer": "ME_PIPE"})
    doc.saveas(path)
    parsed = CadParserService().parse_dxf_file(path)
    pipe, = parsed.polyline_aggregates
    assert pipe.total_length_m == Decimal("28")
    warning, = [w for w in parsed.warnings if w["code"] == "PIPE_CIRCLES_IGNORED"]
    assert warning["severity"] == "info"
    assert warning["layer"] == "ME_PIPE"
    assert warning["value"]["count"] == 1


def test_sheet_counts_exclude_detail_ignore_blocks_and_deduplicate(tmp_path):
    path = tmp_path / "sheets.dxf"
    make_sheet_fixture(path)
    parser = CadParserService()
    assert len(parser.parse_dxf_file(path).sheets) == 5
    parsed = parser.parse_dxf_file(path, block_rules={"SCOOTER": {"action": "ignore"}})
    assert sum(sheet.included for sheet in parsed.sheets) == 4
    detail, = [sheet for sheet in parsed.sheets if sheet.type_guess == "detail"]
    assert not detail.included
    wc, = parsed.block_aggregates
    assert wc.block_name == "WC"
    assert wc.quantity_count == 9
    assert len(wc.sheet_breakdown) == 4
    assert sum(row["count"] for row in wc.sheet_breakdown) == 9
    assert sum(row["saved_count"] for row in wc.sheet_breakdown) == 27
    warning, = [w for w in parsed.warnings if w["code"] == "REPEATED_ACROSS_SHEETS"]
    assert warning["block"] == "WC" and warning["value"]["saved_count"] == 27
    sheet_warning, = [w for w in parsed.warnings if w["code"] == "MULTIPLE_PLAN_VIEWS"]
    assert len(sheet_warning["value"]["sheets"]) == 4
    pipe, = parsed.polyline_aggregates
    assert pipe.total_length_m == Decimal("28")
    assert len(pipe.sheet_breakdown) == 4

    repeated = parser.parse_dxf_file(path, block_rules={"WC": {"deduplicate": False}})
    assert next(block.quantity_count for block in repeated.block_aggregates if block.block_name == "WC") == 36


def test_sheet_scale_checks_the_declared_unit_without_changing_it(tmp_path):
    path = tmp_path / "scale.dxf"
    make_sheet_fixture(path)
    doc = ezdxf.readfile(path)
    doc.units = 1
    for caption in doc.modelspace().query("MTEXT"):
        caption.text += " TL 1:50"
    doc.saveas(path)
    parser = CadParserService()
    suspect = parser.parse_dxf_file(path)
    assert suspect.unit_scale_to_m == 0.0254
    assert sum(w["code"] == "UNITS_SUSPECT" for w in suspect.warnings) == 4
    confirmed = parser.parse_dxf_file(path, confirmed_units=4)
    assert confirmed.unit_scale_to_m == 0.001
    assert not any(w["code"] == "UNITS_SUSPECT" for w in confirmed.warnings)


@pytest.mark.real_data
def test_bn_nuoc_sheet_fixture_counts():
    """Expectations from one project in REPORT.md and not proof of generality."""
    path = Path(__file__).resolve().parents[2] / "docs" / "dxf" / "NUOC 16.07.26.dxf"
    if not path.is_file():
        pytest.skip("Local BN NUOC DXF is unavailable")
    parsed = CadParserService().parse_dxf_file(path)
    counts = {}
    for block in parsed.block_aggregates:
        counts[block.block_name] = counts.get(block.block_name, 0) + block.quantity_count
    assert counts["xb"] + counts["MB DH 4T TC 220 co dien$0$XI"] == 10
    assert counts["CHAU333"] + counts["MB DH 4T TC 220 co dien$0$A$C744832C0"] == 7
    # REPORT.md identifies the paired LONG block as two rail shapes and TAY VIN as one.
    assert 2 * counts["LONG - PVT"] + counts["TAY VIN INOX KTKTKT"] == 3
