"""Generate a small DXF with repeated floor plans and an excluded detail sheet."""

import ezdxf


def make_sheet_fixture(path):
    doc = ezdxf.new()
    doc.units = 4
    model = doc.modelspace()
    for layer in ("FRAME", "ME_DEVICE", "ME_PIPE"):
        doc.layers.new(layer)
    for symbol in ("WC", "SCOOTER"):
        doc.blocks.new(symbol).add_circle((0, 0), 30)
    for index in range(5):
        x = index * 18_000
        model.add_lwpolyline([(x, 0), (x + 14_000, 0), (x + 14_000, 10_000), (x, 10_000)],
                            close=True, dxfattribs={"layer": "FRAME"})
        caption = "MẶT BẰNG CẤP NƯỚC TẦNG 1" if index < 4 else "CHI TIẾT BỒN CẦU"
        model.add_mtext(caption, dxfattribs={"insert": (x + 1000, 1000), "char_height": 100})
        for offset in range(9):
            model.add_blockref("WC", (x + 2000 + offset * 500, 3000), dxfattribs={"layer": "ME_DEVICE"})
        model.add_blockref("SCOOTER", (x + 3000, 6000), dxfattribs={"layer": "ME_DEVICE"})
        model.add_line((x - 1000, 4000), (x + 7000, 4000), dxfattribs={"layer": "ME_PIPE"})
    doc.saveas(path)


if __name__ == "__main__":
    import sys
    make_sheet_fixture(sys.argv[1])
