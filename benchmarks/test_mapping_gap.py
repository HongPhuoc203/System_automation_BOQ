from decimal import Decimal
from unittest import TestCase


class MappingGapTests(TestCase):
    def test_classification_distinguishes_mapping_from_takeoff_and_uncertainty(self):
        from benchmarks.analysis.mapping_gap import row_state

        quote = Decimal(10)
        self.assertEqual(row_state(quote, linked=Decimal(10)), "a")
        self.assertEqual(row_state(quote, linked=Decimal(0)), "b")
        self.assertEqual(row_state(quote, family=True), "c")
        self.assertEqual(row_state(quote, verified_missing=True), "d")
        self.assertEqual(row_state(quote), "e")

    def test_socket_inventory_keeps_excluded_and_non_socket_families(self):
        from benchmarks.analysis.mapping_gap import socket_inventory

        sheet = {"id": "S", "label": "S", "caption": "Socket plan", "included": True}
        rows = [{"id": "counted", "block_name": "Sockets", "layer_name": "Devices", "unit": "cái",
                 "sheet_breakdown": [{"sheet_id": "S", "count": 2, "saved_count": 1}]}]
        drawings = [{"sheets": [sheet], "warnings": [], "rows": rows}]
        evidence = {"inserts": [
            {"sheet": "S", "layer": "Devices", "block": "Sockets", "count": 3, "handles": ["10"], "excluded": ""},
            {"sheet": "S", "layer": "Reference", "block": "Backdrop", "count": 9, "handles": ["20"], "excluded": "excluded layer"},
        ]}
        data = socket_inventory(drawings, evidence, {"sheets": {"caption_regex": "^socket"}, "blocks": {"Sockets": 1}})
        by_block = {row["block"]: row for row in data}
        self.assertEqual(by_block["Sockets"]["retained"], 2)
        self.assertEqual(by_block["Sockets"]["suppressed"], 1)
        self.assertEqual(by_block["Backdrop"]["retained"], 0)
        self.assertEqual(by_block["Backdrop"]["exclusion"], "excluded layer")
