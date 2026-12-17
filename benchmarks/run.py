"""Run the live CAD accuracy benchmark from the repository root."""

from argparse import ArgumentParser
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import os
import sqlite3
import sys

import httpx
import yaml

from . import synthetic
from .assisted import DISCLAIMER, apply_actions, read_actions
from .live import ROOT, application_snapshot, collect_case, git, verify_stack
from .quote import NOT_DERIVABLE_RULES, read_quote, reference_lines
from .report import markdown, score, summary, value_accuracy


CASES = ROOT / "benchmarks" / "cases"
REPORTS = ROOT / "benchmarks" / "reports"
LEDGER = ROOT / "benchmarks" / ".state" / "heldout.sqlite3"


def sha_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_case(path):
    case = yaml.safe_load(path.read_text(encoding="utf-8"))
    if case["id"] != path.parent.name or case["split"] not in ("dev", "heldout"):
        raise ValueError(f"{path}: invalid case ID or split.")
    if case["project_mode"] not in ("PRIVATE", "STATE"):
        raise ValueError(f"{path}: invalid project mode.")
    if case.get("template"):
        if case["split"] != "heldout" or case["drawings"] or case["anchors"] or case["quote"]["file"]:
            raise ValueError(f"{path}: complete the case and remove the template flag before running.")
        return case
    if not case["drawings"] or not case["quote"]["sheets"] or not case["anchors"]:
        raise ValueError(f"{path}: drawings, quote sheets, and anchors are required.")
    if not case["pricing_date"] or (case["project_mode"] == "STATE" and not case.get("province_code")):
        raise ValueError(f"{path}: set a pricing date and an explicit province code for STATE.")
    allowed_units = (None, 1, 2, 4, 5, 6)
    if case["unit_confirmation"] not in allowed_units:
        raise ValueError(f"{path}: invalid unit confirmation.")
    draw_ids = {entry["id"] for entry in case["drawings"]}
    if len(draw_ids) != len(case["drawings"]) or any(entry.get("unit") not in allowed_units for entry in case["drawings"]):
        raise ValueError(f"{path}: duplicate drawing ID or invalid drawing unit.")
    for anchor in case["anchors"]:
        selector = anchor["cad_selector"]
        if anchor["confidence"] not in ("high", "provisional") or anchor["tolerance_pct"] < 0:
            raise ValueError(f"{path}: invalid confidence or tolerance for {anchor['id']}.")
        if not (selector.get("layer") or selector.get("blocks")) or not set(selector.get("drawings", [])) <= draw_ids:
            raise ValueError(f"{path}: invalid CAD selector for {anchor['id']}.")
        if any(Decimal(str(weight)) <= 0 for weight in selector.get("blocks", {}).values()):
            raise ValueError(f"{path}: non-positive block multiplier for {anchor['id']}.")
        if selector.get("sheets") and selector.get("measure", "horizontal") != "horizontal":
            raise ValueError(f"{path}: sheet breakdowns cannot measure total (including vertical) quantities.")
    if set(case["not_derivable"]["rules"]) - NOT_DERIVABLE_RULES.keys():
        raise ValueError(f"{path}: unknown not_derivable rule.")
    return case


def register_heldout(path, app_commit, allow_rerun, ledger):
    repo_path = path.relative_to(ROOT).as_posix()
    committed = git("show", f"HEAD:{repo_path}")
    if committed.replace(b"\r\n", b"\n") != path.read_bytes().replace(b"\r\n", b"\n"):
        raise ValueError(f"{repo_path} must be committed before running this held-out case.")
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS first_runs (case_id TEXT PRIMARY KEY, application_commit TEXT NOT NULL)")
        first = db.execute("SELECT application_commit FROM first_runs WHERE case_id = ?", (path.parent.name,)).fetchone()
        if first is None:
            db.execute("INSERT INTO first_runs VALUES (?, ?)", (path.parent.name, app_commit))
            return app_commit, False
        different = first[0] != app_commit
        if different and not allow_rerun:
            raise ValueError(f"{path.parent.name}: first held-out application commit was {first[0]}. "
                             "A different application commit requires --allow-rerun.")
        return first[0], different


def saved_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def run_one(path, case, client, snapshot, args, timestamp, plan=None, runtime_images=None):
    with TemporaryDirectory(prefix="mande-benchmark-") as temporary:
        base = Path(temporary) if case.get("self_test") else ROOT
        if case.get("self_test"):
            synthetic.generate(base)
        paths = [base / entry["file"] for entry in case["drawings"]]
        quote_path = base / case["quote"]["file"]
        reference, uncached, headers = read_quote(quote_path, case["quote"]["sheets"])
        groups = reference_lines(case["anchors"], reference)
        hashes = {"quote": {"file": case["quote"]["file"], "sha256": sha_file(quote_path)},
                  "drawings": [{"file": entry["file"], "sha256": sha_file(file)}
                               for entry, file in zip(case["drawings"], paths, strict=True)]}
        if application_snapshot() != snapshot:
            raise ValueError("The application or checkout changed after the benchmark started.")
        first, rerun = (None, False)
        if case["split"] == "heldout":
            first, rerun = register_heldout(path, snapshot["application_commit"], args.allow_rerun, LEDGER)
        begin = monotonic()
        project, drawings, seconds = collect_case(client, case, paths, args.timeout, args.mode)
        assistance = None
        if plan is not None:
            before = value_accuracy(score(case, reference, groups, drawings))
            actions = plan["actions"]
            drawings = apply_actions(client, project, drawings, actions, args.timeout)
            seconds = round(monotonic() - begin, 3)
        outcome = score(case, reference, groups, drawings)
        accuracy = value_accuracy(outcome)
        if plan is not None:
            delta = (accuracy["accurate_value_pct"] - before["accurate_value_pct"]
                     if accuracy["accurate_value_pct"] is not None else None)
            reduction = before["estimated_anchor_error_vnd"] - accuracy["estimated_anchor_error_vnd"]
            count = len(actions)
            assistance = {"label": DISCLAIMER, "decision_count": count, "actions": actions, "note": plan.get("note"),
                          "manifest_sha256": plan["sha256"], "before_actions": before, "gain_pct_points": delta,
                          "gain_per_decision_pct_points": delta / count if count and delta is not None else None,
                          "error_reduction_vnd": reduction, "error_reduction_per_decision_vnd": reduction / count if count else None}
        result = {
            **snapshot, "runtime_images": runtime_images or {},
            "case_id": case["id"], "split": case["split"], "mode": case["project_mode"],
            "scope": case.get("scope"), "self_test": case.get("self_test", False),
            "case_sha256": sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
            "first_heldout_application_commit": first, "rerun_after_code_change": rerun,
            "report_stem": f"{case['id']}_{timestamp}", "timestamp_utc": timestamp,
            "project_id": project, "seconds": seconds, "inputs": hashes, "quote_headers": headers,
            "quote_lines_without_quantity": uncached, "drawings": drawings, "benchmark_mode": args.mode,
            "assistance": assistance, "value_accuracy": accuracy, **outcome,
        }
        saved_json(REPORTS / (result["report_stem"] + ".json"), result)
        (REPORTS / (result["report_stem"] + ".md")).write_text(markdown(result), encoding="utf-8")
        if case.get("self_test"):
            synthetic.check(result)
        return result


def options():
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--case")
    group.add_argument("--all", action="store_true")
    group.add_argument("--split", choices=("dev", "heldout"))
    parser.add_argument("--allow-rerun", action="store_true", help="Permit and label a held-out run after an application change.")
    parser.add_argument("--mode", choices=("auto", "assisted"), default="auto")
    parser.add_argument("--compose-project", default=os.environ.get("MANDE_BENCHMARK_COMPOSE", "mande_phase4b_e2e_20261216"))
    parser.add_argument("--port", type=int, default=18000)
    parser.add_argument("--timeout", type=float, default=600, help="Case processing timeout in seconds.")
    return parser.parse_args()


def main():
    args = options()
    paths = sorted(CASES.glob("*/case.yaml"))
    if args.case:
        paths = [path for path in paths if path.parent.name == args.case]
    if not paths:
        raise ValueError(f"No case files found for {args.case or args.split or '--all'}.")
    selected, skipped, results, errors = [], [], [], []
    for path in paths:
        case = read_case(path)
        if args.split and case["split"] != args.split:
            continue
        if case.get("template"):
            skipped.append((case["id"], "template awaiting drawing and quote"))
        elif args.mode == "assisted" and (case["split"] != "dev" or case.get("self_test")):
            skipped.append((case["id"], "assisted decisions are limited to real dev cases"))
        elif args.mode == "assisted" and not path.with_name("assisted.yaml").is_file():
            skipped.append((case["id"], "no assisted plan declared"))
        else:
            selected.append((path, case))
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    REPORTS.mkdir(exist_ok=True)
    snapshot, runtime_images = {}, {}
    if selected:
        snapshot = application_snapshot()
        endpoint = verify_stack(args.compose_project, args.port, runtime_images=runtime_images)
        with httpx.Client(base_url=endpoint, timeout=args.timeout, trust_env=False) as client:
            for path, case in selected:
                print(f"Running {case['id']} [{case['split']}]", flush=True)
                try:
                    plan = None
                    if args.mode == "assisted":
                        plan_path = path.with_name("assisted.yaml")
                        plan = {**read_actions(plan_path), "sha256": sha_file(plan_path)}
                    result = run_one(path, case, client, snapshot, args, timestamp, plan, runtime_images)
                except (ValueError, OSError, httpx.HTTPError, KeyError, sqlite3.Error) as exc:
                    errors.append((case["id"], str(exc)))
                    print(f"FAILED {case['id']}: {exc}", file=sys.stderr, flush=True)
                    continue
                results.append(result)
                print(f"{result['report_stem']}.md · {result['seconds']:.3f}s · {result['anchor_statuses']}", flush=True)
    overview = summary(results, skipped, args.mode, {**snapshot, "runtime_images": runtime_images})
    if errors:
        overview += "\n## Failed\n\n" + "\n".join(f"- {case} · {message}" for case, message in errors) + "\n"
    out = REPORTS / f"summary_{timestamp}.md"
    out.write_text(overview, encoding="utf-8")
    saved_json(out.with_suffix(".json"), {
        **snapshot, "runtime_images": runtime_images,
        "benchmark_mode": args.mode,
        "dev": [result["report_stem"] for result in results if result["split"] == "dev" and not result["self_test"]],
        "heldout": [result["report_stem"] for result in results if result["split"] == "heldout"],
        "self_test": [result["report_stem"] for result in results if result["self_test"]],
        "skipped": skipped, "failed": errors,
    })
    print(overview, end="")
    print(out.relative_to(ROOT))
    return int(bool(errors))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError) as exc:
        print(f"Benchmark stopped: {exc}", file=sys.stderr)
        raise SystemExit(1)
