"""Recover explicit quantity columns and preserve the source cell handles."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re

from benchmarks.quote import folded


GRID_EPS_M = .001  # The same alignment tolerance used by the Phase 4A VRF reading.
HEADER_WIDTH_M = 15
BODY_HEIGHT_M = 12
HEADER_TYPES = (
    ("number", r"^(?:no\.?|stt|tt|so tt|item no\.?)$"),
    ("quantity", r"^(?:quantity|qty\.?|q[’']?ty|so luong|s\.?l\.?|qty \(.*\)|sl \(.*\)|"
                 r"khoi luong|k\.?l\.?|s\.?\s*luong|so thanh)$"),
    ("name", r"^(?:name|item|ten|ten thiet bi|ten vat tu|thiet bi|noi dung|component|equipment)$"),
    ("model", r"^(?:model|type|quy cach|kich thuoc|ma hieu|model/type|specification|ky hieu)$"),
    ("unit", r"^(?:unit|dvt|don vi)$"),
    ("description", r"^(?:description|mo ta|dien giai|ghi chu|notes|remarks)$"),
)
SCHEDULE = re.compile(r"\b(?:bang (?:thong ke|ke|tong hop|khoi luong)|schedule|bill of materials|"
                      r"danh muc thiet bi|bang phu tai|panel schedule)\b")

# These irregular layouts were read by inspecting the label coordinates and
# column headings. Store the source handles, never copied quantity values.
REVIEWED_GRIDS = {
    "14E65D": [
        ("14E660", "14E676", "14E677"), ("14E661", "14E66E", "14E66F"), ("14E65E", "14E674", "14E673"),
        ("14E65F", "14E672", None), ("14E680", "14E681", None), ("14E683", "14E684", None),
        ("14E68C", "14E68D", None),
    ],
    "17D906": [("17D90D", "17D911", "17D913"), ("17D903", "17D904", "17D905"), ("17D902", "17D915", "17D914")],
    "17D973": [("17D97A", "17D97E", "17D980"), ("17D970", "17D971", "17D972"), ("17D96F", "17D982", "17D981")],
    "17D9A6": [("17D9AC", "17D9B0", "17D9B1"), ("17D9A0", "17D99E", "17D99F")],
    "17DEAB": [("17DE9C", "17DEA8", None), ("17E09C", "17E099", None), ("17DE98", "17DEA2", None), ("17DE99", "17DEA5", None)],
    "17E14E": [("17E153", "17E157", "17E158"), ("17E147", "17E144", "17E145")],
    "180B62": [("180B75", "180B76", None), ("180B77", "180B78", None), ("180B79", "180B7A", None)],
    "181A08": [("181998", "18199E", None), ("1819A2", "1819A8", None), ("1819AE", "1819B1", None),
               ("1819B7", "1819BA", None), ("1819C2", "1819C8", None), ("1819CC", "1819D2", None),
               ("1819DA", "1819E0", None), ("1819E4", "1819ED", None)],
}


def reviewed_tables(inventory):
    results = []
    for title in inventory["title_candidates"]:
        if title["handle"] not in REVIEWED_GRIDS:
            continue
        cells = {cell["handle"]: cell for cell in inventory["title_neighborhoods"][title["handle"]]}
        rows = []
        for name, qty, unit in REVIEWED_GRIDS[title["handle"]]:
            selected = [cells[handle] for handle in (name, qty, unit) if handle is not None]
            token = re.fullmatch(r"\(SL:\s*(\d+)\)", cells[qty]["text"], re.I)
            value = quantity(token[1] if token else cells[qty]["text"])
            if value is None:
                raise ValueError(f"Reviewed quantity cell {qty} is no longer numeric.")
            rows.append({"quantity": value, "quantity_handle": qty, "name": cells[name]["text"],
                         "model": None, "unit": cells[unit]["text"] if unit else "count column",
                         "description": None, "cells": selected})
        results.append({"kind": "reviewed exploded table", "table_handle": title["handle"], "sheet": title["sheet"],
                        "layout": title["layout"], "layer": title["layer"], "label": title["text"],
                        "cells": sum(len(row["cells"]) for row in rows), "rows": rows,
                        "issue": "Count of verified data cells. Additional columns, headers and drawn graphics were not included."})
    return results


def role(value):
    return next((name for name, pattern in HEADER_TYPES if re.fullmatch(pattern, folded(value))), None)


def quantity(value):
    cleaned = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def cell_row(cells, headers):
    by_role = {role(head["text"]): cell for head, cell in zip(headers, cells, strict=True) if cell is not None}
    qty = by_role.get("quantity", {})
    value = quantity(qty.get("text", ""))
    if value is None or len(by_role) < 2:
        return None
    return {"quantity": value, "quantity_handle": qty.get("handle"), "name": by_role.get("name", {}).get("text"),
            "model": by_role.get("model", {}).get("text"), "unit": by_role.get("unit", {}).get("text"),
            "description": by_role.get("description", {}).get("text"),
            "cells": [{"text": cell["text"], "handle": cell.get("handle"), "layer": cell.get("layer")}
                      for cell in cells if cell is not None]}


def native_tables(scanned):
    for table in scanned:
        cells = table["cells"]
        first = next((i for i, row in enumerate(cells) if any(role(cell) == "quantity" for cell in row)), None)
        content = []
        if first is not None:
            headers = [{"text": cell} for cell in cells[first]]
            for i, line in enumerate(cells[first+1:], start=first+2):
                padded = (line + [""] * len(headers))[:len(headers)]
                row = cell_row([{"text": val, "handle": f"{table['handle']}:{i},{j}"}
                                if val else None for j, val in enumerate(padded, 1)], headers)
                if row:
                    content.append(row)
        yield {"kind": "native CAD table", "table_handle": table["handle"], "layout": table["layout"],
               "sheet": table["sheet"], "layer": table["layer"], "cells": sum(len(row) for row in cells),
               "rows": content, "issue": table["issue"] or (None if content else "No verified quantity column and rows")}


def grid_tables(labels):
    groups = defaultdict(list)
    for label in labels:
        groups[label["layout"], label["sheet"]].append(label)
    output = []
    header_candidates = []
    for (layout, sheet), cells in groups.items():
        headings = [(role(cell["text"]), cell) for cell in cells if role(cell["text"])]
        for _, heading in [(name, cell) for name, cell in headings if name == "quantity"]:
            x, y = heading["point"]
            aligned = [(name, cell) for name, cell in headings if abs(cell["point"][1]-y) <= GRID_EPS_M
                       and abs(cell["point"][0]-x) <= HEADER_WIDTH_M]
            numbers = sorted(cell["point"][0] for name, cell in aligned if name == "number")
            left = max((value for value in numbers if value < x), default=x-HEADER_WIDTH_M)
            right = min((value for value in numbers if value > x), default=left+HEADER_WIDTH_M)
            columns = [cell for _, cell in sorted(aligned, key=lambda item: item[1]["point"][0])
                       if left - GRID_EPS_M <= cell["point"][0] < right and abs(cell["point"][0]-x) <= HEADER_WIDTH_M]
            if heading not in columns or len({role(col["text"]) for col in columns}) < 3:
                header_candidates.append(heading)
                continue
            # Take cells on the same explicit column x and body y as each numeric quantity.
            stop = max((cell["point"][1] for name, cell in headings if name == "quantity"
                        and abs(cell["point"][0]-x) <= GRID_EPS_M and y - BODY_HEIGHT_M <= cell["point"][1] < y-GRID_EPS_M),
                       default=y-BODY_HEIGHT_M)
            qty_cells = sorted((cell for cell in cells if abs(cell["point"][0]-x) <= GRID_EPS_M
                                and stop < cell["point"][1] < y-GRID_EPS_M and quantity(cell["text"]) is not None),
                               key=lambda cell: -cell["point"][1])
            contents = []
            for qty in qty_cells:
                col_cells = [next((c for c in cells if abs(c["point"][0]-col["point"][0]) <= GRID_EPS_M
                                   and abs(c["point"][1]-qty["point"][1]) <= GRID_EPS_M), None) for col in columns]
                detected = cell_row(col_cells, columns)
                if detected:
                    contents.append(detected)
            if contents:
                output.append({"kind": "aligned text grid", "table_handle": heading["handle"], "sheet": sheet,
                               "layout": layout, "layer": heading["layer"], "point_m": heading["point"],
                               "headers": [{"text": cell["text"], "handle": cell["handle"]} for cell in columns],
                               "cells": len(columns) + sum(len(row["cells"]) for row in contents), "rows": contents})
            else:
                header_candidates.append(heading)
    titles = [label for label in labels if SCHEDULE.search(folded(label["text"]))]
    return output, titles, header_candidates


def inventory(scan):
    grids, titles, headers = grid_tables(scan.labels)
    tables = list(native_tables(scan.tables)) + grids
    frame_map = {s.label: s for s in scan.takeoff.sheets}
    vrf_tables = [table for table in tables if any(folded(row["description"]) == "copper pipe" for row in table["rows"])]
    for index, table in enumerate(sorted(vrf_tables, key=lambda t: int(t["table_handle"].split("/")[0], 16)), 1):
        table["label"] = f"VRF-{index}"
        frame = frame_map.get(table["sheet"])
        table["workshop_guess"] = next((workshop for key, workshop in (("315AE2", "3"), ("315AE3", "5"))
                                        if frame and key in frame.frame_handles), None)
        table["copper_m"] = sum(row["quantity"] for row in table["rows"] if folded(row["description"]) == "copper pipe")
    neighborhoods = {}
    for title in titles:
        x, y = title["point"]
        neighbors = [cell for cell in scan.labels if cell["layout"] == title["layout"] and cell["sheet"] == title["sheet"]
                     and abs(cell["point"][0]-x) <= 7.5 and y-8 <= cell["point"][1] <= y+.5]
        neighborhoods[title["handle"]] = sorted(neighbors, key=lambda c: (-c["point"][1], c["point"][0]))[:180]
    return {"tables": tables, "title_candidates": titles, "unresolved_quantity_headers": headers,
            "title_neighborhoods": neighborhoods}
