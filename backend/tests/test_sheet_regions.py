from decimal import Decimal
from pathlib import Path

import pytest

from app.services.cad_parser import CadParserService
from sheet_fixture import make_sheet_fixture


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
    pipe, = parsed.polyline_aggregates
    assert pipe.total_length_m == Decimal("28")
    assert len(pipe.sheet_breakdown) == 4

    repeated = parser.parse_dxf_file(path, block_rules={"WC": {"deduplicate": False}})
    assert next(block.quantity_count for block in repeated.block_aggregates if block.block_name == "WC") == 36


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
