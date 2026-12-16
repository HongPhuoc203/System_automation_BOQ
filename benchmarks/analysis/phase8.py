"""Reconcile Phase 8 runs with quoted quantities and handle-level drawing evidence."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
import json
import re

import ezdxf
from ezdxf.math import Matrix44
from shapely.geometry import LineString, Point

from benchmarks.live import ROOT
from benchmarks.quote import folded, read_quote
from benchmarks.run import CASES, REPORTS, read_case, saved_json, sha_file

from .cad import LINE_TYPES, Scan, layer_family
from .render import fmt, table


PIPE_FAMILIES = {"pipe", "copper", "condensate"}
DIAMETER = re.compile(r"(?:^ong dong\s*[øφ⌀]?\s*|[øφ⌀]\s*)(\d+(?:[.,]\d+)?)")
PIPE_SPEC = re.compile(r"\b(ppr|upvc|hdpe)\b[^\n]{0,35}?\bdn?\s*(\d+)\b")
QUOTE_NOTE = re.compile(r"\b(?:hao hut|du phong|du tru|he so|phu kien|bao on|cach nhiet|co noi|cut noi|te noi|con thu|refnet|chia gas|fittings?)\b")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def reports(path, mode):
    summary = load(path)
    if summary.get("benchmark_mode") != mode or summary["failed"]:
        raise ValueError(f"Expected a complete {mode} benchmark summary.")
    return {result["case_id"]: result for stem in summary["dev"] + summary["self_test"]
            if (result := load(path.parent / f"{stem}.json"))}


def anchor(record, name):
    return next(entry for entry in record["anchors"] if entry["id"] == name)


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def diameter(value):
    match = DIAMETER.search(folded(value))
    return Decimal(match[1].replace(",", ".")) if match else None


def workbook(record):
    manifest = read_case(CASES / record["case_id"] / "case.yaml")
    path = ROOT / manifest["quote"]["file"]
    if sha_file(path) != record["inputs"]["quote"]["sha256"]:
        raise ValueError(f"{path.name}: quote bytes diverge from the benchmark.")
    return read_quote(path, manifest["quote"]["sheets"])[0]


def copper(record, phase6):
    drawing, = record["drawings"]
    workshop_by_heading = {entry["table_handle"]: entry["workshop_guess"] for entry in phase6["schedules"][record["case_id"]]}
    schedule = defaultdict(list)
    for grid in drawing["schedules"]:
        if grid["confidence"] != "high":
            continue
        heading = next(cell["handle"] for cell in grid["header"] if folded(cell["text"]) == "quantity")
        columns = {folded(cell["text"]): idx for idx, cell in enumerate(grid["header"])}
        for row in grid["rows"]:
            fields = row["cells"]
            desc = fields[columns["description"]] or {}
            if folded(desc.get("text")) != "copper pipe":
                continue
            qty = fields[columns["quantity"]]
            if qty.get("unit") != "m" or heading not in workshop_by_heading:
                raise ValueError("A persisted copper schedule has no verified workshop or metre unit.")
            size = diameter(fields[columns["model"]]["text"])
            schedule[workshop_by_heading[heading], size].append((Decimal(qty["value"]), grid["sheet"], qty["handle"]))

    quote = workbook(record)
    output, totals, declared, unmatched_schedule = [], [], set(), []
    for source in (a for a in record["anchors"] if a["id"].endswith("_copper")):
        workshop = source["id"].split("_")[1]
        matched_sizes = set()
        raw = merged = Decimal(0)
        layer, = [r for r in drawing["rows"] if r["layer_name"] == source["cad_selector"]["layer"] and r["block_name"] is None]
        for part in layer["sheet_breakdown"]:
            if part["label"] in source["cad_selector"]["sheets"]["labels"]:
                raw += Decimal(str(part["raw_length_m"]))
                merged += Decimal(str(part["merged_length_m"]))
        for ref in source["quote_lines"]:
            label = ref["description"]
            size = diameter(label)
            term = Decimal("9.52") if size == Decimal("9.5") else size
            found = schedule.get((workshop, term), [])
            schedule_m = sum((item[0] for item in found), Decimal(0)) if found else None
            if found:
                matched_sizes.add(term)
            qty = Decimal(ref["quantity"])
            declared.add((ref["sheet"], ref["row"]))
            output.append({"workshop": workshop, "quote_row": ref["row"], "text": label, "diameter_mm": size, "quote_m": qty,
                           "schedule_diameter_mm": term if found else None, "schedule_m": schedule_m,
                           "quote_schedule_ratio": ratio(qty, schedule_m), "plan_raw_m": None, "plan_merged_m": None,
                           "quote_plan_raw_ratio": None, "quote_plan_merged_ratio": None,
                           "confidence": "provisional nominal alias" if found and term != size else "same diameter" if found else "unmatched diameter",
                           "cells": [f"{sheet}/{handle}" for _, sheet, handle in found]})
        for (owner, size), cells in schedule.items():
            if owner == workshop and size not in matched_sizes:
                unmatched_schedule.append((workshop, size, sum(c[0] for c in cells), ", ".join(f"{c[1]}/{c[2]}" for c in cells)))
        target = Decimal(source["expected_quantity"])
        measured_schedule = sum(t[0] for (owner, _), cells in schedule.items() if owner == workshop for t in cells)
        totals.append({"workshop": workshop, "quote": target, "schedule": measured_schedule, "raw": raw, "merged": merged})
    for key, line in quote.items():
        if folded(line.description).startswith("ong dong") and line.unit.casefold() == "m" and diameter(line.description) and key not in declared:
            raise ValueError(f"A priced copper-type quote line is outside the declared groups: {line.sheet}:{line.row}")
    notes = [(line.sheet.strip(), line.row, line.description) for line in quote.values() if QUOTE_NOTE.search(folded(line.description))]
    return {"diameters": output, "totals": totals, "schedule_only_sizes": unmatched_schedule, "quote_notes": notes}


def copper_md(result):
    lines = ["## BG VRF copper by workshop and diameter", "",
             "The persisted table header handles identify the workshop associations documented in Phase 6. Plan layers lack verified "
             "diameter attribution. The per-diameter plan and quote/plan cells therefore have no value. Workshop totals give the direct plan comparison. "
             "The Ø9.5 → Ø9.52 comparison is provisional. Ø19.5 stays unmatched to the Ø19.1 schedule.", ""]
    lines += table(("Workshop", "Quote row", "Diameter mm", "Quote m", "Schedule m", "Plan raw m", "Plan merged m",
                    "Quote/schedule", "Quote/raw", "Quote/merged", "Schedule handles", "Match"),
                   ([r["workshop"], r["quote_row"], fmt(r["diameter_mm"], 2), fmt(r["quote_m"]), fmt(r["schedule_m"]), "—", "—",
                     fmt(r["quote_schedule_ratio"], 3), "—", "—", ", ".join(r["cells"]), r["confidence"]] for r in result["diameters"]))
    lines += table(("Workshop", "Quote m", "Schedule m", "Plan raw m", "Plan merged m", "Quote/schedule", "Quote/raw", "Quote/merged", "Closest source"),
                   ([r["workshop"], *(fmt(r[key]) for key in ("quote", "schedule", "raw", "merged")),
                     *(fmt(ratio(r["quote"], r[key]), 3) for key in ("schedule", "raw", "merged")),
                     min(("schedule", "raw", "merged"), key=lambda key: abs(r["quote"] - r[key]))] for r in result["totals"]))
    for total in result["totals"]:
        ratios = [r["quote_schedule_ratio"] for r in result["diameters"] if r["workshop"] == total["workshop"] and r["quote_schedule_ratio"] is not None]
        lines.append(f"- Workshop {total['workshop']} quote/schedule ratios range from {fmt(min(ratios), 3)} to {fmt(max(ratios), 3)}. "
                     + ", ".join(f"{name} absolute difference {fmt(abs(total['quote']-total[name]))} m" for name in ("schedule", "raw", "merged")) + ".")
    lines += ["", "These ratios vary by diameter. Absolute differences compare sources at workshop level. Insulation or separate accessories may change the scope. "
              "The workbook text does not quantify a waste factor for the copper rows.", "",
              "Schedule diameters with no same-diameter copper quote match", ""]
    lines += table(("Workshop", "Schedule diameter mm", "Schedule m", "Quantity handles"), result["schedule_only_sizes"])
    lines += ["Quote rows mentioning allowances, fittings or insulation", ""]
    lines += table(("Quote sheet", "Row", "Workbook text"), result["quote_notes"])
    return lines


def nested_geometry(scan, entity, matrix=None, parents=(), inherited="0", depth=0):
    block = entity.block()
    if block is None or block.name in parents:
        return
    for insert in entity.multi_insert() if entity.mcount > 1 else (entity,):
        transform = insert.matrix44() @ (matrix if matrix is not None else Matrix44())
        layer = insert.dxf.layer if insert.dxf.layer != "0" else inherited
        for child in block:
            kind = child.dxftype()
            child_layer = child.dxf.layer if child.dxf.layer != "0" else layer
            if kind == "INSERT":
                yield from nested_geometry(scan, child, transform, (*parents, block.name), layer, depth+1)
            elif kind in (LINE_TYPES - {"CIRCLE"}) | {"LEADER", "MLINE"}:
                try:
                    if kind in {"LEADER", "MLINE"}:
                        points = child.vertices if kind == "LEADER" else (vertex.location for vertex in child.vertices)
                        locations = [(v.x * scan.scale, v.y * scan.scale) for v in transform.transform_vertices(points)]
                        geometry = LineString(locations) if len(locations) >= 2 else None
                    else:
                        geometry = scan.parser._entity_to_linestring_m(child.copy().transform(transform), scan.scale, scan.flat)
                except (ValueError, ArithmeticError, NotImplementedError, ezdxf.DXFError):
                    continue
                if geometry is not None and geometry.length > 0:
                    yield child.dxf.handle, child_layer, kind, depth+1, geometry


def scan_bn_nuoc(record, evidence):
    path = ROOT / record["inputs"]["drawings"][0]["file"]
    drawing, = record["drawings"]
    archived_frames = {sheet["label"]: sheet for sheet in evidence["sheets"]}
    frames = []
    for sheet in drawing["sheets"]:
        archived = archived_frames[sheet["label"]]
        if sheet["bounds"] != archived["bounds"]:
            raise ValueError(f"{sheet['label']}: live and archived CAD frame bounds differ.")
        frames.append({**archived, **sheet})
    scan = Scan(path, {**drawing, "sheets": frames, "units_confirmed": drawing["confirmed_units"], "block_rules": []}, record["case_id"]).inspect()
    labels = [r for r in scan.proximity() if r["size_class"] == "pipe"]
    if {r["handle"] for r in labels} != {r["handle"] for r in evidence["proximity"]}:
        raise ValueError("BN NUOC label handles no longer agree with the Phase 6 evidence.")
    nested = {}
    for label in labels:
        point = Point(*label["point"])
        routes = [(part.distance(point), handle, layer) for handle, layer, family, part, _ in scan.route_parts[label["sheet"]]
                  if family in PIPE_FAMILIES]
        label["nearest_eligible_outside_radius"] = min(routes) if routes else None
        path = label["handle"].partition("/")
        if path[1] and path[0] not in nested:
            parent = scan.doc.entitydb.get(path[0])
            nested[path[0]] = (parent.dxf.name, list(nested_geometry(scan, parent))) if parent is not None and parent.dxftype() == "INSERT" else (None, [])
        parent_name, parts = nested.get(path[0], (None, []))
        label["parent_block"] = parent_name
        local = [(geom.distance(point), handle, layer, kind, depth) for handle, layer, kind, depth, geom in parts
                 if layer_family(layer) in PIPE_FAMILIES and kind in LINE_TYPES]
        label["nearest_nested_pipe"] = min(local) if local else None
        leaders = [(Point(coord).distance(point), handle, Point(geometry.coords[-1 if index == 0 else 0]))
                   for handle, _, kind, _, geometry in parts if kind == "LEADER"
                   for index, coord in enumerate((geometry.coords[0], geometry.coords[-1]))]
        label["leader_candidate"] = None
        if leaders:
            distance, handle, tip = min(leaders, key=lambda row: (row[0], row[1]))
            if distance <= label["matched_within_m"]:
                candidates = [(geom.distance(tip), child, layer, kind, depth) for child, layer, kind, depth, geom in parts
                              if kind != "LEADER" and geom.distance(tip) <= label["matched_within_m"]]
                label["leader_candidate"] = {"handle": handle, "label_end_m": distance,
                                             "curve_at_other_end": min(candidates) if candidates else None}
    source = anchor(record, "floor_drain_candidate")
    blocks = {name.casefold() for name in source["cad_selector"]["blocks"]}
    drains = [item for item in scan.inserts if item["block"].casefold() in blocks]
    repeat = scan.takeoff.resolve_repeats({item["handle"]: (item["block"], next(s for s in scan.takeoff.sheets if s.label == item["sheet"]),
                                                          Point(*item["point"]), {}) for item in drains})[0]
    return labels, drains, repeat


def exposure(entry):
    return Decimal(entry["absolute_value_error_at_quote_rate"]) if entry["absolute_value_error_at_quote_rate"] is not None else None


def fallback(record):
    drawing, = record["drawings"]
    sheets = {s["id"]: s for s in drawing["sheets"] if s["included"] and s["type_guess"] == "plan"}
    data = {}
    for family in ("switch_family", "socket_family"):
        ref = anchor(record, family)
        blocks = {name.casefold(): Decimal(str(weight)) for name, weight in ref["cad_selector"]["blocks"].items()}
        rows = defaultdict(Counter)
        for item in drawing["rows"]:
            weight = blocks.get((item["block_name"] or "").casefold())
            if weight is None:
                continue
            for part in item["sheet_breakdown"]:
                if sheet := sheets.get(part["sheet_id"]):
                    key = (sheet["floor_guess"], sheet["label"])
                    rows[key]["raw"] += weight * (part["count"] + part["saved_count"])
                    rows[key]["retained"] += weight * part["count"]
        data[family] = {"quote": ref["expected_quantity"], "default": ref["system_quantity"],
                        "all_plans": sum(v["retained"] for v in rows.values()),
                        "sheets": [{"floor": key[0], "sheet": key[1], **counts} for key, counts in rows.items()]}
    return data


def traced_inserts(items):
    return ([r["sheet"], r["layer"], r["block"], r["count"], ", ".join(r["handles"]), r["excluded"] or "eligible"] for r in items)


def diagnosis(auto, evidence):
    water, electrical, bg = (auto[k] for k in ("bn_nuoc", "bn_dien", "bg_cn1_2f"))
    raw_water, raw_electrical, raw_bg = (evidence["cases"][k] for k in ("bn_nuoc", "bn_dien", "bg_cn1_2f"))
    labels, drains, drain_groups = scan_bn_nuoc(water, raw_water)
    lines = ["## Missing and undercounted anchors", "",
             "VND at stake for anchored lines is absolute quantity error times the workbook unit price. Grouped lines use the known quote value "
             "divided by the grouped quantity as a pooled price. A missing anchor exposes its full known quoted value. "
             "These figures measure exposure to diagnosis.", ""]
    drain = anchor(water, "floor_drain_candidate")
    lines += ["### BN NUOC floor drains", "",
              f"Quote {fmt(drain['expected_quantity'], 0)}, no BOQ match, **{fmt(exposure(drain), 0)} VND** at stake. "
              "The candidate is a top-level INSERT on the excluded architectural layer. The observed exclusion is high confidence. "
              "Identity as the quoted floor drain is provisional, and the drawing and quote titles disagree.", ""]
    lines += table(("Sheet", "Layer", "Block", "INSERT handle", "Local repeat keeper handle"),
                   ([row["sheet"], row["layer"], row["block"], row["handle"],
                     drain_groups.get(row["handle"], {}).get("winner_handle", row["handle"])] for row in drains))
    lines += ["General mechanism. Let the engineer verify a fixture symbol against a legend, then map it explicitly on an otherwise excluded layer. "
              "The existing block rule can enable that route. Same-floor deduplication can then collapse copies. "
              "Matching a provisional CAD symbol to a mismatched project quote remains a scope decision.", "",
              "### BN NUOC pipe-size labels", ""]
    linked = sum(item["nearest"] is not None for item in labels)
    nested_near = sum(item["nearest_nested_pipe"] is not None and item["nearest_nested_pipe"][0] <= item["matched_within_m"]
                      for item in labels)
    lines += [f"The re-scan found {len(labels)} size labels on included framed plans. {linked} had a compatible top-level route within "
              f"the existing {labels[0]['matched_within_m']} m search radius. {nested_near} had a compatible-layer nested curve inside the same "
              "parent INSERT within that radius. The nearest curves are proximity candidates. Confidence is high for the current search "
              "outcome and low for assigning a size to a continuous route.", ""]
    lines += table(("Sheet", "Text handle", "Label", "Text layer", "Parent block", "Nearest eligible top-level pipe", "Nearest pipe-like geometry in parent", "Provisional leader and curve"),
                   ([item["sheet"], item["handle"], item["text"], item["layer"], item["parent_block"] or "—",
                     f"{n[1]} · {n[2]} · {n[0]:.3f} m" if (n := item["nearest_eligible_outside_radius"]) else "—",
                     f"{p[1]} · {p[2]} · {p[3]} · depth {p[4]} · {p[0]:.3f} m" if (p := item["nearest_nested_pipe"]) else "—",
                     leader_detail(item["leader_candidate"])]
                    for item in labels))
    label_specs = {tuple(match.groups()) for item in labels if (match := PIPE_SPEC.search(folded(item["text"])))}
    label_quote_rows = [line for line in workbook(water).values() if (match := PIPE_SPEC.search(folded(line.description)))
                        and tuple(match.groups()) in label_specs and folded(line.unit) == "m"]
    label_exposure = sum((r.value for r in label_quote_rows if r.value is not None), Decimal(0))
    lines += [f"Exact material-and-size text overlaps {len(label_quote_rows)} quoted metre rows with **{fmt(label_exposure, 0)} VND** in known quote value. "
              "This is candidate coverage. The drawing and quote scope and any attributable money error remain unverified.", ""]
    lines += table(("Quote row", "Text", "Qty m", "Known VND"),
                   ([f"{r.sheet.strip()}:{r.row}", r.description, fmt(r.quantity), fmt(r.value, 0)] for r in label_quote_rows))
    leaders = [item["leader_candidate"] for item in labels if item["leader_candidate"]]
    linked_types = Counter((c[3], c[2]) for x in leaders if (c := x["curve_at_other_end"]))
    lines += [f"The diagnostic found {len(leaders)} nearby leader candidates. The other ends approach these nested curve types and layers: "
              + (", ".join(f"{kind} / {layer} ({n})" for (kind, layer), n in linked_types.most_common()) or "none") + ". "
              "Some parent blocks carry nested LWPOLYLINE on electrical-named or architectural layers or MLINE linework. "
              "MLINE is outside the linear entity set. Leader proximity and those layers alone cannot verify pipe attribution.", "",
              "General mechanism. Resolve nested geometry with transforms, then bind a size label to a connected route using leader geometry, "
              "alignment, and an ambiguity check. An isolated nearby line does not verify a pipe run.", ""]

    lights = anchor(electrical, "basement_double_tube_proxy")
    light_names = {name.casefold() for name in lights["cad_selector"]["blocks"]}
    candidates = [r for r in raw_electrical["inserts"] if r["block"].casefold() in light_names]
    warning = next(w for w in electrical["drawings"][0]["warnings"] if w["code"] == "UNMAPPED_HIGH_COUNT_BLOCK" and folded(w["block"]) in light_names)
    sample = next(s for s in raw_electrical["nested"] if s["block"].casefold() in light_names)
    lines += ["### BN DIEN basement lights", "",
              f"Quote {fmt(lights['expected_quantity'], 0)}, no BOQ match, **{fmt(exposure(lights), 0)} VND** at stake. "
              f"The live `UNMAPPED_HIGH_COUNT_BLOCK` warning withheld {warning['value']['count']} eligible INSERTs from the provisional fluorescent "
              f"family. Sample {sample['root_handle']} has depth {sample['max_depth']} and child entity counts {sample['entities']}. "
              "The exclusion is high confidence. Matching that fluorescent geometry to the quoted LED fixture is low confidence.", ""]
    lines += table(("Sheet", "Layer", "Block", "Count", "INSERT handles", "Scope"), traced_inserts(candidates))
    lines += ["General mechanism. Read the fixture legend, tags and schedule when present, then require an engineer to confirm a model or symbol family "
              "before allowing a high-count block. Override by ownership and scope only after the LED specification is established.", ""]

    tray = anchor(electrical, "tray_50mm_proxy")
    tray_names = {name.casefold() for name in tray["cad_selector"]["blocks"]}
    members = [r for r in raw_electrical["nested"] if r["block"].casefold() in tray_names]
    lines += ["### BN DIEN 50 mm tray", "",
              f"Quote {fmt(tray['expected_quantity'])} m, no BOQ length, **{fmt(exposure(tray), 0)} VND** at stake. "
              "The Phase 6 scan placed nested closed polylines inside the frames through the INSERT transforms. The current parser can count an INSERT "
              "but it does not measure its child outlines as tray centreline metres. This mechanism is high confidence. "
              "The straight-edge proxy and the exact quote scope are provisional.", ""]
    lines += table(("Geometry sheet", "Insertion sheet", "Layer", "Block / handle", "Depth", "Child types", "50 mm straight proxy m", "Example child handles"),
                   ([r["sheet"], r["insertion_sheet"], r["layer"], f"{r['block']} / {r['root_handle']}", r["max_depth"],
                     r["entities"], fmt(r["tray_straight_proxy_m"].get("50")),
                     ", ".join(s["child_handle"] for s in r["outline_samples"] if s["width_mm"] == 50)] for r in members))
    lines += ["General mechanism. Expand nested route geometry through its transforms, clip by frame, and extract candidate centrelines where "
              "parallel boundaries and dimensions support that interpretation. Deduplicate repeated detail backgrounds before computing lengths.", ""]

    sockets = anchor(electrical, "socket_family")
    socket_names = {name.casefold() for name in sockets["cad_selector"]["blocks"]}
    plugs = [r for r in raw_electrical["inserts"] if r["block"].casefold() in socket_names]
    lines += ["### BN DIEN sockets", "",
              f"Quote {fmt(sockets['expected_quantity'], 0)}, measured {fmt(sockets['system_quantity'], 0)}, "
              f"**{fmt(exposure(sockets), 0)} VND** estimated shortfall. The mapped candidate family has eight INSERTs on the basement socket sheet "
              "and three on floor one. No extra included copy of that family was withheld by cross-sheet deduplication. Confidence is high for this "
              "family trace and low for the identity or scope of the other 30 quoted devices.", ""]
    lines += table(("Sheet", "Layer", "Block", "Count", "INSERT handles", "Scope"), traced_inserts(plugs))
    alternatives = [r for r in raw_electrical["inserts"] if r["sheet"] in {p["sheet"] for p in plugs if not p["excluded"]}
                    and r["block"].casefold() not in socket_names and not r["excluded"]]
    lines += table(("Sheet", "Other block", "Layer", "Count", "Example handles"),
                   ([r["sheet"], r["block"], r["layer"], r["count"], ", ".join(r["handles"][:2])] for r in alternatives))
    lines += ["General mechanism. Match additional transformed block families to verified power-device legends or schedule rows and distinguish "
              "unit counts from outlets per gang. Current evidence cannot allocate the shortfall to an alias, a waterproof variant or a different scope.", ""]

    drain = anchor(bg, "workshop_5_condensate")
    condensate = [r for r in raw_bg["routes"] if r["family"] == "condensate"]
    lines += ["### BG workshop-5 condensate", "",
              f"Quote {fmt(drain['expected_quantity'])} m, no BOQ match, **{fmt(exposure(drain), 0)} VND** at stake. "
              "No named condensate or drain-layer route intersects the workshop-5 frames selected by the benchmark. The named layer geometry is on "
              "two workshop-3 plans. This is high confidence for the CAD geometry and provisional for the workshop assignment. An unnamed route or "
              "drawing/quote scope difference remains possible.", ""]
    lines += table(("Sheet", "Layer", "Entity type", "Records", "Clipped eligible m", "Example handles"),
                   ([r["sheet"], r["layer"], r["type"], r["count"], fmt(r["eligible_m"], 4), ", ".join(r["handles"][:6])] for r in condensate))
    lines += ["General mechanism. Resolve workshop ownership before matching routes. Combine route topology with verified schedule or annotation evidence "
              "for unlabelled systems. The selected source does not establish that the missing workshop metres can be recovered.", ""]
    return lines, {"pipe_labels": labels, "drain_inserts": drains, "drain_repeat_decisions": drain_groups,
                   "pipe_label_candidate_quote_value": label_exposure}


def leader_detail(leader):
    if leader is None:
        return "—"
    prefix = f"{leader['handle']} text-end {leader['label_end_m']:.3f} m"
    if curve := leader["curve_at_other_end"]:
        return f"{prefix} → {curve[1]} · {curve[3]} / {curve[2]} · {curve[0]:.3f} m"
    return prefix


def mode_comparison(auto, assisted):
    lines = ["## Assisted versus automatic", "", "**Dev data, expert-assisted, not a generalisation estimate.**", "",
             "An accurate anchor is exact or within its existing tolerance. Accurate value is the sum of its known priced quote lines. "
             "The secondary quantity-error estimate includes missing anchors and uses pooled quotes for grouped items. Per-decision figures divide "
             "the total change by the number of explicit actions, including an explicit keep-raw decision. The figures do not attribute marginal effects.", ""]
    summary_rows, anchor_rows = [], []
    for name, after in assisted.items():
        before = auto[name]
        assert before["inputs"] == after["inputs"] and before["case_sha256"] == after["case_sha256"]
        assert before["application_commit"] == after["application_commit"]
        assist = after["assistance"]
        assert assist["before_actions"] == before["value_accuracy"]
        summary_rows.append([name, fmt(Decimal(before["value_accuracy"]["accurate_value_pct"])),
                             fmt(Decimal(after["value_accuracy"]["accurate_value_pct"])), assist["decision_count"],
                             fmt(assist["gain_per_decision_pct_points"], 4), fmt(assist["error_reduction_vnd"], 0),
                             fmt(assist["error_reduction_per_decision_vnd"], 0), after["review_rows"]])
        for previous, current in zip(before["anchors"], after["anchors"], strict=True):
            assert previous["id"] == current["id"]
            anchor_rows.append([name, current["id"], fmt(current["expected_quantity"], 4), fmt(previous["system_quantity"], 4),
                                fmt(current["system_quantity"], 4), previous["status"], current["status"]])
    lines += table(("Case", "Auto accurate value %", "Assisted accurate value %", "Decisions", "Accurate pp/decision",
                    "Error reduction VND", "Error reduction VND/decision", "Assisted review rows"), summary_rows)
    lines += table(("Case", "Anchor", "Quote", "Automatic", "Assisted", "Automatic status", "Assisted status"), anchor_rows)
    return lines


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--auto", required=True, type=Path)
    parser.add_argument("--assisted", required=True, type=Path)
    parser.add_argument("--phase6-evidence", type=Path, default=REPORTS / "phase6-evidence.json")
    parser.add_argument("--phase6-report", type=Path, default=REPORTS / "phase6_root_causes_20261216T075722Z.json")
    parser.add_argument("--output", type=Path, default=REPORTS / "phase8_diagnosis.md")
    args = parser.parse_args()
    auto, assisted = reports(args.auto, "auto"), reports(args.assisted, "assisted")
    evidence = load(args.phase6_evidence)
    for name, raw in evidence["cases"].items():
        source, = auto[name]["inputs"]["drawings"]
        if source["sha256"] != raw["sha256"] or sha_file(ROOT / source["file"]) != raw["sha256"]:
            raise ValueError(f"{name}: CAD source diverged from the recorded handle evidence.")
    lines = ["# Phase 8 · Quantity diagnosis", ""] + mode_comparison(auto, assisted)
    copper_data = copper(auto["bg_cn1_2f"], load(args.phase6_report))
    lines += copper_md(copper_data)
    findings, specific = diagnosis(auto, evidence)
    lines += findings
    counterfactual = fallback(auto["bn_dien"])
    lines += ["## BN DIEN unclassified fallback", "",
              "This counterfactual sums retained named candidates across all included plan sheets, dropping only the benchmark's role filter. "
              "The live parser already deduplicates unclassified copies within a floor. No application rule or broad block classification was changed.", ""]
    lines += table(("Family", "Quote", "Default selected sheets", "Retained across included plans"),
                   ([family, r["quote"], r["default"], r["all_plans"]] for family, r in counterfactual.items()))
    lines += table(("Family", "Floor", "Sheet", "Before dedup", "After dedup"),
                   ([family, r["floor"], r["sheet"], r["raw"], r["retained"]] for family, data in counterfactual.items() for r in data["sheets"]))
    lines += ["Broadening inclusion to arbitrary unknown symbols could count architectural backgrounds, legends and unrelated discipline copies. "
              "Repeated positions only remove matching copies. They do not establish device identity or variant. These results apply to the named "
              "provisional candidate families.", "",
              "## Limits", "",
              "The benchmarks are from three dev projects. Assisted choices do not prove installed quantities. Room ownership, material variants and the "
              "billable interpretation of shared pipe traces need source confirmation. Plan diameter splits, the BN NUOC scope and unexplained missing "
              "device variants remain unverified.", ""]
    args.output.write_text("\n".join(lines), encoding="utf-8")
    saved_json(args.output.with_suffix(".json"), {"copper": copper_data, "fallback": counterfactual, **specific})
    print(f"Copper quote rows: {len(copper_data['diameters'])}. BN NUOC label handles: {len(specific['pipe_labels'])}.")
    print({family: r["all_plans"] for family, r in counterfactual.items()})
    print(args.output)


if __name__ == "__main__":
    main()
