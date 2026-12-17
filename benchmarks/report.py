"""Score live BOQ rows and write human-readable benchmark reports."""

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import re

from .quote import NOT_DERIVABLE_RULES, folded, not_derivable, text, unit_kind


ZERO = Decimal(0)
PRECISION = Decimal("0.0001")
BUCKETS = ("matched", "not_derivable", "unmatched")


def pct(part, whole):
    return part * 100 / whole if whole else None


def value_accuracy(result):
    """Use priced reference rows once, including priced rows in partially priced anchors."""
    known = result["known_quote_value"]
    accurate = ZERO
    error = ZERO
    for anchor in result["anchors"]:
        value = sum((row["value"] for row in anchor["quote_lines"] if row["value"] is not None), ZERO)
        if anchor["status"] in {"exact", "within_tolerance"}:
            accurate += value
        if anchor["expected_quantity"]:
            error += anchor["absolute_error"] * value / abs(anchor["expected_quantity"])
    return {"accurate_value": accurate, "accurate_value_pct": pct(accurate, known),
            "estimated_anchor_error_vnd": error}


def quantities(drawings, selector):
    filters = selector.get("sheets", {})
    selected_blocks = {name.casefold(): Decimal(str(weight)) for name, weight in selector.get("blocks", {}).items()}
    selected_layer = selector.get("layer")
    outline_width = selector.get("outline_width_mm")
    unit = unit_kind(selector["unit"])
    sheet_quantities = bool(filters) or outline_width is not None
    sheet_matches = []
    used_rows = set()
    total = ZERO
    for drawing in drawings:
        if selector.get("drawings") and drawing["key"] not in selector["drawings"]:
            continue
        by_sheet = {sheet["id"]: sheet for sheet in drawing["sheets"]}
        for row in drawing["rows"]:
            parts = row.get("sheet_breakdown") or []
            original = next((part["outline_source_block"] for part in parts if part.get("outline_source_block")), None)
            block = (original or row["block_name"] or "").casefold()
            if unit_kind(row["unit"]) != unit or (selected_blocks and block not in selected_blocks):
                continue
            if selected_layer and text(row["layer_name"]).casefold() != text(selected_layer).casefold():
                continue
            weight = selected_blocks.get(block, Decimal(1))
            tokens = set()
            for part in parts:
                sheet = by_sheet.get(part["sheet_id"])
                if sheet is None or not sheet["included"]:
                    continue
                fallback = (unit == "count" and sheet.get("type_guess") == "plan"
                            and part.get("unclassified_plan_count") is not None)
                if any(folded(sheet[key]) not in values for key, values in (
                    ("label", {folded(value) for value in filters.get("labels", [])}),
                    ("floor_guess", {folded(value) for value in filters.get("floors", [])}),
                    ("discipline_guess", {folded(value) for value in filters.get("disciplines", [])} if not fallback else set()),
                ) if values):
                    continue
                if not fallback and filters.get("caption_regex") and not re.search(filters["caption_regex"], folded(sheet["caption"])):
                    continue
                raw = part.get("unclassified_plan_count" if fallback else "length_m" if unit == "m" else "count")
                if outline_width is not None:
                    group = next((group for group in part.get("outline_widths", []) if group["width_mm"] == outline_width), None)
                    if group is None or not group["retained_outline_count"]:
                        continue
                    raw = group["estimated_length_m"]
                if raw is None:
                    raise ValueError(f"BOQ row {row['id']} is missing the quantity for sheet {sheet['label']}.")
                value = Decimal(str(raw)) * weight
                if sheet_quantities:
                    total += value
                tokens.add((row["id"], sheet["id"]))
                sheet_matches.append({
                    "drawing": drawing["key"], "sheet": sheet["label"], "sheet_id": sheet["id"],
                    "caption": sheet["caption"], "floor": sheet["floor_guess"], "discipline": sheet["discipline_guess"],
                    "confirmed": sheet["confirmed"], "quantity": value,
                })
            if sheet_quantities and not tokens:
                continue
            if not sheet_quantities:
                total += Decimal(row["horizontal_qty"] if selector.get("measure") == "horizontal" else row["total_qty"]) * weight
            used_rows.update(tokens or {(row["id"], None)})
    return (total.quantize(PRECISION, rounding=ROUND_HALF_UP) if used_rows else None), sheet_matches, used_rows


def score(case, reference, groups, drawings):
    declared_references = {(line.sheet, line.row) for lines in groups.values() for line in lines}
    matched_references, used, results = set(), set(), []
    for anchor in case["anchors"]:
        lines = groups[anchor["id"]]
        expected = sum((line.quantity for line in lines), ZERO).quantize(PRECISION, rounding=ROUND_HALF_UP)
        system, sheets, tokens = quantities(drawings, anchor["cad_selector"])
        if tokens & used:
            raise ValueError(f"{anchor['id']}: a system row or sheet contribution overlaps another anchor.")
        used.update(tokens)
        difference = (system if system is not None else ZERO) - expected
        error = pct(difference, abs(expected))
        if system is None:
            status = "missing"
        elif difference == ZERO:
            status = "exact"
        elif error is not None and abs(error) <= Decimal(str(anchor["tolerance_pct"])):
            status = "within_tolerance"
        else:
            status = "over" if difference > 0 else "under"
        if system is not None:
            matched_references.update((line.sheet, line.row) for line in lines)
        known_price = all(line.value is not None for line in lines)
        quote_value = sum((line.value for line in lines), ZERO) if known_price else None
        rate = quote_value / expected if expected and quote_value is not None else None
        results.append({
            **anchor, "expected_quantity": expected, "system_quantity": system, "status": status,
            "absolute_error": abs(difference), "signed_error_pct": error, "quote_value": quote_value,
            "absolute_value_error_at_quote_rate": abs(difference) * abs(rate) if rate is not None else None,
            "quote_lines": [{"sheet": line.sheet, "row": line.row, "description": line.description,
                             "quantity": line.quantity, "unit_price": line.unit_price, "value": line.value} for line in lines],
            "contributing_sheets": sheets,
        })

    coverage = {bucket: {"lines": 0, "value": ZERO, "unpriced_lines": 0} for bucket in BUCKETS}
    guesses = []
    for key, line in reference.items():
        rule = not_derivable(line, case["not_derivable"]["rules"]) if key not in declared_references else None
        bucket = "matched" if key in matched_references else ("not_derivable" if rule else "unmatched")
        coverage[bucket]["lines"] += 1
        if line.value is None:
            coverage[bucket]["unpriced_lines"] += 1
        else:
            coverage[bucket]["value"] += line.value
        if rule:
            guesses.append({"sheet": line.sheet, "row": line.row, "description": line.description,
                            "rule": rule, "classification": "guess"})
    known_value = sum((bucket["value"] for bucket in coverage.values()), ZERO)
    for bucket in coverage.values():
        bucket["line_share_pct"] = pct(bucket["lines"], len(reference))
        bucket["value_share_pct"] = pct(bucket["value"], known_value)
    matched_ids = {key for key, _ in used}
    extras = [{"drawing": drawing["key"], "layer": row["layer_name"], "block": row["block_name"],
               "description": row["description"], "quantity": Decimal(row["total_qty"]), "unit": row["unit"]}
              for drawing in drawings for row in drawing["rows"] if row["id"] not in matched_ids]
    return {
        "anchors": results, "anchor_statuses": dict(Counter(row["status"] for row in results)),
        "declared_anchor_quote_lines": sum(map(len, groups.values())), "quote_lines": len(reference),
        "known_quote_value": known_value, "coverage": coverage, "not_derivable": guesses,
        "rules": {key: NOT_DERIVABLE_RULES[key] for key in case["not_derivable"]["rules"]},
        "extras": extras, "review_rows": sum(row["cad_review_required"] for drawing in drawings for row in drawing["rows"]),
    }


def fmt(value, places=2):
    if value is None:
        return "—"
    return f"{value:,.{places}f}"


def cell(value):
    return str(value or "").replace("|", r"\|").replace("\n", " ")


def runtime_lines(data):
    if not data.get("git_head"):
        return []
    lines = [f"Application commit `{data['application_commit']}` · checkout `{data['git_head']}`.", ""]
    lines.extend(f"- {service} · `{image}`" for service, image in data.get("runtime_images", {}).items())
    if data.get("runtime_images"):
        lines.append("")
    return lines


def markdown(result):
    lines = [f"# {result['case_id']} · {result['split'].upper()}", ""]
    lines += [f"Benchmark mode **{result.get('benchmark_mode', 'auto').upper()}**.", ""]
    if result.get("assistance") is not None:
        assist = result["assistance"]
        lines += [f"**{assist['label']}**", "",
                  f"Engineer decisions **{assist['decision_count']}**. "
                  f"Accurate known quote value gain **{fmt(assist['gain_pct_points'])} pp** "
                  f"({fmt(assist['gain_per_decision_pct_points'], 4)} pp per decision). "
                  f"Estimated absolute anchor error reduction **{fmt(assist['error_reduction_vnd'], 0)} VND** "
                  f"({fmt(assist['error_reduction_per_decision_vnd'], 0)} VND per decision).", ""]
        if assist.get("note"):
            lines.extend([assist["note"], ""])
        lines.extend(f"- `{action['action']}` {action.get('block') or action.get('layer') or action.get('name')} · {action['reason']}"
                     for action in assist["actions"])
        lines.append("")
    if result["rerun_after_code_change"]:
        lines += ["**RERUN AFTER CODE CHANGE**", ""]
    if result["scope"]:
        lines += [f"**{result['scope']}**", ""]
    if accuracy := result.get("value_accuracy"):
        lines += [f"Accurate known quote value **{fmt(accuracy['accurate_value_pct'])}%**. "
                  f"Estimated absolute anchor error **{fmt(accuracy['estimated_anchor_error_vnd'], 0)} VND**.", ""]
    lines.extend(runtime_lines(result))
    lines += [
        f"Project mode `{result['mode']}`.",
        f"Live processing and collection took {result['seconds']:.3f} s. {result['review_rows']} BOQ rows require review.", "",
        "| Anchor | Quote rows | Confidence | Expected | System | Abs. error | Error % | Status | Quote value (VND) | Abs. VND error at quote rate | Sheets |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |",
    ]
    for row in result["anchors"]:
        refs = ", ".join(f"{r['sheet'].strip()}:{r['row']}" for r in row["quote_lines"])
        sheets = ", ".join(dict.fromkeys(f"{s['drawing']}/{s['sheet']}" for s in row["contributing_sheets"]))
        lines.append("| " + " | ".join(map(cell, (
            row["id"], refs, row["confidence"], fmt(row["expected_quantity"], 4), fmt(row["system_quantity"], 4),
            fmt(row["absolute_error"], 4), fmt(row["signed_error_pct"]), row["status"], fmt(row["quote_value"]),
            fmt(row["absolute_value_error_at_quote_rate"]), sheets or "—",
        ))) + " |")
    lines += ["", "Missing rows have no measured system value. Their error is calculated against zero.", "",
              "Grouped quote rows use a pooled quote unit rate for the VND error. It is a proxy for quantity error.", "",
              "### Coverage", "", "| Bucket | Lines | Line share % | Known value (VND) | Value share % | Unpriced lines |",
              "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for key in BUCKETS:
        bucket = result["coverage"][key]
        lines.append(f"| {key} | {bucket['lines']} | {fmt(bucket['line_share_pct'])} | {fmt(bucket['value'])} "
                     f"| {fmt(bucket['value_share_pct'])} | {bucket['unpriced_lines']} |")
    lines += ["", f"{result['declared_anchor_quote_lines']} quote lines were named in the case. "
              f"{len(result['quote_lines_without_quantity'])} potential billable rows had no readable quantity and are outside these denominators.",
              "", "### Anchor notes", ""]
    lines.extend(f"- **{row['id']}** · {row['note']}" for row in result["anchors"])
    lines += ["", "### Not-derivable guesses", ""]
    lines.extend(f"- `{rule}` · `{pattern}`" for rule, pattern in result["rules"].items())
    lines += ["", "| Sheet | Row | Description | Guessed rule |", "| --- | ---: | --- | --- |"]
    lines.extend(f"| {cell(row['sheet'])} | {row['row']} | {cell(row['description'])} | {row['rule']} |"
                 for row in result["not_derivable"])
    lines += ["", "### Unmatched system rows", "", "| Drawing | Layer | Block | Quantity | Unit |", "| --- | --- | --- | ---: | --- |"]
    lines.extend(f"| {cell(row['drawing'])} | {cell(row['layer'])} | {cell(row['block'])} | {fmt(row['quantity'], 4)} | {cell(row['unit'])} |"
                 for row in result["extras"])
    lines += ["", "### Drawing timings and warnings", ""]
    for drawing in result["drawings"]:
        lines.append(f"- **{drawing['key']}** · {drawing['seconds']:.3f} s total, {drawing['upload_seconds']:.3f} s upload, "
                     f"{len(drawing['sheets'])} sheets, {len(drawing['rows'])} BOQ rows.")
        codes = Counter(w["code"] for w in drawing["warnings"])
        lines.append("  " + (", ".join(f"{code} × {count}" for code, count in sorted(codes.items())) or "No warnings."))
    if result.get("assistance") is not None:
        lines += ["", "### Rows still flagged for review", ""]
        for drawing in result["drawings"]:
            for row in drawing["rows"]:
                if row["cad_review_required"]:
                    reasons = " / ".join(row.get("cad_review_reasons") or [])
                    lines.append(f"- {drawing['key']} · `{row['id']}` · {row['layer_name']} / {row['block_name'] or 'route'} · {reasons}")
    return "\n".join(lines) + "\n"


def summary(results, skipped, benchmark_mode="auto", runtime=None):
    lines = [f"# Accuracy benchmark summary · {benchmark_mode.upper()}", ""]
    if benchmark_mode == "assisted":
        lines += ["**Dev data, expert-assisted, not a generalisation estimate.**", ""]
    lines.extend(runtime_lines(runtime or {}))
    for key, title in (("dev", "Dev"), ("heldout", "HELD-OUT"), ("self_test", "Self-test")):
        lines.extend([f"## {title}", ""])
        entries = [r for r in results if ("self_test" if r.get("self_test") else r["split"]) == key]
        if not entries:
            lines.extend(["No completed cases in this group.", ""])
            continue
        for item in entries:
            bucket = item["coverage"]["matched"]
            rerun = " · **RERUN AFTER CODE CHANGE**" if item["rerun_after_code_change"] else ""
            lines.append(f"- [{item['case_id']}]({item['report_stem']}.md){rerun} · {bucket['lines']}/{item['quote_lines']} lines "
                         f"and {fmt(bucket['value_share_pct'])}% of known quote value matched. Anchor results {item['anchor_statuses']}.")
            if assist := item.get("assistance"):
                lines.append(f"  {assist['decision_count']} decisions. Accurate value gain {fmt(assist['gain_pct_points'])} pp. "
                             f"Estimated error reduction {fmt(assist['error_reduction_per_decision_vnd'], 0)} VND per decision. "
                             f"{item['review_rows']} rows still require review.")
        lines.append("")
    if skipped:
        lines.extend(["## Skipped", "", *(f"- {name} · {reason}" for name, reason in skipped), ""])
    return "\n".join(lines)
