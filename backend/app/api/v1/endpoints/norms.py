from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import NormCatalog, ResourceType, UnitPrice
from app.db.session import get_async_db
from app.schemas.boq import NormCatalogCreate, NormCatalogRead

router = APIRouter(prefix="/norms", tags=["NormCatalog & UnitPrices (TT38/2026)"])


@router.get("", response_model=list[NormCatalogRead])
async def list_norms(
    q: str | None = Query(default=None, description="Tìm theo mã hoặc tên định mức"),
    limit: int = Query(default=50, le=200),
    db: AsyncSession = Depends(get_async_db),
):
    stmt = select(NormCatalog)
    if q:
        stmt = stmt.where(NormCatalog.search_text.ilike(f"%{q}%"))
    stmt = stmt.order_by(NormCatalog.norm_code).limit(limit)
    res = await db.execute(stmt)
    return list(res.scalars().all())


@router.post("", response_model=NormCatalogRead)
async def create_norm(payload: NormCatalogCreate, db: AsyncSession = Depends(get_async_db)):
    search_text = f"{payload.norm_code} {payload.name} {payload.category} {payload.work_content or ''}".strip()
    norm = NormCatalog(
        **payload.model_dump(),
        search_text=search_text,
        search_vector=func.to_tsvector("simple", search_text),
    )
    db.add(norm)
    await db.commit()
    await db.refresh(norm)
    return norm


@router.post("/seed-sample", summary="Nạp nhanh bộ định mức mẫu Chiếu sáng & Ổ cắm (TT 38/2026/TT-BXD) và đơn giá TP.HCM")
async def seed_sample_norms(db: AsyncSession = Depends(get_async_db)):
    effective_from = date(2026, 1, 1)

    sample_norms = [
        {
            "norm_code": "BA.11101",
            "name": "Lắp đặt đèn LED âm trần / downlight công suất <= 24W",
            "unit": "cái",
            "appendix_ref": "TT38/2026-TT-BXD-PL-III",
            "category": "CHIẾU SÁNG",
            "work_content": "Kiểm tra, khoan lỗ trần thạch cao, đấu nối dây, lắp đặt hoàn chỉnh đèn LED.",
            "material_norms": [
                {"code": "VT.LED18W", "name": "Đèn LED Downlight 18W", "unit": "cái", "qty": 1.0},
                {"code": "VT.PHUKIEN", "name": "Băng keo điện, đầu nối dây", "unit": "bộ", "qty": 1.0},
            ],
            "labor_norms": [
                {"code": "NC.3.5/7", "name": "Nhân công lắp đặt điện bậc 3,5/7", "unit": "công", "qty": 0.12},
            ],
            "machine_norms": [],
        },
        {
            "norm_code": "BA.11205",
            "name": "Lắp đặt đèn tuýp LED / panel 600x600 chiếu sáng văn phòng",
            "unit": "bộ",
            "appendix_ref": "TT38/2026-TT-BXD-PL-III",
            "category": "CHIẾU SÁNG",
            "work_content": "Lắp khung treo/âm trần, đấu nối nguồn và kiểm tra thông mạch.",
            "material_norms": [
                {"code": "VT.PANEL40W", "name": "Đèn LED Panel 600x600 40W", "unit": "bộ", "qty": 1.0},
                {"code": "VT.PHUKIEN", "name": "Phụ kiện treo & đầu nối", "unit": "bộ", "qty": 1.0},
            ],
            "labor_norms": [
                {"code": "NC.3.5/7", "name": "Nhân công lắp đặt điện bậc 3,5/7", "unit": "công", "qty": 0.18},
            ],
            "machine_norms": [],
        },
        {
            "norm_code": "BA.12101",
            "name": "Lắp đặt công tắc 1 hạt / 2 hạt âm tường 10A-250V",
            "unit": "cái",
            "appendix_ref": "TT38/2026-TT-BXD-PL-III",
            "category": "CHIẾU SÁNG",
            "work_content": "Lắp đế âm, đấu nối dây và bắt mặt công tắc hoàn chỉnh.",
            "material_norms": [
                {"code": "VT.CONGTAC", "name": "Bộ công tắc đơn/đôi âm tường 10A", "unit": "cái", "qty": 1.0},
                {"code": "VT.DEAM", "name": "Đế âm tường nhựa PVC", "unit": "cái", "qty": 1.0},
            ],
            "labor_norms": [
                {"code": "NC.3.5/7", "name": "Nhân công lắp đặt điện bậc 3,5/7", "unit": "công", "qty": 0.08},
            ],
            "machine_norms": [],
        },
        {
            "norm_code": "BA.13101",
            "name": "Lắp đặt ổ cắm đôi 3 chấu âm tường 16A-250V",
            "unit": "cái",
            "appendix_ref": "TT38/2026-TT-BXD-PL-III",
            "category": "Ổ CẮM",
            "work_content": "Lắp đế âm, đấu nối dây pha/trung tính/tiếp địa và bắt mặt ổ cắm.",
            "material_norms": [
                {"code": "VT.OCAMDOI", "name": "Ổ cắm đôi 3 chấu 16A", "unit": "cái", "qty": 1.0},
                {"code": "VT.DEAM", "name": "Đế âm tường nhựa PVC", "unit": "cái", "qty": 1.0},
            ],
            "labor_norms": [
                {"code": "NC.3.5/7", "name": "Nhân công lắp đặt điện bậc 3,5/7", "unit": "công", "qty": 0.10},
            ],
            "machine_norms": [],
        },
        {
            "norm_code": "BB.21101",
            "name": "Rải dây dẫn điện bọc PVC/XLPE tiết diện <= 2.5mm2 (1 sợi) trong ống",
            "unit": "100m",
            "appendix_ref": "TT38/2026-TT-BXD-PL-IV",
            "category": "CHIẾU SÁNG & Ổ CẮM",
            "work_content": "Luồn kéo dây dẫn qua ống luồn PVC D20/D25, đánh dấu đầu dây.",
            "material_norms": [
                {"code": "VT.DAY2.5", "name": "Dây điện Cu/PVC 1x2.5mm2", "unit": "m", "qty": 103.0},
                {"code": "VT.ONGLD20", "name": "Ống luồn dây PVC D20", "unit": "m", "qty": 51.0},
            ],
            "labor_norms": [
                {"code": "NC.3.5/7", "name": "Nhân công lắp đặt điện bậc 3,5/7", "unit": "công", "qty": 1.45},
            ],
            "machine_norms": [
                {"code": "M.KHOAN", "name": "Máy khoan cầm tay", "unit": "ca", "qty": 0.05},
            ],
        },
    ]

    inserted_norms = 0
    for item in sample_norms:
        exists = await db.execute(
            select(NormCatalog).where(
                NormCatalog.norm_code == item["norm_code"],
                NormCatalog.effective_from == effective_from,
            )
        )
        if exists.scalar_one_or_none() is None:
            search_text = f"{item['norm_code']} {item['name']} {item['category']} {item['work_content']}"
            db.add(
                NormCatalog(
                    **item,
                    effective_from=effective_from,
                    province_code=None,
                    search_text=search_text,
                    search_vector=func.to_tsvector("simple", search_text),
                )
            )
            inserted_norms += 1

    sample_prices = [
        ("VT.LED18W", ResourceType.MATERIAL, "Đèn LED Downlight 18W", "cái", Decimal("165000")),
        ("VT.PANEL40W", ResourceType.MATERIAL, "Đèn LED Panel 600x600 40W", "bộ", Decimal("520000")),
        ("VT.CONGTAC", ResourceType.MATERIAL, "Bộ công tắc âm tường 10A", "cái", Decimal("85000")),
        ("VT.OCAMDOI", ResourceType.MATERIAL, "Ổ cắm đôi 3 chấu 16A", "cái", Decimal("125000")),
        ("VT.DEAM", ResourceType.MATERIAL, "Đế âm tường nhựa PVC", "cái", Decimal("12000")),
        ("VT.PHUKIEN", ResourceType.MATERIAL, "Phụ kiện đấu nối", "bộ", Decimal("8000")),
        ("VT.DAY2.5", ResourceType.MATERIAL, "Dây điện Cu/PVC 1x2.5mm2", "m", Decimal("9500")),
        ("VT.ONGLD20", ResourceType.MATERIAL, "Ống luồn dây PVC D20", "m", Decimal("11000")),
        ("NC.3.5/7", ResourceType.LABOR, "Nhân công lắp đặt điện bậc 3,5/7", "công", Decimal("380000")),
        ("M.KHOAN", ResourceType.MACHINE, "Máy khoan cầm tay", "ca", Decimal("180000")),
    ]

    inserted_prices = 0
    for code, rtype, rname, unit, price in sample_prices:
        exists_p = await db.execute(
            select(UnitPrice).where(
                UnitPrice.resource_code == code,
                UnitPrice.province_code == "79",
                UnitPrice.effective_from == effective_from,
            )
        )
        if exists_p.scalar_one_or_none() is None:
            db.add(
                UnitPrice(
                    resource_code=code,
                    resource_type=rtype,
                    resource_name=rname,
                    unit=unit,
                    unit_price=price,
                    province_code="79",
                    price_source="Đơn giá mẫu TP.HCM Q1/2026 (TT38/2026/TT-BXD)",
                    effective_from=effective_from,
                )
            )
            inserted_prices += 1

    await db.commit()
    return {
        "inserted_norms": inserted_norms,
        "inserted_unit_prices": inserted_prices,
        "province_code": "79",
        "effective_from": str(effective_from),
    }
