"""Render the findings without changing the benchmark scoring."""

from collections import Counter, defaultdict
from decimal import Decimal

from benchmarks.quote import folded

from .extract import WORKSHOP
from .value import ROOT_LABELS


FIXES = {
    "R1": ("High", "5–10", "Traverse nested geometry with transforms and validate a centreline measurement for tray paths."),
    "R2": ("High", "3–7", "Track placement ownership and select canonical keepers within the intended sheet role or discipline."),
    "R3": ("High", "2–5", "Expose excluded placements and mapping evidence. Validate symbol families before permitting their quantities."),
    "R4": ("High", "7–15", "Read native and exploded schedules with cell provenance, then resolve specification labels against routes."),
    "R5": ("Medium", "1–3 review", "Reconcile drawing revision, project identity, and quoted dimensions with the drawing owner."),
    "R6": ("Medium", "1–3 review", "Verify the contractual measuring rule before implementing allowances."),
    "R7": ("Low", "2–5 discovery", "Obtain missing specifications or traceable drawings. The exposure cannot yet be assigned to a software fix."),
}


def fmt(value, places=2):
    return "—" if value is None else f"{Decimal(str(value)):,.{places}f}"


def table(headers, rows):
    def cell(value):
        return str(value).replace("|", r"\|").replace("\r", "").replace("\n", " ↵ ")
    return ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |",
            *("| " + " | ".join(map(cell, row)) + " |" for row in rows), ""]


def quote_report(case):
    unpriced = sum(bucket["unpriced_lines"] for bucket in case["totals"].values())
    lines = [f"### {case['case']}", "",
             f"Known pre-tax subtotal **{fmt(case['subtotal'], 0)} VND** across {case['line_count']} billable rows. "
             f"Top-value drawing candidates investigated: {len(case['top_value'])}.", ""]
    if unpriced:
        lines += [f"{unpriced} billable rows have no readable unit price. Their quantities and line counts are retained where applicable.", ""]
    labels = {"accurate": "Accurate", "misquantified": "Misquantified", "no_cad": "No CAD match",
              "not_derivable": "Not derivable in scope"}
    lines.extend(table(("Bucket", "Quote lines", "Known value (VND)", "% of known subtotal", "Estimated error (VND)", "Error % of known subtotal"),
                       ([labels[key], item["lines"], fmt(item["value"], 0), fmt(item["share_pct"]),
                         fmt(item["estimated_error"], 0) if key == "misquantified" else "—",
                         fmt(item["estimated_error_pct"]) if key == "misquantified" else "—"]
                        for key, item in case["totals"].items())))
    lines.extend(table(("Quote row", "Quote text", "Qty", "Unit", "VND", "Class", "System qty", "Status", "Root / confidence", "Evidence"),
                       ([f"{r['sheet'].strip()}:{r['row']}", r["quote_text"], fmt(r["quote_quantity"], 4), r["unit"],
                         fmt(r["value"], 0), r["class"],
                         fmt(r["system_quantity"], 4) if not r["group"] else
                         f"—; group {r['group_system'] or 'missing'} / {r['group_expected']}",
                         r["status"], f"{r['root']} · {r['confidence']}",
                         f"{r['explanation']} " + " / ".join(r["evidence"])] for r in case["top_value"])))
    return lines


def switches(data):
    groups = defaultdict(list)
    sheets = {s["label"]: s for s in data["sheets"]}
    for row in data["switches"]:
        groups[row["sheet"]].append(row)
    selected = [row for row in data["switches"] if "cong tac" in folded(row["caption"])]
    lines = ["### BN DIEN switches", "",
             f"Replayed {len(data['switches'])} decisions and reconciled every sheet/block/layer count with the live BOQ. "
             f"The two switch sheets contributed {len(selected)} candidates before deduplication and "
             f"{sum(row['result'] == 'kept' for row in selected)} after it.", ""]
    lines.extend(table(("Sheet", "UUID", "Caption", "Before", "After", "Suppressed → keeper"),
                       ([sheet, sheets[sheet]["id"], sheets[sheet]["caption"], len(rows),
                         sum(r["result"] == "kept" for r in rows),
                         ", ".join(f"{target}: {count}" for target, count in Counter(r["kept_sheet"] for r in rows
                                                                                    if r["result"] == "suppressed").items()) or "—"]
                        for sheet, rows in sorted(groups.items()))))
    for (sheet, keeper), count in sorted(Counter((s["sheet"], s["kept_sheet"]) for s in selected
                                                if s["result"] == "suppressed").items()):
        s = next(row for row in selected if row["sheet"] == sheet and row.get("kept_sheet") == keeper)
        lines.append(f"- {sheet} → {keeper} · {count} placements. Example {s['name']} on {s['layer']}: "
                     f"{s['handle']} suppressed in favor of {s['kept_handle']}, local separation {s['local_distance_mm']} mm.")
    lines.extend(["", "The parser walks INSERTs in modelspace order. Workshop, floor and block name form the match key. "
                  "Sheet role and discipline do not take part in keeper selection. [Full handle trace](phase6-switch-placements.csv)", ""])
    return lines


def nested(data):
    grouped = defaultdict(list)
    for member in data["nested"]:
        grouped[member["sheet"], member["block"]].append(member)
    rows = []
    for (sheet, name), members in sorted(grouped.items()):
        kinds, proxies = Counter(), Counter()
        for member in members:
            kinds.update(member["entities"])
            proxies.update(member["tray_straight_proxy_m"])
        rows.append([sheet, name, len(members), max(x["max_depth"] for x in members),
                     ", ".join(f"{kind}: {count}" for kind, count in kinds.most_common()),
                     fmt(sum(sum(m["geometry_m"].values()) for m in members)),
                     fmt(sum(sum(m["geometry_in_sheet_m"].values()) for m in members)),
                     ", ".join(m["root_handle"] for m in members[:4]),
                     ", ".join(f"{width} mm: {fmt(m)} m" for width, m in proxies.items()) or "—"])
    lines = ["### BN DIEN tray and basement lighting contents", "",
             "Depth 1 means entities directly inside the top-level INSERT. Lengths below are strokes or outlines, including lamp symbols. "
             "The narrow rectangular tray long edge is reported separately as a straight-run proxy.", ""]
    lines.extend(table(("Sheet", "Block", "INSERTs", "Max depth", "Nested entity counts", "Stroke m",
                        "In-frame stroke m", "Root handles", "Tray rectangle proxy"), rows))
    mismatched = [i for i in data["nested"] if i["block"] in {"dien 1", "mang t1"} and i["insertion_sheet"] != i["sheet"]]
    lines += [f"For {len(mismatched)} tray block instances, the insertion point and geometry-bounds centre belong to different scopes. "
              "For example INSERT 13E35C is outside at its insertion point, but its nested outline geometry lies on S03. "
              "Child 13E488 is a verified 200 mm outline and 13E49E a 50 mm outline.", ""]
    for warn in data["warnings"]:
        if warn["code"] == "UNMAPPED_HIGH_COUNT_BLOCK" and warn.get("block") == "$equip$00001160":
            lines += [f"`$equip$00001160` was withheld by the high-count review rule at **{warn['value']['count']}** active placements. "
                      "The proxied 55 W LED quote item is a different equipment description from the double-tube fluorescent CAD symbol.", ""]
    return lines


def bg(data):
    sheets = {s["label"]: s for s in data["sheets"]}
    copper = data["copper_overlap"]
    condensate = Counter()
    for row in data["routes"]:
        if folded(row["layer"]) == "1. ong nuoc ngung":
            condensate[row["sheet"]] += row["eligible_m"]
    lines = ["### BG workshop-5 condensate and copper", ""]
    lines.extend(table(("Sheet", "Frame handle", "Live copper m", "Named condensate m", "Exact shared-segment excess m", "Whole paths ≤1 mm apart"),
                       ([sheet, "/".join(sheets[sheet]["frame_handles"]), fmt(copper.get(sheet, {}).get("gross_m", 0), 4),
                         fmt(condensate[sheet], 4), fmt(copper.get(sheet, {}).get("overlap_m", 0), 4),
                         len(copper.get(sheet, {}).get("near_coincident_handles", []))]
                        for sheet in WORKSHOP)))
    candidates = data["workshop_5"]["condensate_candidates"]
    if not candidates:
        lines += ["No named condensate/drain-layer route intersects S06, S10 or S12. The measured condensate polylines "
                  "are on S05 and S07, which Phase 4A provisionally assigned to workshop 3. The absence of a size or route label "
                  "on the workshop-5 plans prevents positive identification of any unnamed alternative.", ""]
    lines.extend(table(("Sheet", "Condensate layer", "Type", "Intersected m", "Eligible m", "Example handles"),
                       ([row["sheet"], row["layer"], row["type"], fmt(row["m"], 4), fmt(row["eligible_m"], 4),
                         ", ".join(row["handles"][:6])]
                        for row in data["routes"] if row["family"] == "condensate")))
    gross = sum(Decimal(str(item["gross_m"])) for sheet, item in copper.items() if WORKSHOP[sheet] == "5")
    unique = sum(Decimal(str(item["unique_m"])) for sheet, item in copper.items() if WORKSHOP[sheet] == "5")
    vrf = sum(Decimal(t["copper_m"]) for t in data["table_inventory"]["tables"] if t.get("workshop_guess") == "5")
    lines += [f"Workshop-5 plan copper totals **{fmt(gross, 4)} m** versus **{fmt(vrf)} m** in the two VRF tables "
              f"({fmt((gross-vrf)*100/vrf)}% higher). Dissolving exact overlaps within each frame leaves **{fmt(unique, 4)} m** "
              f"of distinct traces, a reduction of **{fmt(gross-unique, 4)} m**.", ""]
    lines.extend(table(("Frame", "Example shared copper segments, handles and length"),
                       ([s, " / ".join(" + ".join(p["handles"]) + f" · {fmt(p['m'])} m" for p in copper[s]["shared_segment_examples"][:4])]
                        for s in ("S06", "S12"))))
    explanatory = [r for r in data["routes"] if r["layer"] in {"PIPE_VRF", "16-VCC-AC-TEXT GAS"}
                   and WORKSHOP.get(r["sheet"]) == "5"]
    lines.extend(table(("Frame", "Other layer in frame", "Type", "Length m", "Example handles"),
                       ([r["sheet"], r["layer"], r["type"], fmt(r["m"], 4), ", ".join(r["handles"][:4])]
                        for r in explanatory)))
    lines += ["Partial coincidence is large enough to account numerically for the excess, but two real pipes can share a trace. "
              "There are no wholly coincident workshop-5 paths at the app's 1 mm tolerance. The separate text-gas layer is outside "
              "the exact copper benchmark selector, and no PIPE_VRF schematic polyline reaches these plans. S10 itself contributes "
              f"{fmt(copper['S10']['gross_m'], 4)} m. The scan did not establish that any roof stub or repeated trace is a legend sample "
              "or a non-billable riser.", ""]
    return lines


def labels_and_tables(cases):
    rows, examples, tables, uncertain = [], [], [], []
    for name, d in cases.items():
        for family in ("pipe", "tray", "cable"):
            labels = [item for item in d["proximity"] if item["size_class"] == family]
            close = [item for item in labels if item["nearest"]]
            rows.append([name, family, len(labels), len(close), sum(item["candidate_count"] > 1 for item in close),
                         d["included_plan_text_count"]])
            for item in (close or labels)[:4]:
                near = item["nearest"]
                examples.append([name, item["sheet"], item["handle"], item["text"], "—" if not near else
                                 f"{near['handle']} on {near['layer']} · {near['distance_m']:.3f} m · {near['source']}"])
        inventory = d["table_inventory"]
        decoded_titles = set()
        for t in inventory["tables"]:
            decoded_titles.add(t["table_handle"])
            units = defaultdict(Decimal)
            for row in t["rows"]:
                units[row.get("unit") or "unit unspecified"] += Decimal(row["quantity"])
            tables.append([name, t["sheet"], t.get("label", t["kind"]), t["table_handle"], t["cells"], len(t["rows"]),
                           ", ".join(f"{unit}: {fmt(qty)}" for unit, qty in sorted(units.items())),
                           f"Copper: {fmt(t['copper_m'])} m" if "copper_m" in t else t.get("issue") or "—"])
        for item in inventory["unresolved_quantity_headers"]:
            if not any(t["kind"] == "reviewed exploded table" and t["sheet"] == item["sheet"] for t in inventory["tables"]):
                uncertain.append([name, item["sheet"], item["handle"], item["text"]])
        for title in inventory["title_candidates"]:
            if title["handle"] not in decoded_titles:
                uncertain.append([name, title["sheet"], title["handle"], title["text"]])
    lines = ["### Route-size and cable labels", "",
             "The probe uses the existing 1.5 m text search radius and tests only compatible route families within the same included frame. "
             "A nearby annotation identifies a candidate route, not a verified size for its full length.", ""]
    lines.extend(table(("Case", "Label type", "Labels", "Near a route", "Multiple candidates", "All included plan text cells"), rows))
    lines.extend(table(("Case", "Sheet", "Text handle", "Raw text", "Nearest compatible geometry"), examples))
    lines += ["### Drawing schedules", "",
              "Four VRF equipment and pipe grids were recovered from text cells. Manually verified irregular schedules use explicit "
              "source-cell handles and report the number of data cells read. The CSV contains the quantities and handles, including "
              "structural or per-unit details outside drawing-measured quote scope.", ""]
    lines.extend(table(("Case", "Sheet", "Schedule", "Handle", "Cells", "Qty rows", "Recovered unit totals", "Notes"), tables))
    lines += ["[Every recovered quantity cell](phase6-table-quantities.csv)", ""]
    if uncertain:
        lines += ["Unresolved header or schedule candidates:", ""]
        lines.extend(table(("Case", "Sheet", "Handle", "Text"), uncertain))
    return lines


def render(cases, evidence, ranking):
    data = evidence["cases"]
    lines = ["# Phase 6 · Drawing quantity root causes", "",
             f"Evidence from `{evidence['benchmark_summary']}` at application commit `{evidence['application_commit']}`. "
             f"Saved BOQs and sheets matched **{evidence['database']}** at revision `{evidence['schema']}` in a read-only transaction.", "",
             "## Value-weighted accuracy and high-value lines", "",
             "Denominator is the known pre-tax subtotal from numeric quantity × unit price. The selected population is the prefix reaching "
             "80% of that value before excluding out-of-scope lines and capping at 30 A/B/C rows per case. The grouped results inherit "
             "the anchor outcome. Individual line quantities remain blank where the BOQ cannot allocate the group. Money error uses the "
             "quote unit price or a pooled rate and proportional allocation for a group. A no-CAD match means no defensible quantity "
             "was matched in the saved BOQ. A source schedule or symbol may still exist. Out-of-scope flags follow the benchmark's "
             "guessed rules plus lump sums, installation methods and units requiring an unstated conversion. Low-confidence causes "
             "are investigation leads.", ""]
    for case in cases:
        lines.extend(quote_report(case))
    lines += ["## Source checks", ""]
    lines.extend(switches(data["bn_dien"]))
    lines.extend(nested(data["bn_dien"]))
    lines.extend(bg(data["bg_cn1_2f"]))
    lines.extend(labels_and_tables(data))
    lines += ["## Ranked follow-up", "",
              "The population is the selected rows plus the remaining Phase 5 anchors, counted once each. At stake adds estimated "
              "absolute quantity error and the full quote value for missing CAD matches. It measures exposure, not confirmed savings.", ""]
    lines.extend(table(("Root family", "Lines", "Money error (VND)", "Missing value (VND)", "At stake (VND)", "Generality", "Days", "Investigation or fix"),
                       ([f"{r['root']} · {ROOT_LABELS[r['root']]}", r["lines"], fmt(r["estimated_error"], 0), fmt(r["missing_value"], 0),
                         fmt(r["at_stake"], 0), *FIXES[r["root"]]] for r in ranking)))
    for row in ranking:
        lines.append(f"- {row['root']} affected lines · " + ", ".join(row["references"]))
    lines += ["", "No quote row had sufficient evidence for an allowance or different contractual measuring rule (R6).", "",
              "Effort ranges assume one engineer with test drawings and remain uncertain. Workshop frame assignments and "
              "diameter or symbol aliases observed in these cases should remain case evidence.", "",
              "## Verification limits", "",
              "- BN NUOC remains scope-uncertain because the quote and CAD titles describe different projects.",
              "- Shared geometry does not prove duplicate billable pipe. Labels and tabulated quantities do not establish construction waste, "
              "installed scope, or exact product variants.",
              "- The readable inventory covers native entities, aligned grids and verified irregular cell selections. Image-only, unresolved "
              "external-reference, and undocumented schedules are outside this inventory. No equipment, panel, or door count was inferred "
              "from a title alone.",
              "- The analysis used the Phase 5 DXFs and existing BOQs. Grouped quantities do not verify each price or diameter line separately.", ""]
    return "\n".join(lines)
