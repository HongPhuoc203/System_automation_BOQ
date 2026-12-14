from fastapi import APIRouter

from app.api.v1 import knowledge_base
from app.api.v1.endpoints import boq, drawings, norms, work_lists

api_router = APIRouter()
api_router.include_router(drawings.router)
api_router.include_router(boq.router)
api_router.include_router(norms.router)
api_router.include_router(work_lists.router)
api_router.include_router(knowledge_base.router)
