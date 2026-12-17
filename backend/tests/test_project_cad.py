from decimal import Decimal
from asyncio import run
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import ezdxf
import pytest
from fastapi import HTTPException

from app.api.v1.endpoints.boq import cad_export_override, require_project_repeat_review
from app.db.models import BoqItem, Drawing, DrawingStatus
from app.services.cad_parser import CadParserService


def fixture(path, origin, offset=0):
    doc = ezdxf.new()
    doc.units = 4
    model = doc.modelspace()
    doc.layers.new("FRAME")
    doc.layers.new("ME_DEVICE")
    doc.blocks.new("WC").add_circle((0, 0), 30)
    model.add_lwpolyline([(origin, 0), (origin + 14000, 0), (origin + 14000, 10000), (origin, 10000)],
                         close=True, dxfattribs={"layer": "FRAME"})
    model.add_mtext("MẶT BẰNG TẦNG 1", dxfattribs={"insert": (origin + 1000, 1000), "char_height": 100})
    for index in range(9):
        model.add_blockref("WC", (origin + 2000 + offset + index * 500, 3000), dxfattribs={"layer": "ME_DEVICE"})
    doc.saveas(path)


def records(tmp_path, offset):
    drawings, items = {}, []
    for filename, origin, displacement in (("DIEN.dxf", 0, 0), ("NUOC.dxf", 20000, offset)):
        path = tmp_path / filename
        fixture(path, origin, displacement)
        parsed = CadParserService().parse_dxf_file(path, confirmed_units=4)
        block, = parsed.block_aggregates
        drawing = Drawing(id=uuid4(), filename=filename, floor_name="Tầng 1", status=DrawingStatus.CALCULATED,
                          units_confirmed=4, parse_summary=parsed.stats, warnings=parsed.warnings)
        drawings[drawing.id] = drawing
        items.append(BoqItem(id=uuid4(), drawing_id=drawing.id, layer_name=block.layer_name, block_name=block.block_name,
                             total_qty=Decimal(block.quantity_count), sheet_breakdown=block.sheet_breakdown, unit="cái"))
    return drawings, items


def test_parser_records_all_retained_frame_relative_positions(tmp_path):
    _, items = records(tmp_path, 10)
    assert all(len(item.sheet_breakdown[0].get("count_positions_m", [])) == 9 for item in items)


@pytest.mark.parametrize("offset, rules, expected_saved, expected_review", [
    (10, {"wc": {"device_class": "plumbing"}}, 9, False),
    (10, {"wc": {"device_class": "plumbing", "allowed_disciplines": ["plumbing", "electrical"]}}, 9, True),
    (10, {}, 9, True),
    (200, {}, 0, False),
])
def test_project_fixture_accounting(tmp_path, offset, rules, expected_saved, expected_review):
    from app.services.project_cad import project_fixture_accounting

    drawings, items = records(tmp_path, offset)
    reductions, reviews = project_fixture_accounting(drawings, items, rules, {})
    assert sum(part["count"] for parts in reductions.values() for part in parts) == expected_saved
    assert bool(reviews) is expected_review
    if reviews:
        review, = reviews
        assert review["code"] == "REPEATED_ACROSS_DRAWINGS"
        assert {member["drawing_id"] for member in review["members"]} == {str(key) for key in drawings}
        with pytest.raises(HTTPException) as error:
            require_project_repeat_review(reviews)
        assert error.value.status_code == 409
        assert error.value.detail["code"] == "CAD_PROJECT_REVIEW_PENDING"
        kept, pending = project_fixture_accounting(drawings, items, rules, {review["id"]: "keep_both"})
        assert kept == {} and pending == []
        owner = review["members"][-1]["drawing_id"]
        kept_one, pending = project_fixture_accounting(drawings, items, rules, {review["id"]: owner})
        assert not pending
        assert {item.id for item in items if str(item.drawing_id) != owner} == set(kept_one)


def test_project_mismatch_is_weighted_and_can_trigger_when_individuals_pass():
    from app.services.cad_warnings import project_domain_warning

    drawings = [SimpleNamespace(id=uuid4(), warnings=[], parse_summary={"domain_content": counts}) for counts in (
        {"total": 1000, "me": 0, "architecture": 645},
        {"total": 20, "me": 2, "architecture": 20},
    )]
    warning = project_domain_warning(drawings)
    assert warning["code"] == "DOMAIN_MISMATCH"
    assert warning["severity"] == "error"
    assert warning["value"]["me_share"] == pytest.approx(2 / 1020, abs=0.00005)
    by_id = {drawing.id: drawing for drawing in drawings}
    with pytest.raises(HTTPException) as error:
        run(cad_export_override(AsyncMock(), uuid4(), by_id, [], "project_excel", None))
    assert error.value.status_code == 409
    assert error.value.detail["drawings"][0]["warnings"] == [warning]
    override = run(cad_export_override(AsyncMock(), uuid4(), by_id, [], "project_excel", "Engineer"))
    assert override.confirmed_by == "Engineer"
    assert override.warnings[0]["warnings"] == [warning]


def test_position_matching_can_reassign_an_earlier_pair():
    from app.services.project_cad import matching_positions

    assert matching_positions([(0.015, 0), (0, 0)], [(0.01, 0), (0.03, 0)])
    assert not matching_positions([(0, 0), (0, 0)], [(0.01, 0), (0.03, 0)])


def test_legacy_rows_with_missing_positions_are_withheld_until_recount(tmp_path):
    from app.services.project_cad import project_fixture_accounting

    drawings, items = records(tmp_path, 200)
    reductions, reviews = project_fixture_accounting(drawings, items, {}, {})
    assert reductions == {} and reviews == []
    del items[0].sheet_breakdown[0]["count_positions_m"]
    reductions, reviews = project_fixture_accounting(drawings, items, {}, {})
    review, = reviews
    assert review["code"] == "CAD_RECOUNT_REQUIRED"
    assert all(reductions[item.id][0]["reason"] == "recount_required" for item in items)
