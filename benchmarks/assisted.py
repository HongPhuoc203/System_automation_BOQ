"""Replay declared engineer choices through the isolated CAD API."""

from collections import defaultdict

import yaml

from .live import get_json, wait_calculated, read_drawing


KEYS = {
    "block_class": ({"block", "device_class"}, {"item_name"}),
    "outline_measure": ({"target_kind", "name", "enabled"}, set()),
    "route_merge": ({"layer", "use_merged"}, set()),
    "schedule_link": ({"drawing", "layer", "sheet", "cell_handle", "use_schedule"}, {"block"}),
}
CLASSES = {"switch", "socket", "tray", "lighting", "plumbing", "hvac", "electrical"}
ENGINEER = "Isolated expert-assisted benchmark"
DISCLAIMER = "Dev data, expert-assisted, not a generalisation estimate."


def read_actions(path):
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    if (not isinstance(manifest, dict) or set(manifest) - {"actions", "note"}
            or not isinstance(manifest.get("actions"), list) or not isinstance(manifest.get("note", ""), str)):
        raise ValueError(f"{path}: expected an actions list and optional note.")
    seen = set()
    order = list(KEYS)
    phase = -1
    for action in manifest["actions"]:
        kind = action.get("action") if isinstance(action, dict) else None
        if not isinstance(kind, str) or kind not in KEYS:
            raise ValueError(f"{path}: unknown assisted action.")
        required, optional = KEYS[kind]
        parameters = set(action) - {"action", "reason"}
        reason = action.get("reason")
        if not required <= parameters <= required | optional or not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{path}: invalid parameters or missing reason for {kind}.")
        for field in parameters:
            if field in {"use_merged", "use_schedule", "enabled"}:
                if type(action[field]) is not bool:
                    raise ValueError(f"{path}: {field} must be boolean.")
            elif not isinstance(action[field], str) or not action[field].strip():
                raise ValueError(f"{path}: {field} must be non-empty text.")
        if kind == "block_class" and action["device_class"] not in CLASSES:
            raise ValueError(f"{path}: invalid block device class.")
        if kind == "outline_measure" and action["target_kind"] not in {"block", "layer"}:
            raise ValueError(f"{path}: outline target must be a block or layer.")
        identity = (kind, action.get("drawing"), action.get("layer"), action.get("block", "").casefold(),
                    action.get("target_kind"), action.get("name", "").casefold())
        if identity in seen or order.index(kind) < phase:
            raise ValueError(f"{path}: duplicate action target or actions out of order.")
        seen.add(identity)
        phase = order.index(kind)
    return manifest


def only(values, message):
    values = list(values)
    if len(values) != 1:
        raise ValueError(f"{message}: found {len(values)}, expected exactly one.")
    return values[0]


def schedule_payload(action, drawing):
    row = only((row for row in drawing["rows"] if row["layer_name"] == action["layer"]
                and row["block_name"] == action.get("block")), "Assisted BOQ row selector")
    cells = ((table["id"], line["id"], index)
             for table in drawing["schedules"] if table["sheet"] == action["sheet"] and table["confidence"] == "high"
             for line in table["rows"] for index in table["numeric_columns"]
             if (cell := line["cells"][index]) and cell.get("value") is not None and cell.get("handle") == action["cell_handle"])
    table_id, row_id, index = only(cells, "Assisted numeric schedule-cell selector")
    return row["id"], {"table_id": table_id, "row_id": row_id, "column": index,
                       "use_schedule": action["use_schedule"], "confirmed_by": ENGINEER}


def apply_actions(client, project, drawings, actions, timeout):
    phases = defaultdict(list)
    for action in actions:
        phases[action["action"]].append(action)
    for action in phases["block_class"]:
        payload = {"block_name": action["block"], "scope": "project", "device_class": action["device_class"]}
        if item := action.get("item_name"):
            payload.update(action="map", item_name=item)
        get_json(client, "PUT", f"/projects/{project}/cad-block-rules", json=payload)
    if phases["block_class"]:
        for drawing in drawings:
            pending = get_json(client, "PATCH", f"/drawings/{drawing['id']}/sheets", json=[])
            wait_calculated(client, pending, timeout)
    for action in phases["outline_measure"]:
        pending = get_json(client, "PUT", f"/projects/{project}/cad-outline-rules",
                           json={"target_kind": action["target_kind"], "name": action["name"], "enabled": action["enabled"],
                                 "scope": "project", "confirmed_by": ENGINEER})
        for status in pending:
            wait_calculated(client, status, timeout)
    for action in phases["route_merge"]:
        pending = get_json(client, "PUT", f"/projects/{project}/cad-route-rules",
                           json={"layer_name": action["layer"], "use_merged": action["use_merged"], "confirmed_by": ENGINEER})
        for status in pending:
            wait_calculated(client, status, timeout)

    if phases["block_class"] or phases["route_merge"] or phases["outline_measure"]:
        drawings = [read_drawing(client, drawing) for drawing in drawings]
    by_key = {drawing["key"]: drawing for drawing in drawings}
    for action in phases["schedule_link"]:
        row_id, payload = schedule_payload(action, by_key[action["drawing"]])
        result = get_json(client, "PUT", f"/boq/{row_id}/cad-schedule", json=payload)
        if result["schedule_comparison"]["applied"] != action["use_schedule"]:
            raise ValueError("The isolated API did not apply the declared schedule choice.")
    return [read_drawing(client, drawing) for drawing in drawings] if phases["schedule_link"] else drawings
