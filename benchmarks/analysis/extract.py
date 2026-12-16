"""Capture read-only database and drawing evidence for the Phase 5 dev run."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import json

from benchmarks.live import ROOT, application_snapshot
from benchmarks.quote import folded
from benchmarks.run import REPORTS, saved_json, sha_file

from .cad import LABEL_SEARCH, Scan, frame_regions, trace_switches
from .db import evidence
from .tables import inventory


DEV = {"bn_nuoc", "bn_dien", "bg_cn1_2f"}
WORKSHOP = {"S05": "3", "S07": "3", "S06": "5", "S10": "5", "S12": "5"}


def load_benchmarks(summary_path=None):
    paths = [summary_path] if summary_path else sorted(REPORTS.glob("summary_*.json"), reverse=True)
    for summary in paths:
        record = json.loads(summary.read_text(encoding="utf-8"))
        if record.get("benchmark_mode", "auto") == "assisted":
            continue
        listed = record["dev"]
        if {stem.rsplit("_", 1)[0] for stem in listed} == DEV:
            return summary, {stem.rsplit("_", 1)[0]:
                             json.loads((summary.parent / (stem + ".json")).read_text(encoding="utf-8")) for stem in listed}
    raise ValueError("A Phase 5 summary containing all three dev cases is required.")


def layer_totals(records):
    result = defaultdict(lambda: {"count": 0, "m": 0.0, "handles": [], "eligible_m": 0.0})
    for row in records:
        for sheet, length in (row["sheets"] or {"outside": row["m"]}).items():
            bucket = result[sheet, row["layer"], row["type"], row["family"]]
            bucket["count"] += 1
            bucket["m"] += length
            bucket["eligible_m"] += row["eligible_sheets"].get(sheet, 0)
            if len(bucket["handles"]) < 10:
                bucket["handles"].append(row["handle"])
    return [{"sheet": key[0], "layer": key[1], "type": key[2], "family": key[3], **value}
            for key, value in sorted(result.items())]


def summarize_inserts(inserts):
    groups = defaultdict(lambda: {"count": 0, "handles": []})
    for item in inserts:
        key = (item["sheet"], item["block"], item["layer"], item["excluded_candidate"])
        bucket = groups[key]
        bucket["count"] += 1
        if len(bucket["handles"]) < 10:
            bucket["handles"].append(item["handle"])
    return [dict(sheet=key[0], block=key[1], layer=key[2], excluded=key[3], **value)
            for key, value in sorted(groups.items())]


def snapshot_scan(name, reference, live):
    source = reference["inputs"]["drawings"][0]
    file = ROOT / source["file"]
    if source["sha256"] != live["source_sha256"] or sha_file(file) != source["sha256"]:
        raise ValueError(f"{name}: saved report, database and local DXF hashes differ.")
    saved = reference["drawings"][0]
    saved_items = {item["id"]: (item["horizontal_qty"], item["total_qty"], item["sheet_breakdown"]) for item in saved["rows"]}
    live_items = {item["id"]: (item["horizontal_qty"], item["total_qty"], item["sheet_breakdown"]) for item in live["items"]}
    if live["status"] != "CALCULATED" or saved_items != live_items:
        raise ValueError(f"{name}: saved report and current isolated BOQ differ.")
    keys = ("label", "confirmed", "included", "floor_guess", "workshop_guess", "discipline_guess", "bounds")
    if ({s["id"]: [s[key] for key in keys] for s in saved["sheets"]} !=
            {s["id"]: [s[key] for key in keys] for s in live["sheets"]}):
        raise ValueError(f"{name}: saved report and isolated sheet metadata differ.")
    print(f"{name}: {len(live_items)} BOQ rows and {len(live['sheets'])} sheets agree with the read-only database.", flush=True)
    scan = Scan(file, live, name).inspect()
    print(f"{name}: scanned {len(scan.inserts)} top-level INSERTs, {len(scan.route_info)} candidate routes, "
          f"and {len(scan.labels)} text cells.", flush=True)
    switches = trace_switches(file, live, frame_regions(live["sheets"])) if name == "bn_dien" else []
    if switches:
        traced = Counter((item["sheet_id"], item["name"], item["layer"], item["result"]) for item in switches)
        persisted = Counter()
        for row in saved["rows"]:
            if row["block_name"] in {"*U159", "*U160", "*U161", "*U168", "*U169", "*U170"}:
                for part in row["sheet_breakdown"] or []:
                    persisted[part["sheet_id"], row["block_name"], row["layer_name"], "kept"] += part["count"]
                    persisted[part["sheet_id"], row["block_name"], row["layer_name"], "suppressed"] += part["saved_count"]
        if traced != persisted:
            raise ValueError(f"Switch replay did not match the live per-sheet breakdown: {traced-persisted}, {persisted-traced}")
        print(f"{name}: switch replay reconciled {len(switches)} INSERT decisions with the saved BOQ.", flush=True)
    routes = layer_totals(scan.route_info.values())
    proximity = scan.proximity()
    if name == "bg_cn1_2f":
        # Verify that the analysis recognized CAD-escaped layer names and used
        # the same included-sheet clipping as the saved merge.
        for layer in ("1. ỐNG ĐỒNG", "1. ỐNG NƯỚC NGƯNG"):
            expected = next(float(row["horizontal_qty"]) for row in saved["rows"]
                            if row["layer_name"] == layer and not row["block_name"])
            measured = sum(row["eligible_m"] for row in routes if row["layer"] == layer)
            if abs(measured-expected) > .0001:
                raise ValueError(f"{layer}: route replay {measured} m differs from the saved BOQ {expected} m.")
    return {
        "drawing_id": saved["id"], "sha256": source["sha256"], "file": source["file"],
        "sheets": live["sheets"], "warnings": live["warnings"], "boq_rows": len(live_items),
        "inserts": summarize_inserts(scan.inserts), "nested": scan.nested, "switches": switches,
        "routes": routes, "copper_overlap": scan.copper_overlap(WORKSHOP) if name == "bg_cn1_2f" else {},
        "workshop_5": {"condensate_candidates": [row for row in routes if row["family"] == "condensate"
                                                 and WORKSHOP.get(row["sheet"]) == "5"]} if name == "bg_cn1_2f" else None,
        "proximity": proximity, "label_count": len(scan.labels),
        "included_plan_text_count": sum(item["layout"] == "Model" and item["sheet"] in
                                       {s.label for s in scan.takeoff.included if s.type_guess == "plan"}
                                       for item in scan.labels),
        "table_inventory": inventory(scan),
        "text_evidence": [label for label in scan.labels if LABEL_SEARCH.search(folded(label["text"]))],
    }


def main():
    opts = ArgumentParser(description=__doc__)
    opts.add_argument("--summary", type=lambda p: ROOT / p)
    opts.add_argument("--compose-project", default="mande_phase4b_e2e_20261216")
    opts.add_argument("--output", type=lambda p: ROOT / p, default=REPORTS / "phase6-evidence.json")
    args = opts.parse_args()
    summary, benchmarks = load_benchmarks(args.summary)
    snapshot = application_snapshot()
    if {r["application_commit"] for r in benchmarks.values()} != {snapshot["application_commit"]}:
        raise ValueError("The application checkout differs from the Phase 5 benchmark application commit.")
    data = evidence(args.compose_project, [run["drawings"][0]["id"] for run in benchmarks.values()])
    by_id = {entry["id"]: entry for entry in data["drawings"]}
    result = {"benchmark_summary": str(summary.relative_to(ROOT)), "database": data["database"],
              "schema": data["version"], "read_only": data["read_only"], "application_commit": snapshot["application_commit"],
              "cases": {}}
    for name, reference in benchmarks.items():
        result["cases"][name] = snapshot_scan(name, reference, by_id[reference["drawings"][0]["id"]])
        saved_json(args.output, result)
    print(args.output.relative_to(ROOT), flush=True)


if __name__ == "__main__":
    main()
