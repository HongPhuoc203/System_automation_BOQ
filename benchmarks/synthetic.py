"""Generate an original fixture and quote with an independent known result."""

from decimal import Decimal
from pathlib import Path

import ezdxf
from openpyxl import Workbook


def generate(directory: Path):
    doc = ezdxf.new()
    doc.units = 4
    for layer in ("FRAME", "ME_DEVICE", "ME_PIPE"):
        doc.layers.new(layer)
    for name in ("WC_BENCH", "AUX_BENCH"):
        doc.blocks.new(name).add_circle((0, 0), 30)
    model = doc.modelspace()
    for index in range(3):
        x = index * 18_000
        model.add_lwpolyline([(x, 0), (x + 14_000, 0), (x + 14_000, 10_000), (x, 10_000)],
                            close=True, dxfattribs={"layer": "FRAME"})
        caption = "MẶT BẰNG CẤP NƯỚC TẦNG 1" if index < 2 else "CHI TIẾT CẤP NƯỚC"
        model.add_mtext(caption, dxfattribs={"insert": (x + 1000, 1000), "char_height": 100})
        for offset in (2000, 6000):
            model.add_blockref("WC_BENCH", (x + offset, 3000), dxfattribs={"layer": "ME_DEVICE"})
        model.add_line((x + 1000, 4000), (x + 10_000, 4000), dxfattribs={"layer": "ME_PIPE"})
    model.add_blockref("AUX_BENCH", (3000, 6500), dxfattribs={"layer": "ME_DEVICE"})
    doc.saveas(directory / "synthetic.dxf")
    book = Workbook()
    sheet = book.active
    sheet.title = "Synthetic"
    sheet.append(["No.", "Description", "Unit", "Quantity", "Unit price", "Value"])
    for line_no, description, unit, quantity, price in (
        (1, "WC fixture", "cái", 2, 100),
        (2, "Pipe", "m", 20, 20),
        (3, "Nhân công hỗ trợ", "gói", 1, 50),
        (4, "Socket absent from CAD", "cái", 4, 30),
        (5, "Unanchored valve", "cái", 2, 40),
    ):
        sheet.append([line_no, description, unit, quantity, price, quantity * price])
    book.save(directory / "synthetic.xlsx")


def check(result):
    expected = {"wc": (2, 2, "exact"), "pipe": (20, 18, "under"), "socket": (4, None, "missing")}
    actual = {anchor["id"]: (anchor["expected_quantity"], anchor["system_quantity"], anchor["status"])
              for anchor in result["anchors"]}
    coverage = {key: (bucket["lines"], bucket["value"]) for key, bucket in result["coverage"].items()}
    if actual != expected or coverage != {"matched": (2, 600), "not_derivable": (1, 50), "unmatched": (2, 200)}:
        raise ValueError(f"Synthetic oracle failed: {actual}, {coverage}.")
    if [(row["block"], row["quantity"]) for row in result["extras"]] != [("AUX_BENCH", Decimal(1))]:
        raise ValueError("Synthetic oracle expected exactly one unmatched AUX_BENCH placement.")
