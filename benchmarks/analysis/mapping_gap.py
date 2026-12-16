"""Read-only census of quote-line links, known takeoff gaps and candidate CAD families."""

from argparse import ArgumentParser
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import re

from benchmarks.quote import folded, unit_kind
from benchmarks.report import quantities
from benchmarks.run import CASES, REPORTS, read_case, saved_json

from .phase8 import load, reports, workbook
from .render import fmt, table
from .value import out_of_scope


STATES = {"a": "Linked with accurate quantity", "b": "Linked with wrong quantity", "c": "Measured family without a quote-line link",
          "d": "Takeoff gap in the evaluated scope", "e": "Cannot tell"}
COUNT_FAMILIES = {
    "outdoor HVAC": r"dan nong|out[ -]?door|conden(?:sing|ser) unit|odu|vc max series vrf|室外机",
    "indoor HVAC": r"dan lanh|in[ -]?door unit|idu|cassett(?:e|es|tes)|fcu|室内机",
    "branch joint": r"bo chia gas|bo chia ga|chia gas|refnet|branch joint",
    "panel": r"tu (?:dien|cap nguon|dieu khien|dong luc|tong|bom)|distribution board|panelboard|配电柜",
    "socket": r"o cam|sockets?|receptacles?|electrical outlet",
    "switch": r"cong tac|switch(?:es)?",
    "downlight": r"downlight|den am tran|den tron",
    "light fixture": r"den|luminaires?|light fixture|lamps?|灯具",
    "WC": r"bon cau|wc|toilet",
    "basin": r"lavabo|wash basin|washbasin|chau rua|chau ve sinh",
    "grab rail": r"tay vin|grab rails?|grab bars?",
    "floor drain": r"(?:gas|ga|pheu) thoat san|floor drains?",
    "pump": r"bom|pumps?",
    "tank": r"bon nuoc|tec nuoc|water tank",
    "camera": r"camera|cctv",
    "damper": r"damper|van gio",
    "diffuser": r"diffuser|grille|mieng gio|cua gio",
    "controller": r"(?:bo|day|man hinh) dieu khien|dieu khien (?:trung tam|day)|wired controller|remote controller",
    "dehumidifier": r"may hut am|dehumidifier",
}
ROUTE_FAMILIES = {
    "condensate": r"nuoc ngung|condensate|condens drain",
    "copper pipe": r"ong dong|copper pipe|refrigerant pipe",
    "tray": r"mang cap|thang cap|thang mang|cable tray|cable ladder",
    "duct": r"ong gio|air duct|duct",
    "conduit": r"ong luon|ong bao ve cap|conduit",
    "water pipe": r"ppr|upvc|hdpe|ong nuoc|water pipe|drain pipe|ong thoat",
    "electrical cable": r"cap (?:dien|nguon|dong luc|tin hieu)|day dien|cable|xlpe",
}
MEASUREMENT_TOKENS = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:k?w|hp|btu)\b|[øφ⌀]\s*\d+(?:[.,]\d+)?", re.I)
RULE_ITEMS = re.compile(r"^(?:gia do|be be tong|dai treo|bo treo|kep treo|bao on|cach nhiet|danh so|nhan danh dau)\b")


def family(text, dimension):
    normalized = re.sub(r"[_-]+", " ", folded(text))
    options = ROUTE_FAMILIES if dimension == "m" else COUNT_FAMILIES
    return next((name for name, pattern in options.items() if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", normalized)), None)


def row_state(expected, linked=None, tolerance_pct=0, family=False, verified_missing=False):
    if linked is not None:
        return "a" if abs(linked - expected) * 100 <= abs(expected) * tolerance_pct else "b"
    if family:
        return "c"
    return "d" if verified_missing else "e"


def socket_inventory(drawings, evidence, selector):
    options = selector.get("sheets", {})
    caption = options.get("caption_regex")
    chosen = {}
    for drawing in drawings:
        for sheet in drawing["sheets"]:
            if not sheet["included"] or (caption and not re.search(caption, folded(sheet["caption"]))):
                continue
            if options.get("labels") and sheet["label"] not in options["labels"]:
                continue
            chosen[sheet["label"]] = sheet["id"], drawing
    output = []
    anchor_blocks = {name.casefold() for name in selector.get("blocks", {})}
    for raw in evidence["inserts"]:
        if raw["sheet"] not in chosen:
            continue
        sheet_id, drawing = chosen[raw["sheet"]]
        matched = [(row["id"], part) for row in drawing["rows"] if (row["block_name"] or "").casefold() == raw["block"].casefold()
                   and row["layer_name"].casefold() == raw["layer"].casefold() and unit_kind(row["unit"]) == "count"
                   for part in row["sheet_breakdown"] if part["sheet_id"] == sheet_id]
        retained = sum(part["count"] for _, part in matched)
        suppressed = sum(part["saved_count"] for _, part in matched)
        high = any(w["code"] == "UNMAPPED_HIGH_COUNT_BLOCK" and (w.get("block") or "").casefold() == raw["block"].casefold()
                   for w in drawing["warnings"])
        exclusion = raw["excluded"] or ("high-count withholding" if high else "" if retained else
                                        "deduplicated" if suppressed else "no retained BOQ count on sheet")
        output.append({**raw, "retained": retained, "suppressed": suppressed, "exclusion": exclusion,
                       "socket_candidate": raw["block"].casefold() in anchor_blocks, "boq_ids": [row_id for row_id, _ in matched]})
    return output


def scope_labels(record):
    scopes = defaultdict(set)
    for anchor in record["anchors"]:
        labels = anchor["cad_selector"].get("sheets", {}).get("labels", [])
        for line in anchor["quote_lines"]:
            scopes[line["sheet"]].update(labels)
    return scopes


def scoped_quantity(row, labels, dimension):
    if not labels:
        return Decimal(row["total_qty"])
    key = "length_m" if dimension == "m" else "count"
    parts = [p for p in row["sheet_breakdown"] if p["label"] in labels and p.get(key) is not None]
    return sum((Decimal(str(p[key])) for p in parts), Decimal(0)) if parts else None


def quantity_source(row, scope, dimension, reason):
    return {"id": row["id"], "layer": row["layer_name"], "block": row["block_name"], "label": row["description"],
            "unit": row["unit"], "quantity": row["total_qty"], "scope_quantity": scoped_quantity(row, scope, dimension),
            "sheets": [part["label"] for part in row["sheet_breakdown"]], "reason": reason}


def schedule_cells(drawings):
    for drawing in drawings:
        for grid in drawing["schedules"]:
            for row in grid["rows"]:
                words = " ".join(cell["text"] for cell in row["cells"] if cell and "value" not in cell)
                for index in grid["numeric_columns"]:
                    cell = row["cells"][index]
                    if cell and "value" in cell:
                        yield {"sheet": grid["sheet"], "handle": cell["handle"], "value": cell["value"], "unit": cell.get("unit"),
                               "label": words, "family": family(words, "m" if unit_kind(cell.get("unit")) == "m" else "count")}


def assess(line, drawn, drawings, anchor, scope, schedules):
    dimension = "m" if unit_kind(line.unit) == "m" else "count"
    group = family(line.description, dimension)
    compatible = {key: row for key, row in drawn.items() if unit_kind(row["unit"]) == dimension}
    linked, reason, confidence, sources = None, "No defensible link or same-scope family was established.", "low", []
    exact = [row for row in compatible.values() if folded(row["description"]) == folded(line.description)
             and scoped_quantity(row, scope, dimension) is not None]
    if len(exact) == 1:
        row, = exact
        linked = scoped_quantity(row, scope, dimension)
        reason, confidence = "One existing BOQ description matches the full quote text and unit family.", "high"
        sources = [quantity_source(row, scope, dimension, "exact description")]
    scoped_anchor_sources = []
    if anchor:
        _, _, tokens = quantities(drawings, anchor["cad_selector"])
        scoped_anchor_sources = [quantity_source(drawn[key], scope, dimension, "declared benchmark family")
                                 for key in sorted({row_id for row_id, _ in tokens})]
        if linked is None and anchor["system_quantity"] is not None and len(anchor["quote_lines"]) == 1 and anchor["confidence"] == "high":
            linked = Decimal(anchor["system_quantity"])
            reason, confidence = "A documented high-confidence benchmark anchor links one quote line to this measured family.", "high"
            sources = scoped_anchor_sources

    hints, size_only = [], []
    requested = {re.sub(r"\s+", "", token) for token in MEASUREMENT_TOKENS.findall(folded(line.description))}
    for row in compatible.values():
        source = " ".join(str(value or "") for value in (row["description"], row["block_name"]))
        dimension_matches = bool(group and family(source, dimension) == group)
        authored = {re.sub(r"\s+", "", token) for token in MEASUREMENT_TOKENS.findall(folded(source))}
        match = bool(requested & authored)
        if dimension_matches or row in exact:
            hints.append((not match, scoped_quantity(row, scope, dimension) is None,
                          quantity_source(row, scope, dimension, "family and size token" if match else "family only")))
        elif group in {"outdoor HVAC", "indoor HVAC", "branch joint", "panel"} and match:
            size_only.append(quantity_source(row, scope, dimension, "size token only, device class unverified"))
    hints.sort(key=lambda entry: (entry[1], entry[0], entry[2]["id"]))
    scoped_hints = [source for _, outside, source in hints if not outside]
    # An explicitly missing scoped anchor is evidence of a gap for that specific takeoff,
    # even if the same generic family exists elsewhere or under another specification.
    missing = anchor is not None and anchor["system_quantity"] is None
    present = bool(scoped_anchor_sources or scoped_hints) and not missing
    if linked is None:
        sources = list({s["id"]: s for s in (*scoped_anchor_sources, *(hint[2] for hint in hints), *size_only)}.values())[:6]
        if missing:
            reason, confidence = "The declared CAD selector returned no measured contribution in this scope.", "medium"
        elif present:
            reason, confidence = "A measured family is present. The quote product, diameter, variant or individual line quantity is unresolved.", "medium"
    observed_schedule = [s for s in schedules if group and s["family"] == group]
    state = row_state(line.quantity, linked, Decimal(str(anchor["tolerance_pct"])) if anchor else 0, present, missing)
    return {"state": state, "quote_sheet": line.sheet.strip(), "quote_row": line.row, "text": line.description,
            "unit": line.unit, "quote_qty": line.quantity, "value_vnd": line.value, "linked_qty": linked,
            "family": group, "sources": sources, "schedule_evidence": observed_schedule, "scope_labels": sorted(scope),
            "reason": reason, "confidence": confidence,
            "anchor": anchor["id"] if anchor else None, "anchor_provisional": bool(anchor and anchor["confidence"] == "provisional")}


def raw_anchor_evidence(anchor, evidence):
    selector = anchor["cad_selector"]
    names = {name.casefold() for name in selector.get("blocks", {})}
    layer = selector.get("layer")
    matches = [row for row in evidence["inserts"] if row["block"].casefold() in names and (not layer or row["layer"] == layer)]
    if matches and selector.get("outline_width_mm") is not None:
        return [{"sheet": row["sheet"], "layer": row["layer"], "block": row["block"], "handles": [row["root_handle"]],
                 "note": f"Nested geometry at depth {row['max_depth']}."} for row in evidence["nested"] if row["block"].casefold() in names]
    if matches:
        return [{"sheet": row["sheet"], "layer": row["layer"], "block": row["block"], "handles": row["handles"][:3],
                 "note": row["excluded"]} for row in matches]
    return [{"sheet": row["sheet"], "layer": row["layer"], "block": row["type"], "handles": row["handles"][:3],
             "note": f"Named route in source sheet ({row['eligible_m']:.3f} eligible m)."}
            for row in evidence["routes"] if row["layer"] == layer]


def analyze(record, assisted, evidence):
    name = record["case_id"]
    config = read_case(CASES / name / "case.yaml")
    quote = workbook(record)
    scopes = scope_labels(record)
    anchors = {(r["sheet"], r["row"]): a for a in record["anchors"] for r in a["quote_lines"]}
    assisted_anchors = {row["id"]: row for row in assisted["anchors"]}
    drawings = record["drawings"]
    drawn = {row["id"]: row for drawing in drawings for row in drawing["rows"]}
    schedules = list(schedule_cells(drawings))
    rows, excluded = [], []
    for key, line in quote.items():
        anchor = anchors.get(key)
        reason = (out_of_scope(line, config["not_derivable"]["rules"])
                  or ("Support, finish or accessory quantity normally follows an installation rule" if RULE_ITEMS.search(folded(line.description)) else None))
        if reason and anchor is None:
            excluded.append({"sheet": line.sheet.strip(), "row": line.row, "text": line.description, "value_vnd": line.value, "reason": reason})
            continue
        result = assess(line, drawn, drawings, anchor, scopes[line.sheet], schedules)
        if anchor is not None:
            result["assisted_anchor_qty"] = assisted_anchors[anchor["id"]]["system_quantity"]
            if result["state"] == "d":
                result["raw_anchor_evidence"] = raw_anchor_evidence(anchor, evidence)
        if record.get("scope"):
            result["case_scope"] = record["scope"]
        rows.append(result)
    totals = defaultdict(lambda: {"lines": 0, "vnd": Decimal(0), "unpriced": 0})
    for row in rows:
        bucket = totals[row["state"]]
        bucket["lines"] += 1
        bucket["vnd"] += row["value_vnd"] or Decimal(0)
        bucket["unpriced"] += row["value_vnd"] is None
    assert len(rows) + len(excluded) == len(quote)
    known = sum((line.value or Decimal(0) for line in quote.values()), Decimal(0))
    grouped = sum((bucket["vnd"] for bucket in totals.values()), Decimal(0)) + sum((row["value_vnd"] or Decimal(0) for row in excluded), Decimal(0))
    assert abs(grouped - known) < Decimal("0.01")
    sockets = []
    for anchor in record["anchors"]:
        if anchor["cad_selector"].get("sheets", {}).get("caption_regex") and any(
                family(line["description"], "count") == "socket" for line in anchor["quote_lines"]):
            sockets.extend(socket_inventory(record["drawings"], evidence, anchor["cad_selector"]))
    return {"case": name, "scope": record.get("scope"), "totals": {key: totals[key] for key in STATES}, "rows": rows,
            "excluded": excluded, "quantity_unreadable": record["quote_lines_without_quantity"], "socket_inventory": sockets}


def row_evidence(row):
    live = [f"{s['id']} · {s['layer']} / {s['block'] or 'route'} · {s['quantity']} {s['unit']} total"
            + (f", {s['scope_quantity']} in scope" if row["scope_labels"] and s["scope_quantity"] is not None else "")
            + f" ({s['reason']}; {', '.join(s['sheets']) or 'no sheet attribution'})" for s in row["sources"]]
    return " / ".join(live) or "—"


def takeoff_reason(row):
    text = row["reason"]
    if row.get("assisted_anchor_qty") is not None and row["state"] in {"c", "d"}:
        text += f" Assisted anchor aggregate {row['assisted_anchor_qty']}."
    if raw := row.get("raw_anchor_evidence"):
        text += " Source candidates " + " / ".join(f"{r['sheet']} {r['layer']} / {r['block']} {', '.join(r['handles'])} {r['note']}" for r in raw[:6])
    return text


def markdown(results):
    text = ["# Phase 9 mapping-gap diagnostic", "",
            "This report reads the automatic BOQs and unchanged quote workbooks. Assisted quantities are shown separately where an anchor "
            "adds evidence. A confirmed link requires an exact existing BOQ description and unit, or a documented high-confidence "
            "single-line benchmark link. Grouped anchors and provisional aliases identify a family rather than assigning each SKU a quantity. "
            "A missing scoped anchor supports a takeoff gap. Other absent or ambiguous matches remain unknown. This classification does not write mappings.", ""]
    for case in results:
        text += [f"## {case['case']}", ""]
        if case["scope"]:
            text += ["Drawing and quote titles differ. Link and quantity confidence here is conditional on the benchmark scope.", ""]
        text += table(("State", "Meaning", "Lines", "Known pre-tax VND", "Unpriced"),
                      ([key, name, case["totals"][key]["lines"], fmt(case["totals"][key]["vnd"], 0), case["totals"][key]["unpriced"]]
                       for key, name in STATES.items()))
        skipped = sum((entry["value_vnd"] or Decimal(0) for entry in case["excluded"]), Decimal(0))
        text += [f"Excluded {len(case['excluded'])} rows worth {fmt(skipped, 0)} VND on known prices. "
                 f"{len(case['quantity_unreadable'])} rows had no readable quantity. The JSON records each exclusion and reason.", ""]
        text += table(("Quote row", "Quote text", "Qty / unit", "Known VND", "State / confidence", "Linked qty", "BOQ evidence", "Reason"),
                      ([f"{r['quote_sheet']}:{r['quote_row']}", r["text"], f"{fmt(r['quote_qty'],4)} {r['unit']}", fmt(r["value_vnd"], 0),
                        f"{r['state']} · {r['confidence']}", fmt(r["linked_qty"], 4), row_evidence(r), takeoff_reason(r)]
                       for r in case["rows"]))
        equipment = [r for r in case["rows"] if r["family"] in {"outdoor HVAC", "indoor HVAC", "branch joint", "panel", "socket"}]
        if equipment:
            text += ["### Equipment and sockets", "",
                     "Schedule cells corroborate a possible device class or model. They are source evidence and are not treated as measured BOQ rows.", ""]
            text += table(("Quote row", "Equipment", "State", "BOQ evidence", "Drawing schedule cells"),
                          ([f"{r['quote_sheet']}:{r['quote_row']}", r["text"], r["state"], row_evidence(r),
                            ", ".join(f"{s['sheet']}/{s['handle']} {s['value']} · {s['label']}" for s in r["schedule_evidence"][:8]) or "—"] for r in equipment))
        if case["socket_inventory"]:
            text += ["### Socket-sheet census", "",
                     "Every top-level INSERT family from the source scan appears below, including excluded layers and high-count blocks. "
                     "A retained non-socket family has a BOQ count but no established link to the socket quote rows.", ""]
            text += table(("Sheet", "Block", "Layer", "Raw", "Retained", "Dedup suppressed", "Excluded or scope", "BOQ IDs", "Example handles"),
                          ([r["sheet"], r["block"], r["layer"], r["count"], r["retained"], r["suppressed"],
                            r["exclusion"] or ("socket family" if r["socket_candidate"] else "other retained family"),
                            ", ".join(r["boq_ids"]), ", ".join(r["handles"][:5])] for r in case["socket_inventory"]))
    text += ["## Limits", "", "These states measure known links and observable drawing evidence in dev cases. Candidate labels can describe another model, "
             "scope or manufacturing convention. Workshop grouping and fixture aliases remain provisional. Prices are from the existing workbook values. "
             "This analysis cannot prove that a row without a positive signal is absent from the drawing, or establish the installation scope or device variants.", ""]
    return "\n".join(text)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--auto", type=Path, required=True)
    parser.add_argument("--assisted", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, default=REPORTS / "phase6-evidence.json")
    parser.add_argument("--output", type=Path, default=REPORTS / "phase9_mapping_gaps.md")
    args = parser.parse_args()
    auto, assisted = reports(args.auto, "auto"), reports(args.assisted, "assisted")
    raw = load(args.evidence)["cases"]
    results = []
    for name, record in auto.items():
        if record["self_test"]:
            continue
        comparison = assisted[name]
        if record["inputs"] != comparison["inputs"] or record["application_commit"] != comparison["application_commit"]:
            raise ValueError(f"{name}: automatic and assisted input provenance differs.")
        source, = record["inputs"]["drawings"]
        if raw[name]["sha256"] != source["sha256"]:
            raise ValueError(f"{name}: CAD evidence source hash differs.")
        cases = analyze(record, comparison, raw[name])
        results.append(cases)
        print(name, {key: (b["lines"], fmt(b["vnd"], 0)) for key, b in cases["totals"].items()},
              "socket sheet groups", len(cases["socket_inventory"]))
    args.output.write_text(markdown(results), encoding="utf-8")
    saved_json(args.output.with_suffix(".json"), {"auto_summary": str(args.auto), "assisted_summary": str(args.assisted), "cases": results})
    print(args.output)


if __name__ == "__main__":
    main()
