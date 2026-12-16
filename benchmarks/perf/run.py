"""Upload original CAD inputs sequentially and collect isolated service timing spans."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, stdev
from subprocess import run
from time import perf_counter, sleep
from uuid import uuid4
import json

import httpx

from benchmarks.live import ROOT, command, get_json, verify_stack, wait_calculated
from benchmarks.run import REPORTS, saved_json, sha_file


MARKER = "MANDE_BENCHMARK_SPAN "
SERVICES = ("backend", "celery_cad_worker", "celery_ai_worker")
FIELDS = ("upload_to_calculated", "upload_http", "conversion", "upload_validation", "cad_task", "parse_total",
          "parse_core", "sheets", "overlap", "schedules", "calculation")


def service_spans(project, since, keys):
    records = {}
    for service in SERVICES:
        container, = command("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={project}",
                             "--filter", f"label=com.docker.compose.service={service}").decode().split()
        # Uvicorn and Celery send timing spans to different output streams.
        logs = run(["docker", "logs", "--since", since, container], capture_output=True, check=True, timeout=30)
        for line in (logs.stdout + b"\n" + logs.stderr).decode("utf-8", errors="replace").splitlines():
            if MARKER not in line:
                continue
            span = json.loads(line.split(MARKER, 1)[1])
            if span["key"] in keys:
                stage = span["stage"]
                if stage in records:
                    raise ValueError(f"Duplicate {stage} span for {keys}")
                records[stage] = span
    return records


def trial(client, project, path, timeout):
    key = uuid4().hex
    since = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    response = get_json(client, "POST", "/projects", 201, json={"code": f"BENCH-perf-{key[:10]}",
                        "name": "Isolated CAD timing trial", "quote_type": "PRIVATE", "pricing_date": "2026-12-02"})
    result = {"trace_id": key, "project_id": response["id"], "input": path.name, "format": path.suffix.lower(), "stages": {}}
    fields = result["stages"]
    start = perf_counter()
    status = None
    try:
        with path.open("rb") as file:
            upload = client.post("/drawings/upload", headers={"X-Mande-Benchmark-Run": key},
                                 data={"project_id": response["id"]}, files={"file": (path.name, file, "application/octet-stream")})
        fields["upload_http"] = perf_counter() - start
        result["http_status"] = upload.status_code
        if upload.status_code != 202:
            result.update(outcome="upload_rejected", detail=upload.text[:600])
        else:
            status = upload.json()
            final = wait_calculated(client, status, timeout, poll_interval=.25)
            fields["upload_to_calculated"] = perf_counter() - start
            result.update(outcome="calculated", drawing_id=final["id"], drawing_stats=final["parse_summary"])
    except (ValueError, httpx.HTTPError) as exc:
        result.update(outcome="pipeline_error", detail=str(exc))
    # The worker emits the calculation span immediately after committing CALCULATED.
    sleep(.5)
    spans = service_spans(project, since, {key, status["id"]} if status else {key})
    result["spans"] = spans
    for stage in ("conversion", "upload_validation", "cad_task", "calculation"):
        if stage in spans:
            fields[stage] = spans[stage]["seconds"]
    if "cad_task" in spans:
        parts = spans["cad_task"]["parts"]
        fields.update({part: parts[part] for part in ("sheets", "overlap", "schedules", "worker_conversion") if part in parts})
        if "parse" in parts:
            fields["parse_total"] = parts["parse"]
            fields["parse_core"] = parts["parse"] - sum(parts.get(part, 0.0) for part in ("sheets", "overlap", "schedules"))
    if result["outcome"] == "calculated" and not {"upload_validation", "parse_total", "sheets", "calculation"} <= fields.keys():
        result.update(outcome="incomplete_trace", detail="A service span did not arrive.")
    return result


def markdown(groups):
    output = ["# Phase 8 CAD timing", "",
              "Times are seconds. Parse core excludes sheet detection, route-overlap measurement and schedule reading. "
              "Upload validation includes conversion when present. Other upload time includes data transfer and storage. "
              "Client time ends at the first CALCULATED poll before unit confirmation. The calculation span includes mapping and persistence.", "",
              "| Revision | Input | Trial | Outcome | " + " | ".join(FIELDS) + " |",
              "| --- | --- | ---: | --- | " + " | ".join("---:" for _ in FIELDS) + " |"]
    for group in groups:
        trial_counts = Counter()
        for trial in group["trials"]:
            ext = trial["format"]
            trial_counts[ext] += 1
            output.append("| " + " | ".join([group["revision"], ext, str(trial_counts[ext]), trial["outcome"],
                                            *(f"{trial['stages'][key]:.3f}" if key in trial["stages"] else "—" for key in FIELDS)]) + " |")
    output += ["", "| Revision | Input | Stage | n | Mean | Min–max | Sample SD |",
               "| --- | --- | --- | ---: | ---: | ---: | ---: |"]
    for group in groups:
        for ext in dict.fromkeys(trial["format"] for trial in group["trials"]):
            for stage in FIELDS:
                values = [t["stages"][stage] for t in group["trials"] if t["format"] == ext and stage in t["stages"]]
                if values:
                    sd = f"{stdev(values):.3f}" if len(values) > 1 else "—"
                    output.append(f"| {group['revision']} | {ext} | {stage} | {len(values)} | {mean(values):.3f} | {min(values):.3f}–{max(values):.3f} | {sd} |")
    return "\n".join(output) + "\n"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--compose-project", default="mande_phase4b_e2e_20261216")
    parser.add_argument("--port", type=int, default=18000)
    parser.add_argument("--backend", type=Path, default=ROOT / "backend")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args()
    url = verify_stack(args.compose_project, args.port, args.backend)
    result = {"revision": args.revision, "input_hashes": {path.name: sha_file(path) for path in args.inputs}, "trials": []}
    with httpx.Client(base_url=url, trust_env=False, timeout=args.timeout) as client:
        for _ in range(args.count):
            for path in args.inputs:
                print(f"Timing {args.revision} {path.suffix} trial {1 + sum(t['format'] == path.suffix for t in result['trials'])}", flush=True)
                measured = trial(client, args.compose_project, path, args.timeout)
                result["trials"].append(measured)
                saved_json(args.output, result)
                print(measured["outcome"], {key: round(value, 3) for key, value in measured["stages"].items()}, flush=True)
    args.output.with_suffix(".md").write_text(markdown([result]), encoding="utf-8")


if __name__ == "__main__":
    main()
