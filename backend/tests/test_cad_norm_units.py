from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock
from uuid import uuid4

import pytest
from openpyxl import load_workbook

from app.db.models import BoqItem, EntityType, ExtractedEntity, NormCatalog, Project, QuoteType, SystemCategory
from app.schemas.boq import BoqItemRead
from app.services.ai_mapper import AiNormMapperService
from app.services.calculator import BoqCalculatorService
from app.services.excel_exporter import ExcelExporterService
from app.services.units import cad_quantity_unit, is_compatible_cad_unit, norm_quantity_divisor


@pytest.mark.parametrize("rate_unit", ["100m", "100 m", " 100 mÉT "])
def test_cad_length_and_norm_pricing_stay_separate(rate_unit):
    norm = NormCatalog(
        unit=rate_unit, material_norms=[{"code": "WIRE", "qty": 100, "unit": "m"}],
        labor_norms=[], machine_norms=[],
    )
    db = Mock()
    db.execute.return_value.scalar_one_or_none.return_value = Decimal("5000")
    item = BoqItem(
        id=uuid4(), drawing_id=uuid4(), layer_name="WIRE", description="Cable",
        system_category=SystemCategory.ELECTRICAL_POWER, norm_code="WIRE",
        mapping_source="AI_RAG", norm_unit=norm.unit, unit=cad_quantity_unit(EntityType.POLYLINE, norm.unit),
        total_qty=Decimal("250"), horizontal_qty=Decimal("240"), vertical_qty=Decimal("10"), is_approved=False,
        market_material_price=Decimal(0), market_labor_price=Decimal(0),
    )
    cost = BoqCalculatorService.calculate_norm_costs(db, norm, item.total_qty, "79", date(2026, 12, 10))
    BoqCalculatorService.store_state_cost(item, cost)
    BoqCalculatorService.apply_quote_mode(item, QuoteType.STATE)
    assert item.unit == "m"
    assert item.total_qty == 250
    assert cost.resource_breakdown["materials"][0]["consumed_qty"] == 250
    assert item.total_cost == 1_250_000
    assert BoqItemRead.model_validate(item).norm_quantity == Decimal("2.5")

    project = Project(name="Example", code="TEST")
    exporter = ExcelExporterService()
    wb = load_workbook(BytesIO(exporter.export_boq(project, [item], QuoteType.STATE)))
    detail = wb.worksheets[0]
    parent = next(row for row in detail.iter_rows() if row[3].value == "CÔNG TÁC")
    number = parent[0].row
    assert parent[4].value == "m"
    assert parent[6].value == 250
    assert parent[10].value == rate_unit
    assert parent[11].value == f"=G{number}/100"
    assert detail.cell(number + 1, 8).value == f"=ROUND(F{number + 1}*L{number},4)"
    assert wb.worksheets[-1]["F4"].value == "m"


def test_norm_candidates_reject_counts_for_lines_and_lengths_for_blocks(monkeypatch):
    length_norm = NormCatalog(id=uuid4(), norm_code="WIRE", unit="100m")
    count_norm = NormCatalog(id=uuid4(), norm_code="FITTING", unit="cái")
    db = Mock()
    db.execute.return_value.scalars.return_value = [count_norm, length_norm]
    mapper = AiNormMapperService()
    monkeypatch.setattr(mapper, "_embed_query", lambda text: None)
    args = (db, "wire", date(2026, 12, 10), "79")
    assert mapper._hybrid_search_norms(*args, EntityType.POLYLINE) == [length_norm]
    assert mapper._hybrid_search_norms(*args, EntityType.BLOCK) == [count_norm]
    assert not is_compatible_cad_unit(EntityType.POLYLINE, "100m²")
    assert norm_quantity_divisor("10 cái") == 10
    assert cad_quantity_unit(EntityType.BLOCK, "10 cái") == "cái"

    memory = Mock(norm_id=count_norm.id)
    db.get.return_value = count_norm
    monkeypatch.setattr(mapper, "_lookup_memory", lambda *args: memory)
    monkeypatch.setattr(mapper, "_hybrid_search_norms", lambda **kwargs: [])
    entity = ExtractedEntity(entity_type=EntityType.POLYLINE, layer_name="WIRE")
    mapped = mapper.map_entity(db, entity, uuid4(), date(2026, 12, 10), "79")
    assert mapped[0] is None
    assert mapped[1] == "UNMAPPED"
    assert "đơn vị đo" in mapped[-1]
