from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "me_boq_workers",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Ho_Chi_Minh",
    enable_utc=True,
    task_track_started=True,
    task_routes={
        "app.workers.tasks.process_cad_drawing_task": {"queue": "cad_queue"},
        "app.workers.tasks.map_and_calculate_boq_task": {"queue": "ai_queue"},
        "app.workers.tasks.ingest_historical_quote_task": {"queue": "ai_queue"},
    },
    task_default_queue="cad_queue",
)
