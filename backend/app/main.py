from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema and pgvector extension are managed via Alembic migrations (`alembic upgrade head`).
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description=(
        "Hệ thống Bóc tách khối lượng (BOQ) và Lập dự toán M&E từ bản vẽ CAD (DWG/DXF) "
        "theo Thông tư 38/2026/TT-BXD (Phụ lục III, IV, VII)."
    ),
    lifespan=lifespan,
    docs_url="/docs",   
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["System"])
async def health_check():
    return {"status": "ok", "app": settings.APP_NAME}
