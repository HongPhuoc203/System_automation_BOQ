"""Write Phase 6 quantity, root-cause and table reports from read-only evidence."""

from argparse import ArgumentParser
import csv
from datetime import datetime, timezone
import json

from benchmarks.live import ROOT
from benchmarks.quote import read_quote
from benchmarks.run import CASES, REPORTS, read_case, saved_json, sha_file

from .extract import load_benchmarks
from .render import fmt, render
from .tables import reviewed_tables
from .value import rank, score


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=lambda path: ROOT / path, default=REPORTS / "phase6-evidence.json")
    args = parser.parse_args()
    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    if evidence["database"] != "mande_e2e" or evidence["read_only"] != "on":
        raise ValueError("Expected read-only mande_e2e provenance.")
    _, benchmarks = load_benchmarks(ROOT / evidence["benchmark_summary"])
    results = []
    data = evidence["cases"]
    for case_id, benchmark in benchmarks.items():
        manifest = read_case(CASES / case_id / "case.yaml")
        path = ROOT / manifest["quote"]["file"]
        if sha_file(path) != benchmark["inputs"]["quote"]["sha256"]:
            raise ValueError(f"{case_id}: the benchmark reference workbook changed.")
        source = data[case_id]
        inventory = source["table_inventory"]
        inventory["tables"].extend(reviewed_tables(inventory))
        quote, _, _ = read_quote(path, manifest["quote"]["sheets"])
        results.append(score(manifest, quote, benchmark, source))
    ranked = rank(results)
    write_csv(REPORTS / "phase6-switch-placements.csv", data["bn_dien"]["switches"],
              ["sheet", "sheet_id", "caption", "handle", "name", "layer", "result", "kept_sheet", "kept_sheet_id",
               "kept_handle", "local_distance_mm", "insert_m", "local_xy_m"])
    write_csv(REPORTS / "phase6-table-quantities.csv",
              ({**row, "case": name, "sheet": grid["sheet"], "table": grid.get("label", grid["table_handle"]),
                "header_handle": grid["table_handle"]} for name, probe in data.items()
               for grid in probe["table_inventory"]["tables"] for row in grid["rows"]),
              ["case", "sheet", "table", "header_handle", "quantity_handle", "name", "model", "description", "quantity", "unit"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = REPORTS / f"phase6_root_causes_{stamp}.md"
    target.write_text(render(results, evidence, ranked), encoding="utf-8")
    saved_json(target.with_suffix(".json"), {
        "cases": results, "ranking": ranked, "evidence": str(args.evidence.relative_to(ROOT)),
        "schedules": {name: probe["table_inventory"]["tables"] for name, probe in data.items()},
    })
    for case in results:
        print(case["case"], [(key, fmt(value["value"], 0), fmt(value["share_pct"])) for key, value in case["totals"].items()])
    print(target.relative_to(ROOT))


if __name__ == "__main__":
    main()
