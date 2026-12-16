"""Quote coverage and conservative evidence assignments, independent of pricing logic."""

from collections import defaultdict
from decimal import Decimal
import re

from benchmarks.quote import folded, not_derivable, unit_kind
from benchmarks.report import pct


ZERO = Decimal(0)
A = "A · device count"
B = "B · route length"
C = "C · drawing table or label"
OUT = "outside drawing takeoff"
ROOT_LABELS = {
    "R1": "Unexpanded or unread geometry",
    "R2": "Sheet ownership or deduplication",
    "R3": "Current exclusion or missing mapping",
    "R4": "Drawing text, table or label not used for quantity",
    "R5": "Drawing/quote scope mismatch",
    "R6": "Different measurement or allowance",
    "R7": "Insufficient evidence",
}


def out_of_scope(line, rules):
    desc = folded(line.description)
    unit = folded(line.unit)
    if guess := not_derivable(line, rules):
        return guess
    if unit in {"lo", "goi", "lot", "package", "tron goi"}:
        return "lump-sum quote unit"
    if re.search(r"^(?:khoan rut loi|cat duc|dao dat|dap dat|chong tham|ve sinh cong nghiep)\b", desc):
        return "installation or construction method"
    if unit in {"kg", "g", "lit", "l", "%", "m2", "m3"}:
        return "weight, volume or area needs a conversion rule or material schedule"
    if unit_kind(unit) not in {"count", "m"} and unit not in {"cot", "may", "diem", "he", "cap", "tam", "mieng", "tu"}:
        return "unit needs interpretation before geometry takeoff"
    return None


def candidate_labels(data, pattern, limit=5):
    regex = re.compile(pattern)
    unique = {}
    for label in [*data["text_evidence"], *data["proximity"]]:
        if regex.search(folded(label["text"])):
            unique[label["handle"]] = label
    return len(unique), sorted(unique.values(), key=lambda label: (label["sheet"] == "outside", label["sheet"], label["handle"]))[:limit]


def describe_labels(labels):
    return [f"{r['sheet']} [{r['handle']}, {r['kind']} on {r['layer']}] “{r['text']}”"
            + (f"; nearest route {r['nearest']['handle']} at {r['nearest']['distance_m']:.3f} m" if r.get("nearest") else "")
            for r in labels]


def candidate_blocks(data, regex, limit=5):
    found = []
    for group in data["inserts"]:
        if regex.search(folded(group["block"])):
            found.append(f"{group['sheet']} INSERT {group['block']} on {group['layer']} ({group['count']}); "
                         f"handles {', '.join(group['handles'][:4])}"
                         + (f"; {group['excluded']}" if group["excluded"] else ""))
    return found[:limit]


def pipe_diameter(text):
    match = re.search(r"(?:ong dong\s*[øφ⌀]?\s*|[øφ⌀]\s*)(\d+(?:[.,]\d+)?)", folded(text))
    return Decimal(match[1].replace(",", ".")) if match else None


def assessment(case, line, anchor, data):
    desc = folded(line.description)
    line_type = B if unit_kind(line.unit) == "m" else A
    source = []
    anchor_id = anchor["id"] if anchor else ""
    if anchor_id.startswith("workshop_") and anchor_id.endswith("_copper"):
        workshop = anchor_id.split("_")[1]
        diameter = pipe_diameter(line.description)
        display_diameter = (Decimal("9.52") if diameter == Decimal("9.5") else diameter)
        schedules = [table for table in data["table_inventory"]["tables"] if table.get("workshop_guess") == workshop]
        matching = [(table, row) for table in schedules for row in table["rows"]
                    if folded(row.get("description")) == "copper pipe" and pipe_diameter(row.get("model")) == display_diameter]
        for table, row in matching:
            source.append(f"{table['sheet']} {table['label']} {table['layer']} quantity cell {row['quantity_handle']}: "
                          f"{row['model']} = {row['quantity']} {row['unit']}.")
        if matching:
            schedule_value = sum(Decimal(row["quantity"]) for _, row in matching)
            ref_note = " Quote Ø9.5 is a provisional nominal equivalent of Ø9.52." if diameter != display_diameter else ""
            return C, "R4", "high" if not ref_note else "medium", (
                f"Drawing schedule totals {schedule_value} m for the identified diameter. The BOQ measures the common plan layer without a diameter split."
                + ref_note
            ), source
        if diameter == Decimal("19.5"):
            source.extend(f"{table['sheet']} {table['label']} quantity {row['quantity_handle']}: {row['model']} = {row['quantity']} m."
                          for table in schedules for row in table["rows"] if pipe_diameter(row.get("model")) == Decimal("19.1"))
        return C, "R7", "low", "No same-diameter text row was verified. The aggregate plan length cannot establish this quote line.", source
    if anchor_id == "workshop_5_condensate":
        src = data["workshop_5"]["condensate_candidates"]
        source = [f"{row['sheet']} {row['type']} {row['layer']} {row['m']:.3f} m; handles {', '.join(row['handles'][:3])}"
                  for row in src[:6]]
        if not source:
            source = ["Checked workshops S06/S12/S10 against the live layer '1. ỐNG NƯỚC NGƯNG' and alternate condensate/drain names.",
                      "The two measurable condensate runs are on the workshop-3 plans S05 and S07. See the route inventory."]
        return B, "R7", "medium", "No workshop-5 condensate route was verified. The workshop allocation itself is a guess.", source
    if anchor_id == "switch_family":
        dropped = [s for s in data["switches"] if "cong tac" in folded(s["caption"]) and s["result"] == "suppressed"]
        source = [f"{s['sheet']} {s['name']} on {s['layer']} ({s['handle']}) → {s['kept_sheet']} ({s['kept_handle']})"
                  for s in dropped[:6]]
        return A, "R2", "high", f"All {len(dropped)} candidate placements on the switch sheets were suppressed. Gang variants remain provisional.", source
    if anchor_id in {"tray_50mm_proxy", ""} and "mang cap" in desc:
        tray = [entry for entry in data["nested"] if folded(entry["block"]) in {"dien 1", "mang t1"}]
        source = [f"{r['sheet']} {r['block']} INSERT {r['root_handle']}; recursive depth {r['max_depth']}; "
                  f"verified width proxies: {', '.join(map(str, r['tray_straight_proxy_m'])) or 'none'} mm"
                  for r in tray if r["tray_straight_proxy_m"]][:6]
        if anchor_id:
            return B, "R1", "high", "The 50 mm proxy comes from nested narrow rectangles. The live parser does not convert their outlines into route length.", source
        return B, "R5", "low", "The inspected tray definitions carry a 200 mm candidate as well as 50 mm. A route of the quoted 250 mm size was not verified.", source
    if anchor_id == "basement_double_tube_proxy":
        warnings = [w for w in data["warnings"] if w["code"] == "UNMAPPED_HIGH_COUNT_BLOCK" and w.get("block") == "$equip$00001160"]
        source = candidate_blocks(data, re.compile(r"\$equip\$00001160"))
        source += [f"{w['code']}: {w['value']['count']} included occurrences." for w in warnings]
        if warnings:
            return A, "R3", "high", "The high-count review rule withheld the block. Its fluorescent description is also a provisional proxy for the quoted LED.", source
        return A, "R7", "low", "A same-product LED mapping was not verified.", source
    if anchor_id == "floor_drain_candidate":
        return A, "R3", "medium", "The provisional floor-drain block is on the filtered A-TOILET layer.", candidate_blocks(data, re.compile(r"\*u250"))
    if anchor:
        source = [f"{part['drawing']}/{part['sheet']} ({part['sheet_id']}) · {part['quantity']}"
                  for part in anchor["contributing_sheets"][:8]]
        if anchor["status"] in {"exact", "within_tolerance"}:
            return line_type, "R7", "high", "No material anchor-level quantity discrepancy. Grouped products or scope still require confirmation.", source
        return line_type, "R7", "medium", "The live BOQ differs, but the quote's allocation to the candidate CAD family is unverified.", source
    if line_type == B:
        is_pipe = bool(re.search(r"\b(?:ong|ppr|upvc)\b", desc)) and not re.search(r"\bong (?:luon|bao ve cap)\b", desc)
        if is_pipe:
            diameter = re.search(r"\b(?:dn?|hdpe)\s*(\d+)", desc)
            pattern = (rf"(?:\bdn?|[øφ⌀])\s*{diameter[1]}\b" if diameter else r"\bppr\b|\bupvc\b|\bhdpe\b")
            if diameter and "hdpe" in desc:
                pattern = rf"hdpe[^0-9]{{0,20}}{diameter[1]}\b|\bdn?\s*{diameter[1]}\b"
            if material := re.search(r"\b(ppr|upvc|hdpe)\b", desc):
                pattern = rf"(?=.*\b{material[1]}\b).*?(?:{pattern})"
        else:
            spec = re.search(r"\d+\s*[x×]\s*(?:\([\d.x×, ]+\)|\d+(?:[.,]\d+)?)", desc)
            pattern = re.escape(spec[0]) if spec else r"cu/|xlpe|tiep dia|cap nguon"
            pattern = pattern.replace(r"\ ", r"\s*").replace(r"\(", r"\(?").replace(r"\)", r"\)?").replace(r"\.", r"[.,]")
        count, nearby = candidate_labels(data, pattern)
        source = describe_labels(nearby)
        if count:
            return B, "R4", "medium" if any(item.get("nearest") for item in nearby) else "low", (
                f"Found {count} matching or similar CAD annotation(s). They do not supply a verified specification-to-route length. "
                "Any reported nearest route is proximity evidence only."
            ), source
        families = {"pipe", "condensate"} if is_pipe else {"cable"}
        if "dong" in desc and is_pipe:
            families = {"copper"}
        candidates = [row for row in data["routes"] if row["eligible_m"] and row["family"] in families]
        source = [f"{row['sheet']} family-level path {row['type']} on {row['layer']}, "
                  f"handles {', '.join(row['handles'][:3])}" for row in sorted(candidates, key=lambda row: -row["eligible_m"])[:3]]
        if not source:
            source = ["No eligible geometry was found on the scanned route-family layers."]
        return B, "R7", "low", "No source text or route establishes this exact specification in the quoted scope.", source
    terms = (
        (r"\bbom\b", r"bom|pump"),
        (r"\bbon\b|tec nuoc", r"bon nuoc|tank|tec nuoc"),
        (r"\btu\b", r"tu dien|tu cap|tu bom|panel|tudien"),
        (r"\bcamera\b", r"camera|cctv"),
        (r"\bden\b|\bcot\b", r"\bden\b|\blight\b|\bpanel\b|\bcot den\b|denchieusang"),
        (r"\bvoi\b|\bguong\b", r"lavabo|voi|guong|chau333"),
    )
    target = next((pattern for term, pattern in terms if re.search(term, desc)), None)
    if target:
        count, matches = candidate_labels(data, target)
        source = describe_labels(matches) + candidate_blocks(data, re.compile(target), limit=3)
        if source:
            return A, "R7", "low", f"{count} family-level label matches. No model-specific instance count was verified.", source
    if case["id"] == "bn_nuoc":
        return A, "R5", "low", "The title mismatch makes this unanchored quantity scope-uncertain. A different scope for this individual line is unproved.", [
            "Quote B2-CAP THOAT A5: VILLA VƯỜN ĐÀO; CAD project title: Toàn Cầu Plaza.",
        ]
    return A, "R7", "low", "No usable schedule or exact device-symbol mapping was established for this quote row.", [
        "The INSERT inventory and decoded quantity schedules did not identify this item.",
    ]


def score(case, quote, benchmark, evidence):
    anchors = {(row["sheet"], row["row"]): anchor for anchor in benchmark["anchors"] for row in anchor["quote_lines"]}
    subtotal = sum((line.value or ZERO for line in quote.values()), ZERO)
    totals = {key: {"value": ZERO, "lines": 0, "unpriced_lines": 0, "estimated_error": ZERO, "unpriced_error_lines": 0}
              for key in ("accurate", "misquantified", "no_cad", "not_derivable")}
    reviews, running, report_rows = [], ZERO, []
    cut = subtotal * Decimal(".80")
    for key, line in sorted(quote.items(), key=lambda item: (-(item[1].value or ZERO), item[0])):
        value = line.value or ZERO
        anchor = anchors.get(key)
        classification = out_of_scope(line, case["not_derivable"]["rules"]) if not anchor else None
        selected = running < cut and len(report_rows) < 30 and classification is None
        running += value
        status = anchor["status"] if anchor else "no CAD match"
        bucket = "not_derivable" if classification else (
            "accurate" if status in {"exact", "within_tolerance"} else
            "misquantified" if status in {"over", "under"} else "no_cad")
        derived_value = Decimal(anchor["system_quantity"]) if anchor and anchor["system_quantity"] is not None else None
        group = anchor["id"] if anchor and len(anchor["quote_lines"]) > 1 else None
        error = ZERO
        if bucket == "misquantified":
            if line.unit_price is not None:
                if group:
                    expected = Decimal(anchor["expected_quantity"])
                    error = abs(derived_value-expected) * value / expected if expected else ZERO
                else:
                    error = abs(derived_value-line.quantity) * line.unit_price
            else:
                totals[bucket]["unpriced_error_lines"] += 1
        totals[bucket]["lines"] += 1
        totals[bucket]["value"] += value
        totals[bucket]["estimated_error"] += error
        totals[bucket]["unpriced_lines"] += line.value is None
        if selected or anchor:
            row_class, cause, confidence, why, sources = assessment(case, line, anchor, evidence)
            row = {"sheet": line.sheet, "row": line.row, "quote_text": line.description,
                   "quote_quantity": line.quantity, "unit": line.unit, "value": line.value,
                   "system_quantity": None if group else derived_value, "group": group,
                   "group_expected": anchor["expected_quantity"] if group else None,
                   "group_system": derived_value if group else None, "status": status, "bucket": bucket,
                   "estimated_error": error, "class": row_class, "root": cause, "confidence": confidence,
                   "evidence": sources, "explanation": why, "top_value": selected}
            reviews.append(row)
            if selected:
                report_rows.append(row)
    for bucket in totals.values():
        bucket["share_pct"] = pct(bucket["value"], subtotal)
        bucket["estimated_error_pct"] = pct(bucket["estimated_error"], subtotal)
    return {"case": case["id"], "subtotal": subtotal, "line_count": len(quote), "totals": totals,
            "top_value": report_rows, "reviewed": reviews}


def rank(cases):
    totals = defaultdict(lambda: {"lines": 0, "estimated_error": ZERO, "missing_value": ZERO, "references": []})
    for case in cases:
        for row in case["reviewed"]:
            if row["bucket"] not in {"misquantified", "no_cad"}:
                continue
            bucket = totals[row["root"]]
            bucket["lines"] += 1
            bucket["estimated_error"] += row["estimated_error"]
            if row["bucket"] == "no_cad":
                bucket["missing_value"] += row["value"] or ZERO
            bucket["references"].append(f"{case['case']} {row['sheet'].strip()}:{row['row']}")
    return [{"root": key, **row, "at_stake": row["estimated_error"]+row["missing_value"]}
            for key, row in sorted(totals.items(), key=lambda item: -item[1]["estimated_error"]-item[1]["missing_value"])]
