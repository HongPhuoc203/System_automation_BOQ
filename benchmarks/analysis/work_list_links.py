"""Replay the production suggestion scorer against documented Work List links."""

from argparse import ArgumentParser
from decimal import Decimal
from pathlib import Path
from subprocess import check_output
from types import SimpleNamespace
import json
import sys

import yaml

from benchmarks.live import ROOT


def qualified_targets(evidence, case_id):
    case = next((case for case in evidence.get("cases", []) if case["case"] == case_id), {})
    return [{"quote_sheet": row["quote_sheet"], "quote_row": row["quote_row"], "families": row["sources"]}
            for row in case.get("rows", []) if row["state"] in {"a", "b"} and row["confidence"] == "high"]


def evaluate(ranked, reference, destinations, quantities):
    """A list-side hit finds any expected family. Accurate linked value requires all contributors."""
    line_hits = {1: 0, 3: 0}
    family_hits = {1: 0, 3: 0}
    relevant_by_family = {}
    value = {1: Decimal(0), 3: Decimal(0)}
    accurate = {1: Decimal(0), 3: Decimal(0)}
    documented_value = Decimal(0)
    documented_accurate = Decimal(0)
    missing_targets = 0
    for line_id, target in destinations.items():
        families = target["ids"]
        missing_targets += target["missing"]
        expected, line_value = reference[line_id]
        measured = sum((quantities[family] for family in families), Decimal(0))
        accepted = not target["missing"] and abs(measured - expected) <= abs(expected) * target["tolerance"] / 100
        documented_value += line_value
        if accepted:
            documented_accurate += line_value
        for family in families:
            relevant_by_family.setdefault(family, set()).add(line_id)
        for k in (1, 3):
            suggestions = {pair["cad_id"] for pair in ranked["by_line"].get(line_id, [])[:k]}
            if suggestions & families:
                line_hits[k] += 1
                value[k] += line_value
            if accepted and families and families <= suggestions:
                accurate[k] += line_value
    for family, lines in relevant_by_family.items():
        for k in (1, 3):
            family_hits[k] += bool(lines & {pair["line_id"] for pair in ranked["by_family"].get(family, [])[:k]})
    return {"lines": len(destinations), "families_found": len(relevant_by_family), "families_missing": missing_targets,
            "documented_linked_vnd": str(documented_value), "documented_accurate_vnd": str(documented_accurate),
            "metrics": {str(k): {"line_hits": line_hits[k], "family_hits": family_hits[k],
                                 "line_hit_rate": line_hits[k] / len(destinations) if destinations else None,
                                 "family_hit_rate": family_hits[k] / (len(relevant_by_family) + missing_targets)
                                 if relevant_by_family or missing_targets else None,
                                 "linked_vnd": str(value[k]), "linked_and_accurate_vnd": str(accurate[k])} for k in (1, 3)}}


def measure(report, manifest, targets, rank_suggestions):
    from benchmarks.quote import read_quote

    indexed_quote, _, _ = read_quote(ROOT / manifest["quote"]["file"], manifest["quote"]["sheets"])
    quote = indexed_quote.values()
    index = {(line.sheet, line.row): f"{line.sheet}:{line.row}" for line in quote}
    rows = [{"id": index[line.sheet, line.row], "sheet": line.sheet, "row_number": line.row,
             "description": line.description, "unit": line.unit, "list_quantity": str(line.quantity)} for line in quote]
    reference = {index[line.sheet, line.row]: (line.quantity, line.value or Decimal(0)) for line in quote}
    families = [SimpleNamespace(**{**row, "total_qty": Decimal(row["total_qty"]), "drawing_key": drawing["key"]})
                for drawing in report["drawings"] for row in drawing["rows"] if Decimal(row["total_qty"]) > 0]
    ranked = rank_suggestions(rows, families, {})
    destinations = {}
    for target in targets:
        key = index[target["quote_sheet"], target["quote_row"]]
        ids = set()
        missing = 0
        for source in target["families"]:
            found = [item.id for item in families if item.layer_name == source["layer"] and item.block_name == source.get("block")
                     and (not source.get("drawing") or item.drawing_key == source["drawing"])]
            if len(found) == 1:
                ids.add(found[0])
            else:
                missing += 1
        destinations[key] = {"ids": ids, "missing": missing, "tolerance": Decimal(str(target.get("tolerance_pct", 0)))}
    return evaluate(ranked, reference, destinations, {item.id: item.total_qty for item in families})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--mode", choices=("auto", "assisted"), required=True)
    parser.add_argument("--evidence", type=Path, help="JSON companion to the Phase 9 mapping-gap report")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    summary = json.loads(args.summary.read_text(encoding="utf-8"))
    if summary["benchmark_mode"] != args.mode:
        parser.error("The summary and requested mode must match.")
    evidence = json.loads(args.evidence.read_text(encoding="utf-8")) if args.evidence else {}
    sys.path.insert(0, str(ROOT / "backend"))
    from app.services.cad_work_links import rank_suggestions

    def git(*arguments):
        return check_output(["git", *arguments], cwd=ROOT, text=True).strip()

    result = {"mode": args.mode, "scorer_checkout": git("rev-parse", "HEAD"),
              "scorer_application_commit": git("log", "-1", "--format=%H", "--", "backend/app", "frontend/src"),
              "cad_checkout": summary["git_head"], "runtime_images": summary["runtime_images"],
              "dev_evidence": "Phase 9 documented, evidence-limited. Candidate-only and proxy lines are excluded.",
              "memory": "Empty for both modes. Assisted refers to the CAD takeoff decisions, not Work List confirmations.",
              "cases": {}}
    for stem in summary["dev"] + summary["heldout"]:
        report = json.loads(args.summary.with_name(stem + ".json").read_text(encoding="utf-8"))
        case = report["case_id"]
        manifest = yaml.safe_load((ROOT / "benchmarks" / "cases" / case / "case.yaml").read_text(encoding="utf-8"))
        targets = manifest.get("suggestion_links", []) if report["split"] == "heldout" else qualified_targets(evidence, case)
        measured = measure(report, manifest, targets, rank_suggestions) if targets else {"lines": 0, "reason": "No documented positive links"}
        result["cases"][case] = {"split": report["split"], "scope": report.get("scope"), **measured}
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
