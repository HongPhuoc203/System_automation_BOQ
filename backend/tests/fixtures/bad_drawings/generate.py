from pathlib import Path

import ezdxf


def drawing(*layers, units=4):
    doc = ezdxf.new()
    doc.units = units
    for layer in layers:
        doc.layers.new(layer)
    return doc, doc.modelspace()


def device(doc, name):
    doc.blocks.new(name).add_circle((0, 0), 50)


def generate(output: Path):
    output.mkdir(parents=True, exist_ok=True)

    doc, model = drawing("ME_LIGHT", "WALL_LIGHT", "KT_DEN")
    model.add_line((0, 0), (40000, 0))
    model.add_line((0, 2000), (20000, 2000), dxfattribs={"layer": "ME_LIGHT"})
    model.add_line((0, 4000), (10000, 4000), dxfattribs={"layer": "ME_LIGHT"})
    device(doc, "DEN_LED_12W")
    for layer, count, y in (("WALL_LIGHT", 5, 6000), ("KT_DEN", 3, 8000)):
        for index in range(count):
            model.add_blockref("DEN_LED_12W", (index * 1000, y), dxfattribs={"layer": layer})
    doc.saveas(output / "mixed_layers.dxf")

    doc, model = drawing("ME_LIGHT", "ME_SOCKET")
    device(doc, "DEN_LED_12W")
    device(doc, "O_CAM")
    apartment = doc.blocks.new("CAN_HO_DIEN_HINH_A")
    for index in range(4):
        apartment.add_blockref("DEN_LED_12W", (index * 1000, 0), dxfattribs={"layer": "ME_LIGHT"})
    for index in range(2):
        apartment.add_blockref("O_CAM", (index * 1000, 2000), dxfattribs={"layer": "ME_SOCKET"})
    apartment.add_line((0, 0), (15000, 0), dxfattribs={"layer": "ME_LIGHT"})
    for x in (0, 18000):
        model.add_blockref("CAN_HO_DIEN_HINH_A", (x, 0), dxfattribs={"layer": "ME_LIGHT"})
    doc.saveas(output / "nested_blocks.dxf")

    doc, model = drawing("ME_WIRE")
    for index in range(20):
        x = index * 500
        model.add_line((x, 0), (x + 300, 0), dxfattribs={"layer": "ME_WIRE"})
    doc.saveas(output / "exploded_dashes.dxf")

    doc, model = drawing("ME_SOCKET", "ME_WIRE")
    device(doc, "O_CAM")
    for start, end in ((0, 10000), (10000, 0)):
        model.add_line((start, 0), (end, 0), dxfattribs={"layer": "ME_WIRE"})
        model.add_blockref("O_CAM", (3000, 0), dxfattribs={"layer": "ME_SOCKET"})
    doc.saveas(output / "duplicate_geometry.dxf")

    for name, units, length in (("metres_declared_mm", 4, 25), ("mm_declared_inches", 1, 10000)):
        doc, model = drawing("ME_WIRE", units=units)
        model.add_line((0, 0), (length, 0), dxfattribs={"layer": "ME_WIRE"})
        doc.saveas(output / f"{name}.dxf")

    (output / "corrupted.dxf").write_bytes(b"This is not a DXF file.\n")

    doc, model = drawing("A-WALL", "A-HATCH", "A-ROOM")
    room = [(0, 0), (6000, 0), (6000, 5000), (0, 5000)]
    model.add_lwpolyline(room, close=True, dxfattribs={"layer": "A-WALL"})
    hatch = model.add_hatch(dxfattribs={"layer": "A-HATCH"})
    hatch.paths.add_polyline_path(room, is_closed=True)
    model.add_text("PHONG KHACH", dxfattribs={"layer": "A-ROOM", "insert": (3000, 2500)})
    doc.saveas(output / "architecture_only.dxf")

    doc, model = drawing("ME_LIGHT", "ME_WIRE")
    device(doc, "DEN_LED_12W")
    model.add_line((0, 0), (12000, 0), dxfattribs={"layer": "ME_WIRE"})
    model.add_blockref("DEN_LED_12W", (3000, 0), dxfattribs={"layer": "ME_LIGHT"})
    model.add_blockref("DEN_LED_12W", (6000, 0), dxfattribs={"layer": "ME_LIGHT"})
    doc.saveas(output / "clean.dxf")


if __name__ == "__main__":
    generate(Path(__file__).parent)
