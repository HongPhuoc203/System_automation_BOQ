from decimal import Decimal
from pathlib import Path

import ezdxf

from app.services.cad_parser import CadParserService, decode_vietnamese_cad_text, sanitize_utf8_text


def test_cad_parser_counts_blocks_and_measures_polylines(tmp_path: Path) -> None:
    dxf_path = tmp_path / "sample_lighting_sockets.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # Millimeters

    doc.layers.add("E-LIGHT-FIXTURE")
    doc.layers.add("E-LIGHT-WIRE")
    doc.layers.add("E-SOCKET-DEV")
    frozen_layer = doc.layers.add("E-FROZEN-OLD")
    frozen_layer.freeze()

    blk_light = doc.blocks.new(name="LED_DOWNLIGHT_18W")
    blk_light.add_circle((0, 0), radius=150)

    blk_socket = doc.blocks.new(name="SOCKET_DOUBLE_16A")
    blk_socket.add_lwpolyline([(0, 0), (200, 0), (200, 100), (0, 100)], close=True)

    msp = doc.modelspace()

    # 3 lighting blocks in mm
    msp.add_blockref("LED_DOWNLIGHT_18W", (1000, 1000), dxfattribs={"layer": "E-LIGHT-FIXTURE"})
    msp.add_blockref("LED_DOWNLIGHT_18W", (3000, 1000), dxfattribs={"layer": "E-LIGHT-FIXTURE"})
    msp.add_blockref("LED_DOWNLIGHT_18W", (5000, 1000), dxfattribs={"layer": "E-LIGHT-FIXTURE"})
    msp.add_text("D1-18W", dxfattribs={"insert": (1200, 1200), "layer": "E-LIGHT-FIXTURE"})

    # 2 socket blocks
    msp.add_blockref("SOCKET_DOUBLE_16A", (1000, 4000), dxfattribs={"layer": "E-SOCKET-DEV"})
    msp.add_blockref("SOCKET_DOUBLE_16A", (4000, 4000), dxfattribs={"layer": "E-SOCKET-DEV"})
    msp.add_mtext("OC-2P+E 16A", dxfattribs={"insert": (1100, 4200), "layer": "E-SOCKET-DEV"})

    # Frozen block (must be ignored)
    msp.add_blockref("LED_DOWNLIGHT_18W", (9000, 9000), dxfattribs={"layer": "E-FROZEN-OLD"})

    # Lighting wire polyline: 4000mm + 2000mm = 6.0000m
    msp.add_lwpolyline(
        [(1000, 1000), (5000, 1000), (5000, 3000)],
        dxfattribs={"layer": "E-LIGHT-WIRE"},
    )
    msp.add_text("Cu/PVC 2x1.5 + D20", dxfattribs={"insert": (3000, 1100), "layer": "E-LIGHT-WIRE"})

    doc.saveas(dxf_path)

    parser = CadParserService()
    result = parser.parse_dxf_file(dxf_path)

    assert result.insunits == 4
    assert result.unit_scale_to_m == 0.001

    blocks_by_key = {(b.layer_name, b.block_name): b for b in result.block_aggregates}
    assert blocks_by_key[("E-LIGHT-FIXTURE", "LED_DOWNLIGHT_18W")].quantity_count == 3
    assert blocks_by_key[("E-LIGHT-FIXTURE", "LED_DOWNLIGHT_18W")].nearest_text == "D1-18W"
    assert blocks_by_key[("E-SOCKET-DEV", "SOCKET_DOUBLE_16A")].quantity_count == 2
    assert blocks_by_key[("E-SOCKET-DEV", "SOCKET_DOUBLE_16A")].nearest_text == "OC-2P+E 16A"

    polys_by_layer = {p.layer_name: p for p in result.polyline_aggregates}
    assert polys_by_layer["E-LIGHT-WIRE"].total_length_m == Decimal("6.0000")
    assert polys_by_layer["E-LIGHT-WIRE"].nearest_text == "Cu/PVC 2x1.5 + D20"


def test_cad_parser_filters_arch_layers_legends_and_prioritizes_attribs(tmp_path: Path) -> None:
    dxf_path = tmp_path / "real_world_cleanup.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4

    for lname in ("ME_HVAC_PIPE", "KT_TUONG", "A-DOOR", "AXIS_GRID", "DIM_100", "DD_SH1-MB nguon$0$KT-NetTruc"):
        doc.layers.add(lname)

    blk_fcu = doc.blocks.new(name="FCU_CASSETTE_14KW")
    blk_fcu.add_circle((0, 0), radius=300)
    blk_fcu.add_attdef("MODEL", insert=(0, 0), text="FCU-14KW")

    blk_title = doc.blocks.new(name="KHUNG_TEN_A1")
    blk_title.add_circle((0, 0), radius=100)

    msp = doc.modelspace()
    ins = msp.add_blockref("FCU_CASSETTE_14KW", (2000, 2000), dxfattribs={"layer": "ME_HVAC_PIPE"})
    ins.add_attrib("MODEL", "VRF-CASSETTE-14KW", insert=(2000, 2000))
    # Closer external text should be superseded by ATTRIB
    msp.add_text("NOISE_TEXT", dxfattribs={"insert": (2050, 2050), "layer": "ME_HVAC_PIPE"})

    # Title/legend block should be skipped
    msp.add_blockref("KHUNG_TEN_A1", (0, 0), dxfattribs={"layer": "ME_HVAC_PIPE"})

    # M&E pipe (10m) vs architectural walls/doors/dims (must be ignored)
    msp.add_lwpolyline([(0, 0), (10000, 0)], dxfattribs={"layer": "ME_HVAC_PIPE"})
    msp.add_lwpolyline([(0, 0), (50000, 0)], dxfattribs={"layer": "KT_TUONG"})
    msp.add_lwpolyline([(0, 0), (20000, 0)], dxfattribs={"layer": "A-DOOR"})
    msp.add_lwpolyline([(0, 0), (30000, 0)], dxfattribs={"layer": "AXIS_GRID"})
    msp.add_lwpolyline([(0, 0), (15000, 0)], dxfattribs={"layer": "DIM_100"})
    msp.add_lwpolyline([(0, 0), (25000, 0)], dxfattribs={"layer": "DD_SH1-MB nguon$0$KT-NetTruc"})

    doc.saveas(dxf_path)

    parser = CadParserService()
    assert parser.max_text_search_radius_m <= 1.5
    result = parser.parse_dxf_file(dxf_path)

    assert result.stats["legend_blocks_skipped"] == 1
    assert result.stats["ignored_arch_layers_count"] >= 4

    polys_by_layer = {p.layer_name: p for p in result.polyline_aggregates}
    assert list(polys_by_layer.keys()) == ["ME_HVAC_PIPE"]
    assert polys_by_layer["ME_HVAC_PIPE"].total_length_m == Decimal("10.0000")

    blocks_by_key = {(b.layer_name, b.block_name): b for b in result.block_aggregates}
    assert ("ME_HVAC_PIPE", "KHUNG_TEN_A1") not in blocks_by_key
    assert blocks_by_key[("ME_HVAC_PIPE", "FCU_CASSETTE_14KW")].nearest_text == "VRF-CASSETTE-14KW"
    assert blocks_by_key[("ME_HVAC_PIPE", "FCU_CASSETTE_14KW")].nearest_text_distance_m == 0.0


def test_decode_vietnamese_legacy_cad_fonts() -> None:
    # TCVN3 (.VnArial & Vietware VHARIAL.TTF / VNARIALN.TTF): "§Ìn chiÕu s¸ng" -> "Đèn chiếu sáng"
    assert decode_vietnamese_cad_text("§Ìn chiÕu s¸ng", ".VnArial") == "Đèn chiếu sáng"
    assert decode_vietnamese_cad_text("%%Uèng tho¸t n\xadíc", "VHAVAN.TTF") == "ống thoát nước"
    # Unicode Vietnamese on a VH*.TTF style must stay untouched
    assert decode_vietnamese_cad_text("MẶT BẰNG THANG MÁNG TẦNG 1", "VHREVU.TTF") == "MẶT BẰNG THANG MÁNG TẦNG 1"
    # VNI (VNI-Times): "Ñeøn chieáu saùng" -> "đèn chiếu sáng"
    assert decode_vietnamese_cad_text("Ñeøn chieáu saùng", "VNI-Times").lower() == "đèn chiếu sáng"
    # Valid Unicode (including uppercase Vietnamese) remains untouched
    assert decode_vietnamese_cad_text("Ống luồn dây PVC D20", "Arial") == "Ống luồn dây PVC D20"
    assert decode_vietnamese_cad_text("MÁY ĐIỀU HÒA KHÔNG KHÍ", "Arial") == "MÁY ĐIỀU HÒA KHÔNG KHÍ"


def test_sanitize_utf8_decodes_dxf_escapes_and_strips_surrogates() -> None:
    raw_layer = r"1. \U+1ED0NG \U+0110\U+1ED2NG %%C15.9" + "\udc8f"
    cleaned = sanitize_utf8_text(raw_layer)
    assert cleaned == "1. ỐNG ĐỒNG Ø15.9"
    # Must be strictly UTF-8 encodable (safe for Postgres & JSON)
    cleaned.encode("utf-8", errors="strict")
