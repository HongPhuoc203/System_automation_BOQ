"""Compare captured BG upload timings for the two Phase 7 application snapshots."""

from argparse import ArgumentParser
from pathlib import Path
from statistics import mean
import json

from .run import markdown


def compare(historical, current):
    prior_hashes, now_hashes = historical["input_hashes"], current["input_hashes"]
    if not prior_hashes or any(now_hashes.get(name) != digest for name, digest in prior_hashes.items()):
        raise ValueError("The historical and current DXF inputs must have identical hashes.")
    groups = {}
    for revision, snapshot, types in (("historical", historical, (".dxf",)), ("current", current, (".dxf", ".dwg"))):
        for ext in types:
            found = [t["stages"] for t in snapshot["trials"] if t["format"] == ext and t["outcome"] == "calculated"]
            if len(found) != 3:
                raise ValueError(f"Expected three complete {revision} {ext} trials, got {len(found)}.")
            groups[revision, ext] = found
    old_dxf = groups["historical", ".dxf"]
    new_dxf = groups["current", ".dxf"]
    stage = lambda trials, name: mean(t[name] for t in trials)
    old_wall, new_wall = (stage(trials, "upload_to_calculated") for trials in (old_dxf, new_dxf))
    old_parse, new_parse = (stage(trials, "parse_total") for trials in (old_dxf, new_dxf))
    overlap, schedules = (stage(new_dxf, name) for name in ("overlap", "schedules"))
    new_dwg = groups["current", ".dwg"]
    conversion = stage(new_dwg, "conversion")
    return markdown([historical, current]) + (
        "\n## Timing comparison\n\n"
        f"For identical DXF bytes on the isolated stack, upload-to-CALCULATED averaged {old_wall:.3f} s at the first checkpoint "
        f"and {new_wall:.3f} s at the final checkpoint ({new_wall-old_wall:+.3f} s). Worker parsing averaged {old_parse:.3f} s "
        f"and {new_parse:.3f} s. The current overlap and schedule spans averaged {overlap:.3f} s and {schedules:.3f} s per parse. "
        f"The current DWG conversion span averaged {conversion:.3f} s.\n\n"
        "The overlap stage adds measurable work. The earlier 60-to-85-second observations timed the full benchmark collection, including "
        "unit confirmation and readback. This timed comparison ends at CALCULATED and cannot attribute that entire historical wall-time gap. "
        "The sample size is three per format and checkpoint, on a shared host. The current DWG and DXF have different input bytes and upload sizes.\n"
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    old, new = (json.loads(path.read_text(encoding="utf-8")) for path in (args.historical, args.current))
    args.output.write_text(compare(old, new), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
