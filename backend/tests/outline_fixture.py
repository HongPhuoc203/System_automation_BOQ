"""Generate transformed closed outlines for measuring tray lengths in tests."""

import ezdxf


def make_outline_fixture(path):
    doc = ezdxf.new()
    doc.units = 4
    model = doc.modelspace()
    doc.layers.new("FRAME")
    doc.layers.new("CAD_OUTLINES")
    model.add_lwpolyline([(0, 0), (28_000, 0), (28_000, 20_000), (0, 20_000)],
                         close=True, dxfattribs={"layer": "FRAME"})
    model.add_mtext("MẶT BẰNG TẦNG 1", dxfattribs={"insert": (1000, 1000), "char_height": 100})
    straight = doc.blocks.new("LINE_CASSETTE")
    points = [(0, 0), (4000, 0), (4000, 100), (0, 100)]
    straight.add_lwpolyline(points, close=True)
    straight.add_lwpolyline(list(reversed(points)), close=True)
    straight.add_lwpolyline([(0, 800), (500, 800), (500, 1300), (0, 1300)], close=True)
    elbow = doc.blocks.new("CHILD_ELBOW")
    elbow.add_lwpolyline([(0, 0), (3000, 0), (3000, 2100), (2900, 2100), (2900, 100), (0, 100)], close=True)
    host = doc.blocks.new("BEND_HOST")
    host.add_blockref("CHILD_ELBOW", (500, 300), dxfattribs={"rotation": 15})
    edge = doc.blocks.new("DEPTH_FOUR")
    for name in ("THIRD_LEVEL", "SECOND_LEVEL"):
        child = doc.blocks.new(name)
        edge.add_blockref(name, (0, 0))
        edge = child
    edge.add_blockref("CHILD_ELBOW", (0, 0))
    model.add_blockref("LINE_CASSETTE", (3000, 4000), dxfattribs={"layer": "CAD_OUTLINES"})
    model.add_blockref("LINE_CASSETTE", (11_000, 4000), dxfattribs={"layer": "CAD_OUTLINES", "rotation": 37})
    model.add_blockref("BEND_HOST", (3000, 10_000), dxfattribs={"layer": "CAD_OUTLINES"})
    model.add_blockref("DEPTH_FOUR", (13_000, 10_000), dxfattribs={"layer": "CAD_OUTLINES"})
    doc.saveas(path)
