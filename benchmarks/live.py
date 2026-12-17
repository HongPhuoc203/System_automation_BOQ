"""Isolated stack checks and the live upload-to-BOQ sequence."""

from hashlib import sha256
from pathlib import Path
from subprocess import run
from time import monotonic, sleep
from uuid import uuid4
import json

import httpx


ROOT = Path(__file__).resolve().parents[1]
APP_PATHS = (
    "backend/app", "backend/alembic", "backend/alembic.ini", "backend/requirements.txt", "backend/Dockerfile",
    "frontend/src", "frontend/package.json", "frontend/package-lock.json", "docker-compose.yml",
)
SERVICES = ("backend", "celery_cad_worker", "celery_ai_worker", "postgres")


def command(*args, data=None):
    result = run(args, input=data, capture_output=True, cwd=ROOT, timeout=120, check=False)
    if result.returncode:
        raise ValueError(f"{' '.join(args[:3])} failed: {result.stderr.decode('utf-8', errors='replace').strip()}")
    return result.stdout


def git(*args):
    return command("git", *args)


def application_snapshot():
    if git("status", "--porcelain=v1", "--untracked-files=all", "--", *APP_PATHS).strip():
        raise ValueError("Application sources must match a committed snapshot before running the benchmark.")
    return {
        "git_head": git("rev-parse", "HEAD").decode().strip(),
        "application_commit": git("log", "-1", "--format=%H", "--", *APP_PATHS).decode().strip(),
    }


def verify_stack(compose_project, port, backend=None, *, runtime_images=None):
    containers = {}
    for service in SERVICES:
        ids = command("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={compose_project}",
                      "--filter", f"label=com.docker.compose.service={service}").decode().split()
        if len(ids) != 1:
            raise ValueError(f"Expected one running {service} in isolated Compose project {compose_project}.")
        containers[service] = ids[0]
    if compose_project == "mande" or containers["postgres"] == command(
        "docker", "ps", "-q", "--filter", "name=^/me_postgres$"
    ).decode().strip():
        raise ValueError("The primary stack cannot run benchmarks.")
    bound = command("docker", "port", containers["backend"], "8000/tcp").decode().splitlines()
    if f"127.0.0.1:{port}" not in bound:
        raise ValueError(f"The isolated backend must be published on 127.0.0.1:{port}.")

    backend = backend or ROOT / "backend"
    files = sorted(path.relative_to(backend).as_posix() for path in (backend / "app").rglob("*.py"))
    runtime_check = """
import hashlib, json, pathlib, sys
from sqlalchemy import create_engine, make_url, text
from app.core.config import settings
url = make_url(settings.DATABASE_URL_SYNC)
if url.database != "mande_e2e" or url.host != "postgres":
    raise SystemExit("Service database is not the isolated mande_e2e database.")
with create_engine(url).connect() as connection:
    if connection.scalar(text("SELECT current_database()")) != "mande_e2e":
        raise SystemExit("Connected to the wrong database.")
files = json.load(sys.stdin)
print(json.dumps({name: hashlib.sha256(pathlib.Path(name).read_bytes()).hexdigest() for name in files}))
"""
    expected = {name: sha256((backend / name).read_bytes()).hexdigest() for name in files}
    for service in SERVICES[:-1]:
        result = command("docker", "exec", "-i", containers[service], "python", "-c", runtime_check,
                         data=json.dumps(files).encode())
        if json.loads(result) != expected:
            raise ValueError(f"{service} source differs from the benchmark checkout.")
    if runtime_images is not None:
        output = command("docker", "inspect", "--format", "{{.Config.Image}} {{.Image}}", *containers.values())
        runtime_images.update(zip(containers, output.decode().splitlines(), strict=True))
    return f"http://127.0.0.1:{port}/api/v1"


def get_json(client, method, endpoint, expected=200, **kwargs):
    response = client.request(method, endpoint, **kwargs)
    if response.status_code != expected:
        raise ValueError(f"{method} {endpoint}: HTTP {response.status_code} {response.text[:800]}")
    return response.json()


def wait_calculated(client, status, timeout, poll_interval=1):
    deadline = monotonic() + timeout
    while status["status"] not in ("CALCULATED", "FAILED"):
        if monotonic() >= deadline:
            raise ValueError(f"{status['id']}: timed out waiting for CALCULATED ({status['status']}).")
        sleep(poll_interval)
        status = get_json(client, "GET", f"/drawings/{status['id']}/status")
    if status["status"] != "CALCULATED":
        raise ValueError(f"{status['id']}: pipeline failed: {status.get('error_message')}")
    return status


def read_drawing(client, drawing, status=None):
    endpoint = f"/drawings/{drawing['id']}"
    if status is None:
        status = get_json(client, "GET", endpoint + "/status")
    return {**drawing, "declared_units": status.get("insunits"), "confirmed_units": status.get("units_confirmed"),
            "warnings": status["warnings"], "sheets": get_json(client, "GET", endpoint + "/sheets"),
            "rows": get_json(client, "GET", endpoint + "/boq"),
            "schedules": get_json(client, "GET", endpoint + "/cad-schedules")}


def collect_case(client: httpx.Client, case, paths, timeout, benchmark_mode="auto", poll_interval=1):
    started = monotonic()
    metadata = {
        "code": f"BENCH-{benchmark_mode}-{case['id']}-{uuid4().hex[:10]}",
        "name": f"Accuracy benchmark · {case['id']} · {benchmark_mode}",
        "quote_type": case["project_mode"],
        "pricing_date": case["pricing_date"],
    }
    if case.get("province_code"):
        metadata["province_code"] = case["province_code"]
    project = get_json(client, "POST", "/projects", 201, json=metadata)
    drawings = []
    for entry, path in zip(case["drawings"], paths, strict=True):
        begin = monotonic()
        with path.open("rb") as stream:
            status = get_json(client, "POST", "/drawings/upload", 202, data={
                "project_id": project["id"], "floor_name": "Accuracy benchmark",
            }, files={"file": (path.name, stream, "application/octet-stream")})
        upload_seconds = monotonic() - begin
        endpoint = f"/drawings/{status['id']}"
        status = wait_calculated(client, status, timeout, poll_interval)
        calculated_seconds = monotonic() - begin
        unconfirmed_warnings = status["warnings"]
        target_unit = entry.get("unit", case["unit_confirmation"])
        if target_unit is not None:
            status = get_json(client, "PATCH", endpoint + "/units", json={"units_confirmed": target_unit})
            if status["units_confirmed"] != target_unit:
                raise ValueError(f"{path.name}: unit confirmation did not persist.")
        drawings.append(read_drawing(client, {
            "key": entry["id"], "id": status["id"], "filename": path.name,
            "upload_seconds": round(upload_seconds, 3), "seconds": round(monotonic() - begin, 3),
            "upload_to_calculated_seconds": round(calculated_seconds, 3),
            "warnings_before_unit_confirmation": unconfirmed_warnings,
        }, status))
    return project["id"], drawings, round(monotonic() - started, 3)
