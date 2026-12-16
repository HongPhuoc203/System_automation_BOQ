"""Launch the unchanged application with benchmark-only elapsed-time spans."""

from contextvars import ContextVar
from functools import wraps
from importlib import import_module, util
import json
from pathlib import Path
import sys
from time import perf_counter


sys.path.insert(0, "/app")
ACTIVE = ContextVar("benchmark_span", default=None)
MARKER = "MANDE_BENCHMARK_SPAN "


def emit(key, stage, seconds, **details):
    print(MARKER + json.dumps({"key": key, "stage": stage, "seconds": seconds, **details}), flush=True)


def wrap(owner, attr, stage, substage=False):
    original = getattr(owner, attr)

    @wraps(original)
    def timed(*args, **kwargs):
        active = ACTIVE.get()
        if active is None:
            return original(*args, **kwargs)
        key, parts = active
        start = perf_counter()
        outcome = "ok"
        try:
            return original(*args, **kwargs)
        except Exception as exc:
            outcome = type(exc).__name__
            raise
        finally:
            elapsed = perf_counter() - start
            if substage:
                parts[stage] = parts.get(stage, 0.0) + elapsed
            else:
                emit(key, stage, elapsed, outcome=outcome)

    setattr(owner, attr, timed)


def task_span(task, stage):
    original = task.run

    @wraps(original)
    def observed(drawing_id, *args, **kwargs):
        parts = {}
        token = ACTIVE.set((drawing_id, parts))
        start = perf_counter()
        try:
            return original(drawing_id, *args, **kwargs)
        finally:
            ACTIVE.reset(token)
            emit(drawing_id, stage, perf_counter() - start, parts=parts)

    task.run = observed


def api_server():
    import uvicorn
    from app.api.v1.endpoints import drawings
    from app.main import app

    wrap(drawings, "convert_dwg_to_dxf", "conversion")
    wrap(drawings, "validate_uploaded_cad", "upload_validation")

    @app.middleware("http")
    async def benchmark_upload(request, call_next):
        key = request.headers.get("X-Mande-Benchmark-Run")
        if not key or request.url.path != "/api/v1/drawings/upload":
            return await call_next(request)
        token = ACTIVE.set((key, {}))
        started = perf_counter()
        try:
            response = await call_next(request)
        finally:
            ACTIVE.reset(token)
        emit(key, "upload_server", perf_counter() - started, status=response.status_code)
        return response

    uvicorn.run(app, host="0.0.0.0", port=8000)


def worker(role):
    from app.services import cad_parser, cad_sheets
    from app.workers import tasks
    from app.workers.celery_app import celery_app

    if role == "cad":
        wrap(cad_parser.CadParserService, "parse_dxf_file", "parse", substage=True)
        wrap(cad_sheets, "detect_sheets", "sheets", substage=True)
        for module, function, stage in (("cad_route_overlap", "overlap_length", "overlap"),
                                       ("cad_schedules", "read_schedules", "schedules")):
            name = f"app.services.{module}"
            if util.find_spec(name):
                wrap(import_module(name), function, stage, substage=True)
        wrap(tasks, "convert_dwg_to_dxf", "worker_conversion", substage=True)
        task_span(tasks.process_cad_drawing_task, "cad_task")
    else:
        task_span(tasks.map_and_calculate_boq_task, "calculation")
    queue = "cad_queue" if role == "cad" else "ai_queue"
    celery_app.worker_main(["worker", "-Q", queue, "--loglevel=info", "--concurrency=2", "-n", f"bench_{role}@%h"])


if __name__ == "__main__":
    role = sys.argv[1]
    if not Path("/app/app").is_dir() or role not in {"api", "cad", "ai"}:
        raise SystemExit("Expected the isolated service source mount and api/cad/ai role.")
    from sqlalchemy.engine import make_url
    from app.core.config import settings

    url = make_url(settings.DATABASE_URL_SYNC)
    if (url.host, url.database) != ("postgres", "mande_e2e"):
        raise SystemExit("Refusing to profile a non-isolated application service.")
    api_server() if role == "api" else worker(role)
