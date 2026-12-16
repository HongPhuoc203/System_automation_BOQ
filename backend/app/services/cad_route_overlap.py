"""Measure overlapping straight segments without changing the source geometry."""

from shapely.geometry import LineString
from shapely.strtree import STRtree


def segments(geometry):
    if geometry.geom_type in {"LineString", "LinearRing"}:
        points = list(geometry.coords)
        yield from (LineString((a, b)) for a, b in zip(points, points[1:]) if a != b)
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from segments(part)


def projected_overlap(first, second, tolerance):
    (x, y), (end_x, end_y) = first.coords
    length = first.length
    ux, uy = (end_x - x) / length, (end_y - y) / length
    (start, offset), (end, end_offset) = sorted(
        ((px - x) * ux + (py - y) * uy, (py - y) * ux - (px - x) * uy) for px, py in second.coords
    )
    lo, hi = max(0, start), min(length, end)
    if hi - lo <= 1e-9:
        return None
    # Test direction over the shorter segment and separation at both ends of
    # the actual overlap. Point crossings do not count as shared length.
    slope = (end_offset - offset) / (end - start)
    if abs(slope) * min(length, second.length) > tolerance:
        return None
    if max(abs(offset + (lo - start) * slope), abs(offset + (hi - start) * slope)) > tolerance:
        return None
    return lo, hi


def overlap_length(parts, tolerance):
    """Count each segment's coverage by earlier segments once, even for three or more copies."""
    sources = [(handle, line) for handle, geometry in parts for line in segments(geometry)]
    lines = [line for _, line in sources]
    tree = STRtree(lines)
    covered = 0.0
    handles = set()
    for index, line in enumerate(lines):
        intervals = []
        for earlier in tree.query(line, predicate="dwithin", distance=tolerance):
            if earlier >= index:
                continue
            if interval := projected_overlap(line, lines[earlier], tolerance):
                intervals.append(interval)
                handles.update((sources[index][0], sources[earlier][0]))
        end = 0.0
        for lo, hi in sorted(intervals):
            covered += max(0.0, hi - max(lo, end))
            end = max(end, hi)
    return covered, sorted(handles)
