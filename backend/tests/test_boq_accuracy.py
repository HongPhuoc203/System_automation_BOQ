from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Lock
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import ezdxf
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.sql.dml import Delete

from app.api.v1.endpoints import drawings
from app.db.models import (
    BoqItem, CadFileFormat, Drawing, DrawingStatus, EntityType, ExtractedEntity,
    MappingSource, Project, QuoteType, SystemCategory,
)
from app.db.session import get_async_db
from app.workers import tasks


class TaskRows:
    def __init__(self):
        self.project = Project(id=uuid4(), pricing_date=date(2026, 12, 15), province_code="79", quote_type=QuoteType.PRIVATE)
        self.drawing = Drawing(id=uuid4(), project_id=self.project.id, status=DrawingStatus.CALCULATED,
                               file_format=CadFileFormat.DXF, filename="synthetic.dxf", raw_s3_key="raw",
                               elevation_config={"ceiling_height_m": 3.2}, warnings=[])
        self.entities = []
        self.items = []
        self.lock = Lock()

    def session(self):
        return TaskSession(self)


class TaskSession:
    """Small transaction model for concurrent task-entry regression tests."""

    def __init__(self, rows):
        self.rows = rows
        self.holds_lock = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.rollback()

    def get(self, model, key, *, with_for_update=False, **kwargs):
        if with_for_update and not self.holds_lock:
            self.rows.lock.acquire()
            self.holds_lock = True
        return {Drawing: self.rows.drawing, Project: self.rows.project}.get(model)

    def refresh(self, model, *, with_for_update=False):
        if with_for_update:
            self.get(Project, None, with_for_update=True)

    def execute(self, statement):
        values = self.rows.entities if "extracted_entities" in str(statement) else self.rows.items
        if isinstance(statement, Delete):
            values.clear()
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: list(values)))

    def scalars(self, statement):
        return self.execute(statement).scalars().all()

    def add(self, value):
        value.id = value.id or uuid4()
        if isinstance(value, ExtractedEntity):
            self.rows.entities.append(value)
        else:
            self.rows.items.append(value)

    def commit(self):
        if self.holds_lock:
            self.holds_lock = False
            self.rows.lock.release()

    rollback = commit


def stub_mapper(monkeypatch, rows):
    monkeypatch.setattr(tasks, "SyncSessionLocal", rows.session)
    monkeypatch.setattr(tasks.AiNormMapperService, "map_entity", Mock(return_value=(
        None, "UNMAPPED", MappingSource.UNMAPPED, SystemCategory.LIGHTING, 0.0, "test mapping",
    )))


def test_vertical_drops_follow_nearest_layer_once_and_warn_for_unassigned(tmp_path, monkeypatch):
    doc = ezdxf.new()
    doc.units = 4
    for layer in ("DAY_DEN", "ME_LIGHT", "KT_GHI_CHU", "i_Dut"):
        doc.layers.new(layer)
    doc.blocks.new("DEN_LED").add_circle((0, 0), 10)
    model = doc.modelspace()
    for x, y in ((500, 0), (1000, 0), (2000, 0), (20_000, 20_000)):
        model.add_blockref("DEN_LED", (x, y), dxfattribs={"layer": "ME_LIGHT"})
    for layer, y in (("DAY_DEN", 0), ("i_Dut", 100), ("KT_GHI_CHU", 4000)):
        model.add_lwpolyline([(0, y), (5000, y)], dxfattribs={"layer": layer})
    path = tmp_path / "vertical.dxf"
    doc.saveas(path)
    rows = TaskRows()
    stub_mapper(monkeypatch, rows)
    original_parse = tasks.CadParserService.parse_dxf_file
    monkeypatch.setattr(tasks.CadParserService, "parse_dxf_file", lambda self, *args, **kwargs: original_parse(
        self, *args, **(kwargs | {"filter_architectural_layers": False}),
    ))
    monkeypatch.setattr(tasks.storage_service, "download_to_file", lambda key, destination: destination.write_bytes(path.read_bytes()))
    monkeypatch.setattr(tasks.storage_service, "upload_json", Mock())
    monkeypatch.setattr(tasks.map_and_calculate_boq_task, "delay", Mock(return_value=SimpleNamespace(id="next")))
    tasks.process_cad_drawing_task.run(str(rows.drawing.id))
    tasks.map_and_calculate_boq_task.run(str(rows.drawing.id))
    vertical = {item.layer_name: item.vertical_qty for item in rows.items if item.block_name is None}
    assert vertical == {"DAY_DEN": Decimal("1.2"), "KT_GHI_CHU": 0, "i_Dut": 0}
    warning, = [warning for warning in rows.drawing.warnings if warning["code"] == "VERTICAL_UNDETERMINED"]
    assert warning["block"] == "DEN_LED"
    assert warning["value"]["unassigned_devices"] == 1


def test_concurrent_boq_runs_keep_nine_rows_and_preserve_user_values(monkeypatch):
    rows = TaskRows()
    stub_mapper(monkeypatch, rows)
    for index in range(9):
        rows.entities.append(ExtractedEntity(id=uuid4(), drawing_id=rows.drawing.id, layer_name="ME_LIGHT",
                                             block_name=f"DEN_LED_{index}", entity_type=EntityType.BLOCK,
                                             quantity_count=2, length_m=Decimal(0), geometry_meta={}))
    protected = BoqItem(id=uuid4(), drawing_id=rows.drawing.id, extracted_entity_id=rows.entities[0].id,
                        layer_name="ME_LIGHT", block_name="DEN_LED_0", description="Reviewed light", unit="cái",
                        norm_code="UNMAPPED", mapping_source=MappingSource.MANUAL, is_approved=True,
                        approved_by="QS", horizontal_qty=Decimal(1), vertical_qty=Decimal(0), total_qty=Decimal(7),
                        calculation_formula="Chỉnh tay tổng khối lượng = 7", market_material_price=Decimal(500),
                        resource_breakdown={})
    rows.items.append(protected)
    barrier = Barrier(2)

    def run():
        barrier.wait(timeout=5)
        return tasks.map_and_calculate_boq_task.run(str(rows.drawing.id))

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert [result["items"] for result in pool.map(lambda _: run(), range(2))] == [9, 9]

    assert len(rows.items) == 9
    assert len({(row.layer_name, row.block_name) for row in rows.items}) == 9
    survivor, = [row for row in rows.items if row.block_name == "DEN_LED_0"]
    assert survivor.id == protected.id
    assert survivor.horizontal_qty == 2
    assert survivor.total_qty == 7
    assert survivor.market_material_price == 500
    assert survivor.material_cost == 3500
    assert survivor.is_approved and survivor.approved_by == "QS"


def test_duplicate_upload_rejected_before_writing_storage(monkeypatch):
    project = Project(id=uuid4())
    db = AsyncMock()
    db.get.return_value = project
    db.scalar.return_value = Drawing(id=uuid4(), filename="original.dxf")
    db.add = Mock()
    def refresh(drawing):
        drawing.created_at = drawing.updated_at = datetime.now(timezone.utc)
        drawing.parse_summary, drawing.warnings, drawing.unit_scale_to_m = {}, [], Decimal("0.001")

    db.refresh.side_effect = refresh
    upload = Mock()
    monkeypatch.setattr(drawings.storage_service, "upload_bytes", upload)
    monkeypatch.setattr(drawings.process_cad_drawing_task, "delay", Mock(return_value=SimpleNamespace(id="first")))
    app = FastAPI()
    app.include_router(drawings.router)
    app.dependency_overrides[get_async_db] = lambda: db
    with TestClient(app) as client:
        raw = (Path(__file__).parent / "fixtures" / "bad_drawings" / "clean.dxf").read_bytes()
        response = client.post("/drawings/upload", data={"project_id": str(project.id)},
                               files={"file": ("renamed.dxf", raw)})
    assert response.status_code == 409
    assert "original.dxf" in response.json()["detail"]
    upload.assert_not_called()
    db.add.assert_not_called()
