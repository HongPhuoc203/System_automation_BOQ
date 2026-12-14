"""Batch importer for Vietnamese M&E NormCatalog (TT 38/2026/TT-BXD) and UnitPrices.

Usage examples (inside backend container or local .venv):
  # 1. Generate sample CSV templates
  python scripts/import_norms.py --generate-template ./templates

  # 2. Import norms + unit prices from CSV/XLSX and build embeddings in rate-limited batches
  python scripts/import_norms.py \
      --norms ./templates/norms_template.csv \
      --prices ./templates/unit_prices_template.csv \
      --province 79 \
      --effective-from 2026-01-01 \
      --embed --batch-size 32 --delay-ms 800
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional

# Ensure backend root (/app) is importable when run as `python scripts/import_norms.py`
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.embeddings import generate_embeddings
from app.db.models import NormCatalog, ResourceType, UnitPrice
from app.db.session import SyncSessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("import_norms")


def _parse_decimal(val: Any) -> Decimal:
    if val is None or val == "":
        return Decimal("0.00")
    try:
        cleaned = str(val).replace(",", "").strip()
        return Decimal(cleaned)
    except InvalidOperation:
        return Decimal("0.00")


def _parse_json_list(val: Any) -> list[dict[str, Any]]:
    if val is None or str(val).strip() == "":
        return []
    if isinstance(val, list):
        return val
    raw = str(val).strip()
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        logger.warning("Invalid JSON list payload skipped: %s", raw[:100])
        return []


def _read_tabular_file(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    ext = path.suffix.lower()
    if ext == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return [dict(row) for row in csv.DictReader(f)]

    if ext in {".xlsx", ".xlsm"}:
        wb = load_workbook(filename=str(path), data_only=True, read_only=True)
        try:
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                return []
            headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(rows[0])]
            records: list[dict[str, Any]] = []
            for row in rows[1:]:
                if not row or all(c is None or str(c).strip() == "" for c in row):
                    continue
                records.append({headers[i]: row[i] if i < len(row) else None for i in range(len(headers))})
            return records
        finally:
            wb.close()

    raise ValueError(f"Unsupported file format '{ext}'. Use .csv or .xlsx.")


def generate_templates(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    norms_csv = output_dir / "norms_template.csv"
    prices_csv = output_dir / "unit_prices_template.csv"

    norm_fields = [
        "norm_code",
        "name",
        "unit",
        "appendix_ref",
        "category",
        "work_content",
        "material_norms",
        "labor_norms",
        "machine_norms",
        "province_code",
        "effective_from",
    ]
    sample_norms = [
        {
            "norm_code": "BA.11101",
            "name": "Lắp đặt đèn LED âm trần / downlight công suất <= 24W",
            "unit": "cái",
            "appendix_ref": "TT38/2026-TT-BXD-PL-III",
            "category": "CHIẾU SÁNG",
            "work_content": "Khoan lỗ trần, đấu nối dây, lắp đặt hoàn chỉnh đèn LED.",
            "material_norms": json.dumps(
                [{"code": "VT.LED18W", "name": "Đèn LED Downlight 18W", "unit": "cái", "qty": 1.0}],
                ensure_ascii=False,
            ),
            "labor_norms": json.dumps(
                [{"code": "NC.3.5/7", "name": "Nhân công lắp đặt điện bậc 3,5/7", "unit": "công", "qty": 0.12}],
                ensure_ascii=False,
            ),
            "machine_norms": "[]",
            "province_code": "",
            "effective_from": "2026-01-01",
        },
        {
            "norm_code": "BD.31101",
            "name": "Lắp đặt dàn lạnh điều hòa VRF kiểu cassette âm trần",
            "unit": "dàn",
            "appendix_ref": "TT38/2026-TT-BXD-PL-IV",
            "category": "ĐIỀU HÒA KHÔNG KHÍ (HVAC)",
            "work_content": "Treo ty ren, lắp đặt dàn lạnh cassette, cân chỉnh và thử kín.",
            "material_norms": json.dumps(
                [{"code": "VT.TYREN10", "name": "Ty ren M10 & phụ kiện treo", "unit": "bộ", "qty": 1.0}],
                ensure_ascii=False,
            ),
            "labor_norms": json.dumps(
                [{"code": "NC.4.0/7", "name": "Nhân công lắp đặt HVAC bậc 4,0/7", "unit": "công", "qty": 1.4}],
                ensure_ascii=False,
            ),
            "machine_norms": "[]",
            "province_code": "",
            "effective_from": "2026-01-01",
        },
    ]
    with norms_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=norm_fields)
        writer.writeheader()
        writer.writerows(sample_norms)

    price_fields = [
        "resource_code",
        "resource_type",
        "resource_name",
        "unit",
        "unit_price",
        "province_code",
        "price_source",
        "effective_from",
    ]
    sample_prices = [
        {
            "resource_code": "VT.LED18W",
            "resource_type": "MATERIAL",
            "resource_name": "Đèn LED Downlight 18W",
            "unit": "cái",
            "unit_price": "165000",
            "province_code": "79",
            "price_source": "Thông báo giá địa phương Q1/2026",
            "effective_from": "2026-01-01",
        },
        {
            "resource_code": "VT.TYREN10",
            "resource_type": "MATERIAL",
            "resource_name": "Ty ren M10 & phụ kiện treo dàn lạnh",
            "unit": "bộ",
            "unit_price": "150000",
            "province_code": "79",
            "price_source": "Thông báo giá địa phương Q1/2026",
            "effective_from": "2026-01-01",
        },
        {
            "resource_code": "NC.4.0/7",
            "resource_type": "LABOR",
            "resource_name": "Nhân công lắp đặt HVAC bậc 4,0/7",
            "unit": "công",
            "unit_price": "410000",
            "province_code": "79",
            "price_source": "Đơn giá nhân công xây dựng Q1/2026",
            "effective_from": "2026-01-01",
        },
    ]
    with prices_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=price_fields)
        writer.writeheader()
        writer.writerows(sample_prices)

    logger.info("Generated templates: %s and %s", norms_csv, prices_csv)


def import_norms(
    db: Session,
    file_path: Path,
    default_effective_from: date,
    default_province_code: Optional[str],
    dry_run: bool = False,
) -> tuple[int, int]:
    rows = _read_tabular_file(file_path)
    inserted, updated = 0, 0

    for row in rows:
        norm_code = str(row.get("norm_code") or "").strip()
        name = str(row.get("name") or "").strip()
        unit = str(row.get("unit") or "").strip()
        if not norm_code or not name or not unit:
            continue

        eff_raw = str(row.get("effective_from") or "").strip()
        eff_date = date.fromisoformat(eff_raw) if eff_raw else default_effective_from
        prov_raw = str(row.get("province_code") or "").strip()
        prov = prov_raw if prov_raw else default_province_code

        appendix_ref = str(row.get("appendix_ref") or settings.DEFAULT_NORM_APPENDIX).strip()
        category = str(row.get("category") or "M&E").strip()
        work_content = str(row.get("work_content") or "").strip() or None
        material_norms = _parse_json_list(row.get("material_norms"))
        labor_norms = _parse_json_list(row.get("labor_norms"))
        machine_norms = _parse_json_list(row.get("machine_norms"))

        search_text = f"{norm_code} {name} {category} {work_content or ''}".strip()

        existing = db.execute(
            select(NormCatalog).where(
                NormCatalog.norm_code == norm_code,
                NormCatalog.effective_from == eff_date,
                NormCatalog.province_code.is_(None)
                if prov is None
                else NormCatalog.province_code == prov,
            )
        ).scalar_one_or_none()

        if existing is None:
            if not dry_run:
                db.add(
                    NormCatalog(
                        norm_code=norm_code,
                        name=name,
                        unit=unit,
                        appendix_ref=appendix_ref,
                        category=category,
                        work_content=work_content,
                        material_norms=material_norms,
                        labor_norms=labor_norms,
                        machine_norms=machine_norms,
                        effective_from=eff_date,
                        province_code=prov,
                        search_text=search_text,
                        search_vector=func.to_tsvector("simple", search_text),
                    )
                )
            inserted += 1
        else:
            if not dry_run:
                existing.name = name
                existing.unit = unit
                existing.appendix_ref = appendix_ref
                existing.category = category
                existing.work_content = work_content
                existing.material_norms = material_norms
                existing.labor_norms = labor_norms
                existing.machine_norms = machine_norms
                existing.search_text = search_text
                existing.search_vector = func.to_tsvector("simple", search_text)
            updated += 1

    if not dry_run:
        db.commit()
    return inserted, updated


def import_unit_prices(
    db: Session,
    file_path: Path,
    default_effective_from: date,
    default_province_code: str,
    dry_run: bool = False,
) -> tuple[int, int]:
    rows = _read_tabular_file(file_path)
    inserted, updated = 0, 0

    for row in rows:
        code = str(row.get("resource_code") or "").strip()
        rname = str(row.get("resource_name") or "").strip()
        unit = str(row.get("unit") or "").strip()
        if not code or not rname or not unit:
            continue

        rtype_raw = str(row.get("resource_type") or "MATERIAL").strip().upper()
        rtype = ResourceType(rtype_raw)
        price = _parse_decimal(row.get("unit_price"))
        eff_raw = str(row.get("effective_from") or "").strip()
        eff_date = date.fromisoformat(eff_raw) if eff_raw else default_effective_from
        prov = str(row.get("province_code") or "").strip() or default_province_code
        source = str(row.get("price_source") or "").strip() or None

        existing = db.execute(
            select(UnitPrice).where(
                UnitPrice.resource_code == code,
                UnitPrice.province_code == prov,
                UnitPrice.effective_from == eff_date,
            )
        ).scalar_one_or_none()

        if existing is None:
            if not dry_run:
                db.add(
                    UnitPrice(
                        resource_code=code,
                        resource_type=rtype,
                        resource_name=rname,
                        unit=unit,
                        unit_price=price,
                        province_code=prov,
                        price_source=source,
                        effective_from=eff_date,
                    )
                )
            inserted += 1
        else:
            if not dry_run:
                existing.resource_type = rtype
                existing.resource_name = rname
                existing.unit = unit
                existing.unit_price = price
                existing.price_source = source
            updated += 1

    if not dry_run:
        db.commit()
    return inserted, updated


def backfill_norm_embeddings(
    db: Session,
    batch_size: int = 32,
    delay_ms: int = 800,
    max_retries: int = 5,
    skip_existing: bool = True,
) -> int:
    stmt = select(NormCatalog).order_by(NormCatalog.norm_code)
    if skip_existing:
        stmt = stmt.where(NormCatalog.embedding.is_(None))
    norms = list(db.execute(stmt).scalars().all())
    if not norms:
        logger.info("No norms require embedding generation.")
        return 0

    logger.info(
        "Generating embeddings for %d norms (model=%s, batch_size=%d, delay_ms=%d)...",
        len(norms),
        settings.LITELLM_EMBEDDING_MODEL,
        batch_size,
        delay_ms,
    )
    embedded_count = 0
    for start in range(0, len(norms), batch_size):
        chunk = norms[start : start + batch_size]
        texts = [n.search_text or f"{n.norm_code} {n.name}" for n in chunk]

        for attempt in range(1, max_retries + 1):
            try:
                vectors = generate_embeddings(texts, batch_size=len(texts))
                for norm_obj, vec in zip(chunk, vectors):
                    norm_obj.embedding = vec
                db.commit()
                embedded_count += len(chunk)
                logger.info("Embedded %d / %d norms", embedded_count, len(norms))
                break
            except Exception as exc:
                wait_sec = min(2.0 ** attempt, 30.0)
                if attempt == max_retries:
                    logger.error("Batch embedding failed permanently at offset %d: %s", start, exc)
                    raise
                logger.warning(
                    "Embedding rate-limit/error (attempt %d/%d): %s -> retrying in %.1fs",
                    attempt,
                    max_retries,
                    exc,
                    wait_sec,
                )
                time.sleep(wait_sec)

        if start + batch_size < len(norms) and delay_ms > 0:
            time.sleep(delay_ms / 1000.0)

    return embedded_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch import M&E NormCatalog & UnitPrices.")
    parser.add_argument("--generate-template", type=Path, help="Export sample CSV templates to directory.")
    parser.add_argument("--norms", type=Path, help="Path to norms CSV/XLSX file.")
    parser.add_argument("--prices", type=Path, help="Path to unit prices CSV/XLSX file.")
    parser.add_argument("--province", default=settings.DEFAULT_PROVINCE_CODE, help="Default province code (e.g. 79).")
    parser.add_argument("--effective-from", default="2026-01-01", help="Default effective date (YYYY-MM-DD).")
    parser.add_argument("--embed", action="store_true", help="Generate pgvector embeddings in rate-limited batches.")
    parser.add_argument("--batch-size", type=int, default=32, help="Embedding batch size.")
    parser.add_argument("--delay-ms", type=int, default=800, help="Pause between embedding batches (ms).")
    parser.add_argument("--force-reembed", action="store_true", help="Regenerate embeddings even if already populated.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and validate files without writing to DB.")
    args = parser.parse_args()

    if args.generate_template:
        generate_templates(args.generate_template)
        return

    if not args.norms and not args.prices and not args.embed:
        parser.print_help()
        return

    eff_date = date.fromisoformat(args.effective_from)
    with SyncSessionLocal() as db:
        if args.norms:
            ins, upd = import_norms(
                db=db,
                file_path=args.norms,
                default_effective_from=eff_date,
                default_province_code=None,
                dry_run=args.dry_run,
            )
            logger.info("NormCatalog: inserted=%d, updated=%d (dry_run=%s)", ins, upd, args.dry_run)

        if args.prices:
            ins, upd = import_unit_prices(
                db=db,
                file_path=args.prices,
                default_effective_from=eff_date,
                default_province_code=args.province,
                dry_run=args.dry_run,
            )
            logger.info("UnitPrices: inserted=%d, updated=%d (dry_run=%s)", ins, upd, args.dry_run)

        if args.embed and not args.dry_run:
            count = backfill_norm_embeddings(
                db=db,
                batch_size=args.batch_size,
                delay_ms=args.delay_ms,
                skip_existing=not args.force_reembed,
            )
            logger.info("Embeddings generated: %d", count)


if __name__ == "__main__":
    main()
