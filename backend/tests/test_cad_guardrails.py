from dataclasses import asdict
from datetime import date, datetime, timezone
from decimal import Decimal
from math import hypot
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import uuid4

import ezdxf
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import boq, drawings
from app.db.models import BoqItem, Drawing, EntityType, ExtractedEntity, NormCatalog, Project, QuoteType, Sheet
from app.db.session import get_async_db
from app.services.cad_parser import CadParserService
from app.services.dwg_converter import DwgConversionError
from app.workers import tasks
from sheet_fixture import make_sheet_fixture


FIXTURES = Path(__file__).parent / "fixtures" / "bad_drawings"


@pytest.fixture
def api():
    db = AsyncMock()
    db.add = Mock()
    app = FastAPI()
    app.include_router(drawings.router)
    app.include_router(boq.router)
    app.dependency_overrides[get_async_db] = lambda: db
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, db


def preview(client, name):
    return client.post("/drawings/parse-preview", files={"file": (name, (FIXTURES / name).read_bytes())})


def test_mixed_layers_flag_counted_runs_and_skipped_devices(api):
    result = preview(api[0], "mixed_layers.dxf").json()
    warnings = {warning["layer"]: warning["value"] for warning in result["warnings"]
                if warning["code"] == "LAYER_ZERO_OR_SUSPECT"}
    assert warnings["0"]["counted_length_m"] == 40
    assert warnings["WALL_LIGHT"]["skipped_devices"] == 5
    assert warnings["KT_DEN"]["skipped_devices"] == 3
    assert result["stats"]["total_polyline_length_m"] == 70


def test_nested_blocks_warn_without_expanding(api):
    result = preview(api[0], "nested_blocks.dxf").json()
    warning, = [entry for entry in result["warnings"] if entry["code"] == "UNEXPANDED_BLOCKS"]
    assert warning["block"] == "CAN_HO_DIEN_HINH_A"
    assert warning["value"]["insertions"] == 2
    assert len(result["blocks"]) == 1
    assert result["polylines"] == []


def test_exploded_dashes_report_internal_gaps(api):
    result = preview(api[0], "exploded_dashes.dxf").json()
    warning, = [entry for entry in result["warnings"] if entry["code"] == "EXPLODED_DASHED"]
    assert warning["value"]["estimated_shortfall_m"] == pytest.approx(3.8)
    assert result["polylines"][0]["total_length_m"] == 6


def test_duplicates_report_extra_counts_and_length_without_deleting(api):
    result = preview(api[0], "duplicate_geometry.dxf").json()
    duplicates = {warning["layer"]: warning["value"] for warning in result["warnings"]
                  if warning["code"] == "DUPLICATE_GEOMETRY"}
    assert duplicates["ME_WIRE"] == {"duplicate_count": 1, "extra_length_m": 10.0}
    assert duplicates["ME_SOCKET"] == {"duplicate_count": 1, "extra_device_count": 1}
    assert result["blocks"][0]["quantity_count"] == 2
    assert result["polylines"][0]["total_length_m"] == 20


@pytest.mark.parametrize(("name", "declared_length"), [
    ("metres_declared_mm.dxf", 0.025),
    ("mm_declared_inches.dxf", 254),
])
def test_unframed_units_keep_the_declared_scale_pending_confirmation(api, name, declared_length):
    response = preview(api[0], name)
    assert response.status_code == 200
    result = response.json()
    assert not any(entry["code"] == "UNITS_SUSPECT" for entry in result["warnings"])
    assert result["polylines"][0]["total_length_m"] == declared_length


def test_corrupt_dxf_preview_and_upload_return_422(api, caplog):
    client, db = api
    db.get.return_value = Project(id=uuid4())
    response = preview(client, "corrupted.dxf")
    assert response.status_code == 422
    assert "Không đọc được" in response.json()["detail"]
    response = client.post("/drawings/upload", data={"project_id": str(db.get.return_value.id)},
                           files={"file": ("corrupted.dxf", (FIXTURES / "corrupted.dxf").read_bytes())})
    assert response.status_code == 422
    assert "Không đọc được" in response.json()["detail"]
    assert any(record.exc_info for record in caplog.records)
    db.add.assert_not_called()


def test_dwg_conversion_failure_returns_422(api, monkeypatch):
    monkeypatch.setattr(drawings, "convert_dwg_to_dxf", Mock(side_effect=DwgConversionError("converter failed")), raising=False)
    response = api[0].post("/drawings/parse-preview", files={"file": ("broken.dwg", b"AC1032")})
    assert response.status_code == 422
    assert "Không đọc được" in response.json()["detail"]
    assert "converter failed" not in response.text


def test_architecture_only_is_domain_mismatch_and_empty_result(api):
    response = preview(api[0], "architecture_only.dxf")
    assert response.status_code == 200
    warnings = {entry["code"]: entry["severity"] for entry in response.json()["warnings"]}
    assert warnings["DOMAIN_MISMATCH"] == "error"
    assert warnings["EMPTY_RESULT"] == "warning"


def test_clean_framed_drawing_has_no_warnings(api, tmp_path):
    doc = ezdxf.readfile(FIXTURES / "clean.dxf")
    doc.modelspace().add_lwpolyline([(-1000, -1000), (13_000, -1000), (13_000, 9000), (-1000, 9000)],
                                    close=True, dxfattribs={"layer": "FRAME"})
    doc.modelspace().add_mtext("MẶT BẰNG TẦNG 1", dxfattribs={"insert": (100, 100)})
    path = tmp_path / "clean-frame.dxf"
    doc.saveas(path)
    response = api[0].post("/drawings/parse-preview", files={"file": (path.name, path.read_bytes())})
    assert response.status_code == 200
    assert response.json()["warnings"] == []


def test_unrelated_far_entities_do_not_make_clean_units_suspect(api, tmp_path):
    doc = ezdxf.readfile(FIXTURES / "clean.dxf")
    for x, y in ((-3_000_000, 1_000_000), (4_000_000, -2_000_000), (7_000_000, 5_000_000)):
        doc.modelspace().add_line((x, y), (x + 1000, y), dxfattribs={"layer": "ME_WIRE"})
    path = tmp_path / "stray_entities.dxf"
    doc.saveas(path)
    response = api[0].post("/drawings/parse-preview", files={"file": (path.name, path.read_bytes())})
    assert response.status_code == 200
    result = response.json()
    assert [w["code"] for w in result["warnings"]] == ["NO_SHEETS_DETECTED"]
    assert result["unit_scale_to_m"] == 0.001
    assert result["polylines"][0]["total_length_m"] == 15


def test_unframed_density_groups_do_not_create_plans(api, tmp_path):
    doc = ezdxf.new()
    doc.units = 4
    doc.layers.new("ME_WIRE")
    modelspace = doc.modelspace()
    for origin in (0, 4_000_000):
        for column in range(4):
            for row in range(4):
                x, y = origin + column * 1000, row * 1000
                modelspace.add_line((x, y), (x + 900, y + 600), dxfattribs={"layer": "ME_WIRE"})
    path = tmp_path / "separate_views.dxf"
    doc.saveas(path)
    response = api[0].post("/drawings/parse-preview", files={"file": (path.name, path.read_bytes())})
    assert response.status_code == 200
    result = response.json()
    assert [w["code"] for w in result["warnings"]] == ["NO_SHEETS_DETECTED"]
    assert result["sheets"] == []
    assert result["polylines"][0]["segment_count"] == 32
    assert result["polylines"][0]["total_length_m"] == pytest.approx(32 * hypot(0.9, 0.6), abs=0.0001)


def test_short_touching_lines_are_not_exploded_dashes(api, tmp_path):
    doc = ezdxf.new()
    doc.units = 4
    doc.layers.new("ME_WIRE")
    for index in range(20):
        doc.modelspace().add_line((index * 300, 0), ((index + 1) * 300, 0), dxfattribs={"layer": "ME_WIRE"})
    path = tmp_path / "touching.dxf"
    doc.saveas(path)
    response = api[0].post("/drawings/parse-preview", files={"file": (path.name, path.read_bytes())})
    assert [w["code"] for w in response.json()["warnings"]] == ["NO_SHEETS_DETECTED"]


def drawing_row(**overrides):
    now = datetime.now(timezone.utc)
    values = dict(id=uuid4(), project_id=uuid4(), floor_name="Tầng 1", filename="metres_declared_mm.dxf",
                  file_format="DXF", raw_s3_key="raw", status="CALCULATED", insunits=4,
                  unit_scale_to_m=Decimal("0.001"), elevation_config={}, parse_summary={}, created_at=now, updated_at=now)
    return Drawing(**(values | overrides))


def boq_row(drawing, **overrides):
    values = dict(id=uuid4(), drawing_id=drawing.id, system_category="LIGHTING", layer_name="ME_WIRE",
                  description="Dây", norm_code="UNMAPPED", mapping_source="UNMAPPED", unit="m",
                  horizontal_qty=Decimal("0.025"), total_qty=Decimal("0.025"), vertical_qty=Decimal(0),
                  market_material_price=Decimal(0), market_labor_price=Decimal(0),
                  material_cost_state=Decimal(0), labor_cost_state=Decimal(0), machine_cost_state=Decimal(0),
                  material_cost=Decimal(0), labor_cost=Decimal(0), machine_cost=Decimal(0), total_cost=Decimal(0),
                  is_approved=False)
    return BoqItem(**(values | overrides))


def test_worker_persists_warnings_visible_in_drawing_status(api, monkeypatch):
    client, api_db = api
    drawing = drawing_row(filename="architecture_only.dxf")
    worker_db = MagicMock()
    worker_db.get.side_effect = lambda model, _key: {Drawing: drawing, Project: Project(cad_merged_route_layers=[])}[model]
    monkeypatch.setattr(tasks, "SyncSessionLocal", MagicMock())
    tasks.SyncSessionLocal.return_value.__enter__.return_value = worker_db
    monkeypatch.setattr(tasks.storage_service, "download_to_file",
                        lambda key, path: path.write_bytes((FIXTURES / drawing.filename).read_bytes()))
    monkeypatch.setattr(tasks.storage_service, "upload_json", Mock())
    monkeypatch.setattr(tasks.map_and_calculate_boq_task, "delay", Mock(return_value=Mock(id="test-task")))
    tasks.process_cad_drawing_task.run(str(drawing.id))
    api_db.get.return_value = drawing
    response = client.get(f"/drawings/{drawing.id}/status")
    assert response.status_code == 200
    assert response.json()["warnings"][0]["code"] == "DOMAIN_MISMATCH"
    assert response.json()["units_confirmed"] is None


def test_confirming_units_remeasures_existing_boq(api, monkeypatch):
    client, db = api
    drawing = drawing_row()
    project = Project(id=drawing.project_id, quote_type=QuoteType.PRIVATE, province_code="79", pricing_date=date(2026, 12, 12))
    entity = ExtractedEntity(id=uuid4(), layer_name="ME_WIRE", entity_type=EntityType.POLYLINE,
                             length_m=Decimal("0.025"), quantity_count=1, geometry_meta={}, attributes={})
    item = boq_row(drawing, extracted_entity_id=entity.id, market_material_price=Decimal(10))
    manual = boq_row(drawing, extracted_entity_id=entity.id, total_qty=Decimal(30),
                     calculation_formula="Chỉnh tay tổng khối lượng = 30", market_material_price=Decimal(10))
    db.get.side_effect = lambda model, key, **kwargs: {Drawing: drawing, Project: project}.get(model)
    db.scalars.side_effect = [[entity], [item, manual]]
    db.run_sync.side_effect = lambda op, **kwargs: op(None, **kwargs)
    monkeypatch.setattr(drawings.storage_service, "download_to_file",
                        lambda key, path: path.write_bytes((FIXTURES / drawing.filename).read_bytes()))
    monkeypatch.setattr(drawings.storage_service, "upload_json", Mock())
    response = client.patch(f"/drawings/{drawing.id}/units", json={"units_confirmed": 6})
    assert response.status_code == 200, response.text
    assert response.json()["units_confirmed"] == 6
    assert [w["code"] for w in response.json()["warnings"]] == ["NO_SHEETS_DETECTED"]
    assert entity.length_m == item.horizontal_qty == item.total_qty == 25
    assert item.material_cost == 250
    assert manual.horizontal_qty == 25
    assert manual.total_qty == 30
    assert manual.market_material_price == 10


def test_confirming_sheet_units_refreshes_deduplicated_device_counts(api, monkeypatch, tmp_path):
    client, db = api
    path = tmp_path / "near_repeats.dxf"
    make_sheet_fixture(path)
    doc = ezdxf.readfile(path)
    for insert in doc.modelspace().query("INSERT"):
        x, y, z = insert.dxf.insert
        if insert.dxf.name == "WC" and 18_000 < x < 72_000:
            insert.dxf.insert = (x + 10, y, z)
    doc.saveas(path)

    drawing = drawing_row(filename=path.name)
    rules = {"SCOOTER": {"action": "ignore"}}
    parsed = CadParserService().parse_dxf_file(path, drawing_id=drawing.id, block_rules=rules)
    wc, = parsed.block_aggregates
    pipe, = parsed.polyline_aggregates
    assert wc.quantity_count == 9
    drawing.parse_summary = parsed.stats
    project = Project(id=drawing.project_id, quote_type=QuoteType.PRIVATE, province_code="79", pricing_date=date(2026, 12, 12))
    device = ExtractedEntity(id=uuid4(), layer_name=wc.layer_name, block_name=wc.block_name, entity_type=EntityType.BLOCK,
                             length_m=Decimal(0), quantity_count=9, geometry_meta={}, attributes={})
    line = ExtractedEntity(id=uuid4(), layer_name=pipe.layer_name, entity_type=EntityType.POLYLINE,
                           length_m=pipe.total_length_m, quantity_count=pipe.segment_count, geometry_meta={}, attributes={})
    item = boq_row(drawing, extracted_entity_id=device.id, layer_name=device.layer_name, block_name=device.block_name,
                   horizontal_qty=Decimal(9), total_qty=Decimal(9), market_material_price=Decimal(10), is_approved=True)
    db.get.side_effect = lambda model, key, **kwargs: {Drawing: drawing, Project: project}.get(model)
    stored_sheets = [Sheet(drawing_id=drawing.id, **asdict(sheet)) for sheet in parsed.sheets]
    db.scalars.side_effect = [stored_sheets, [Mock(block_name="scooter", cad_block_rule=rules["SCOOTER"])], [],
                              [device, line], [item]]
    db.run_sync.side_effect = lambda op, **kwargs: op(None, **kwargs)
    monkeypatch.setattr(drawings.storage_service, "download_to_file", lambda key, target: target.write_bytes(path.read_bytes()))
    monkeypatch.setattr(drawings.storage_service, "upload_json", Mock())
    response = client.patch(f"/drawings/{drawing.id}/units", json={"units_confirmed": 1})
    assert response.status_code == 200, response.text
    assert sum(row["count"] for row in item.sheet_breakdown) == 18
    assert device.quantity_count == item.horizontal_qty == item.total_qty == 18
    assert item.material_cost == 180
    assert item.is_approved is False


def test_review_flag_uses_drawing_units_and_warning_scope(api, monkeypatch):
    client, db = api
    drawing = drawing_row()
    drawing.units_confirmed = None
    drawing.warnings = [{"code": "LAYER_ZERO_OR_SUSPECT", "severity": "warning", "layer": "ME_WIRE",
                         "message": "Cần kiểm tra", "suggestion": "Mở bản vẽ"}]
    items = [boq_row(drawing), boq_row(drawing, layer_name="ME_OTHER", is_approved=True)]
    monkeypatch.setattr(boq, "load_project_cad", AsyncMock(return_value=({drawing.id: drawing}, items, {}, [])))
    db.get.return_value = drawing
    db.execute.return_value = Mock()
    db.execute.return_value.scalars.return_value.all.return_value = items
    response = client.get(f"/drawings/{drawing.id}/boq")
    assert [item["cad_review_required"] for item in response.json()] == [True, True]
    assert not response.json()[1]["is_approved"]
    drawing.units_confirmed = 4
    response = client.get(f"/drawings/{drawing.id}/boq")
    assert [item["cad_review_required"] for item in response.json()] == [True, False]
    assert response.json()[1]["is_approved"]


@pytest.mark.parametrize("commercial", [False, True])
def test_final_export_requires_explicit_override_and_writes_audit(api, monkeypatch, commercial):
    client, db = api
    drawing = drawing_row()
    drawing.warnings = [{"code": "DOMAIN_MISMATCH", "severity": "error", "message": "Sai bộ môn",
                         "suggestion": "Kiểm tra bản vẽ"}]
    project = Project(id=drawing.project_id, code="CAD", quote_type=QuoteType.PRIVATE,
                      work_list=[{"sheet": "Test"}] if commercial else [])
    monkeypatch.setattr(boq, "load_project_export_data", AsyncMock(return_value=(project, {drawing.id: drawing}, [])))
    monkeypatch.setattr(boq, "project_quote_rows", Mock(return_value=[]))
    exporter = Mock(return_value=b"excel")
    monkeypatch.setattr(boq.excel_exporter_service, "export_boq", exporter)
    path = f"/projects/{project.id}/{'commercial-export' if commercial else 'export'}"
    request = (lambda **kwargs: client.post(path, json={"sheets": ["Test"]}, **kwargs)) if commercial else (
        lambda **kwargs: client.get(path, **kwargs))
    blocked = request()
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "CAD_WARNINGS_UNRESOLVED"
    exporter.assert_not_called()
    db.add.assert_not_called()
    allowed = request(headers={"X-CAD-Warning-Override": "QS%20test"})
    assert allowed.status_code == 200
    event = db.add.call_args.args[0]
    assert event.project_id == project.id
    assert event.confirmed_by == "QS test"
    assert event.warnings[0]["warnings"][0]["code"] == "DOMAIN_MISMATCH"
    db.commit.assert_awaited_once()


@pytest.mark.parametrize("output_type", ["PRIVATE", "STATE"])
def test_review_needed_rows_block_final_export_and_override_is_audited(api, monkeypatch, output_type):
    client, db = api
    drawing = drawing_row(units_confirmed=4, warnings=[{
        "code": "LAYER_ZERO_OR_SUSPECT", "severity": "warning", "layer": "ME_WIRE",
        "message": "Kiểm tra dây", "suggestion": "Mở bản vẽ",
    }])
    project = Project(id=drawing.project_id, code="CAD", quote_type=QuoteType(output_type), work_list=[])
    item = boq_row(drawing)
    approved = boq_row(drawing, is_approved=True)
    monkeypatch.setattr(boq, "load_project_export_data",
                        AsyncMock(return_value=(project, {drawing.id: drawing}, [item, approved])))
    exporter = Mock(return_value=b"excel")
    monkeypatch.setattr(boq.excel_exporter_service, "export_boq", exporter)

    path = f"/projects/{project.id}/export?output_type={output_type}"
    response = client.get(path)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "CAD_REVIEW_PENDING"
    assert detail["count"] == 1
    assert detail["rows"][0]["id"] == str(item.id)
    exporter.assert_not_called()

    override = client.get(path, headers={"X-CAD-Warning-Override": "QS%20Phase%204C"})
    assert override.status_code == 200
    event = db.add.call_args.args[0]
    assert event.confirmed_by == "QS Phase 4C"
    assert event.warnings[0]["code"] == "CAD_REVIEW_PENDING"


def test_s4c_inferred_floor_requires_sheet_confirmation_before_approval(api, tmp_path, monkeypatch):
    path = tmp_path / "unconfirmed-floor.dxf"
    make_sheet_fixture(path)
    doc = ezdxf.readfile(path)
    for sheet_caption in doc.modelspace().query("MTEXT"):
        x = sheet_caption.dxf.insert.x
        if 18_000 < x < 36_000:
            sheet_caption.text = "MẶT BẰNG CẤP NƯỚC"
        elif x >= 36_000:
            sheet_caption.text = "CHI TIẾT"
    doc.saveas(path)
    drawing = drawing_row(units_confirmed=4)
    project = Project(id=drawing.project_id, quote_type=QuoteType.PRIVATE, province_code="79", pricing_date=date(2026, 12, 16))
    parsed = CadParserService().parse_dxf_file(path, drawing_id=drawing.id,
                                              block_rules={"SCOOTER": {"action": "ignore"}})
    drawing.warnings = parsed.warnings
    anchor, inferred = [sheet for sheet in parsed.sheets if sheet.included]
    wc, = parsed.block_aggregates
    assert wc.quantity_count == 9
    item = boq_row(drawing, block_name="WC", layer_name=wc.layer_name, total_qty=Decimal(9),
                   sheet_breakdown=wc.sheet_breakdown)
    monkeypatch.setattr(boq, "load_project_cad", AsyncMock(return_value=({drawing.id: drawing}, [item], {}, [])))

    client, db = api
    db.scalar.return_value = project
    db.execute.return_value = Mock()
    db.execute.return_value.scalars.return_value.all.return_value = [item]
    db.execute.return_value.scalar_one_or_none.return_value = NormCatalog(
        id=uuid4(), norm_code="E2E-WC", name="Thiết bị", unit="cái",
        material_norms=[], labor_norms=[], machine_norms=[],
    )
    db.run_sync.side_effect = lambda op, **kwargs: op(None, **kwargs)
    db.scalars.return_value = parsed.sheets
    db.get.side_effect = lambda model, key, **kwargs: {Drawing: drawing, Project: project, BoqItem: item}.get(model)
    approve = f"/boq/{item.id}/approve"
    body = {"norm_code": "E2E-WC", "save_to_memory": False}
    response = client.post(approve, json=body)
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "CAD_SHEETS_UNCONFIRMED"
    assert inferred.floor_inferred and not anchor.floor_inferred
    assert any("xác nhận" in reason.casefold() for reason in
               client.get(f"/drawings/{drawing.id}/boq").json()[0]["cad_review_reasons"])

    confirm = f"/drawings/{drawing.id}/sheets/confirm"
    assert client.post(confirm, json={"sheet_id": str(inferred.id)}).status_code == 200
    assert client.post(approve, json=body).status_code == 409
    assert client.post(confirm, json={"all_included": True}).status_code == 200
    assert client.post(approve, json=body).status_code == 200
    assert item.total_qty == 9
