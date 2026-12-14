from __future__ import annotations

import asyncio
import uuid
from datetime import date
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import (
    HistoricalQuote,
    HistoricalQuoteStatus,
    Project,
    QuoteIngestStatus,
    QuoteType,
)
from app.db.session import get_async_db
from app.schemas.boq import HistoricalQuoteRead, HistoricalQuoteSearchItem
from app.services.quote_kb_service import quote_kb_service
from app.services.storage import storage_service
from app.workers.tasks import ingest_historical_quote_task

router = APIRouter(prefix="/kb/quotes", tags=["Historical Quote Knowledge Base"])


@router.post(
    "/upload",
    response_model=HistoricalQuoteRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload file Excel báo giá cũ (STATE | PRIVATE) và đẩy vào Celery để parse + embedding",
)
async def upload_historical_quote(
    project_name: str = Form(..., description="Tên dự án lịch sử"),
    province_code: str = Form(default=settings.DEFAULT_PROVINCE_CODE),
    quote_date: date = Form(..., description="Ngày lập báo giá (YYYY-MM-DD)"),
    quote_status: HistoricalQuoteStatus = Form(
        default=HistoricalQuoteStatus.REFERENCE, alias="status"
    ),
    quote_type: QuoteType = Form(
        default=QuoteType.PRIVATE,
        description="Phân loại nguồn báo giá: STATE (Nhà nước) | PRIVATE (Tư nhân)",
    ),
    file: UploadFile = File(..., description="File báo giá Excel (.xlsx / .xlsm / .xls)"),
    db: AsyncSession = Depends(get_async_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")

    ext = Path(file.filename).suffix.lower()
    if ext not in {".xlsx", ".xlsm", ".xls"}:
        raise HTTPException(
            status_code=400,
            detail="Chỉ hỗ trợ file Excel định dạng .xlsx, .xlsm hoặc .xls.",
        )

    quote_id = uuid.uuid4()
    raw_bytes = await file.read()
    s3_key = f"kb/quotes/{quote_id}/{Path(file.filename).name}"
    storage_service.upload_bytes(
        s3_key,
        raw_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    quote = HistoricalQuote(
        id=quote_id,
        project_name=project_name,
        province_code=province_code,
        quote_date=quote_date,
        status=quote_status,
        quote_type=quote_type,
        file_path=s3_key,
        ingest_status=QuoteIngestStatus.PENDING,
    )
    db.add(quote)
    await db.commit()

    task = ingest_historical_quote_task.delay(str(quote.id))
    quote.celery_task_id = task.id
    await db.commit()
    await db.refresh(quote)
    return quote


@router.get(
    "/search",
    response_model=list[HistoricalQuoteSearchItem],
    summary="Tra cứu Hybrid Search (pgvector + FTS) theo quote_type hoặc tra chéo cả 2 nguồn",
)
async def search_historical_quote_items(
    q: str = Query(..., min_length=1, description="Từ khóa tên vật tư / quy cách / hãng / mã hiệu"),
    quote_type: Optional[QuoteType] = Query(
        default=None,
        description="Lọc theo STATE hoặc PRIVATE. Bỏ trống để tra chéo cả 2 nguồn (hoặc tự lấy theo project_id nếu truyền).",
    ),
    project_id: Optional[UUID] = Query(
        default=None,
        description="Tùy chọn: lấy mặc định quote_type theo dự án hiện tại nếu quote_type không truyền.",
    ),
    unit: Optional[str] = Query(default=None, description="Lọc theo đơn vị tính (ĐVT)"),
    top_k: int = Query(default=5, ge=1, le=50),
    db: AsyncSession = Depends(get_async_db),
):
    resolved_quote_type = quote_type
    if resolved_quote_type is None and project_id is not None:
        project = await db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        resolved_quote_type = project.quote_type

    results = await asyncio.to_thread(
        quote_kb_service.search_similar_items,
        query_text=q,
        quote_type=resolved_quote_type,
        top_k=top_k,
        unit=unit,
    )
    return results


@router.get("", response_model=list[HistoricalQuoteRead])
async def list_historical_quotes(
    quote_type: Optional[QuoteType] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_async_db),
):
    stmt = select(HistoricalQuote)
    if quote_type is not None:
        stmt = stmt.where(HistoricalQuote.quote_type == quote_type)
    stmt = stmt.order_by(HistoricalQuote.created_at.desc()).limit(limit)
    res = await db.execute(stmt)
    return list(res.scalars().all())


@router.get("/{quote_id}", response_model=HistoricalQuoteRead)
async def get_historical_quote_status(
    quote_id: UUID,
    db: AsyncSession = Depends(get_async_db),
):
    quote = await db.get(HistoricalQuote, quote_id)
    if quote is None:
        raise HTTPException(status_code=404, detail="HistoricalQuote not found.")
    return quote
