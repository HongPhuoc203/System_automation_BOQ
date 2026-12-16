from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from benchmarks import synthetic
from benchmarks.assisted import read_actions, schedule_payload
from benchmarks.quote import read_quote, reference_lines
from benchmarks.report import quantities, value_accuracy
from benchmarks.run import CASES, read_case, register_heldout


class BenchmarkTests(TestCase):
    def test_only_explicit_unclassified_takeoff_can_bypass_a_sheet_role_filter(self):
        sheets = [{"id": name, "label": name, "caption": caption, "floor_guess": "1", "discipline_guess": None,
                   "included": True, "confirmed": True, "type_guess": "plan"}
                  for name, caption in (("tray", "Tray plan"), ("switch", "Switch plan"))]
        parts = [{"sheet_id": "tray", "count": 1, "unclassified_plan_count": 1},
                 {"sheet_id": "switch", "count": 0, "unclassified_plan_count": 0}]
        row = {"id": "switches", "layer_name": "DEVICES", "block_name": "SYM", "unit": "count", "total_qty": "1",
               "sheet_breakdown": parts}
        draw = {"key": "test", "sheets": sheets, "rows": [row]}
        selector = {"unit": "count", "blocks": {"SYM": 1}, "sheets": {"caption_regex": "^switch"}}
        self.assertEqual(quantities([draw], selector)[0], 1)
        for part in parts:
            part.pop("unclassified_plan_count")
        self.assertEqual(quantities([draw], selector)[0], 0)

    def test_outline_width_selector_counts_only_the_declared_width(self):
        sheet = {"id": "sheet", "label": "S01", "caption": "Plan", "floor_guess": "1",
                 "discipline_guess": None, "included": True, "confirmed": True}
        row = {"id": "estimate", "layer_name": "L", "block_name": ":outline:key", "unit": "m", "total_qty": "90",
               "sheet_breakdown": [{"sheet_id": "sheet", "length_m": 90, "outline_source_block": "Family", "outline_widths": [
                   {"width_mm": 50, "retained_outline_count": 3, "estimated_length_m": 30},
                   {"width_mm": 200, "retained_outline_count": 1, "estimated_length_m": 60},
               ]}]}
        value, _, _ = quantities([{"key": "test", "sheets": [sheet], "rows": [row]}],
                                 {"unit": "m", "blocks": {"Family": 1}, "outline_width_mm": 50})
        self.assertEqual(value, 30)

    def test_assisted_manifest_requires_reasons_and_exact_action_targets(self):
        manifest = read_actions(CASES / "bn_dien" / "assisted.yaml")
        self.assertTrue(manifest["actions"])
        self.assertEqual({action["action"] for action in manifest["actions"]}, {"block_class", "outline_measure"})
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "assisted.yaml"
            path.write_text("actions: [{action: route_merge, layer: ROUTE, use_merged: true}]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing reason"):
                read_actions(path)

    def test_assisted_schedule_selector_uses_a_unique_persisted_numeric_cell(self):
        action = {"layer": "ROUTE", "sheet": "S01", "cell_handle": "AB", "use_schedule": True}
        grid = {"sheet": "S01", "confidence": "high", "id": "stored-table", "numeric_columns": [0],
                "rows": [{"id": "stored-row", "cells": [{"value": "12.75", "handle": "AB"}]}]}
        drawing = {"schedules": [grid], "rows": [{"id": "boq", "layer_name": "ROUTE", "block_name": None}]}
        row, payload = schedule_payload(action, drawing)
        self.assertEqual(row, "boq")
        self.assertEqual((payload["table_id"], payload["row_id"], payload["column"]), ("stored-table", "stored-row", 0))
        self.assertTrue(payload["use_schedule"])
        with self.assertRaisesRegex(ValueError, "exactly one"):
            schedule_payload(action, {**drawing, "schedules": [grid, grid]})

    def test_accurate_value_and_absolute_error_are_distinct_metrics(self):
        result = {"known_quote_value": 800, "anchors": [
            {"status": "exact", "expected_quantity": 10, "absolute_error": 0, "quote_lines": [{"value": 200}]},
            {"status": "under", "expected_quantity": 20, "absolute_error": 5, "quote_lines": [{"value": 400}, {"value": None}]},
        ]}
        scores = value_accuracy(result)
        self.assertEqual(scores["accurate_value_pct"], 25)
        self.assertEqual(scores["estimated_anchor_error_vnd"], 100)

    def test_layer_selector_preserves_accented_layer_identity(self):
        rows = [
            {"id": "matched", "layer_name": "ỐNG ĐỒNG", "block_name": None, "unit": "m", "total_qty": "4"},
            {"id": "other", "layer_name": "ONG DONG", "block_name": None, "unit": "m", "total_qty": "20"},
        ]
        result, _, used = quantities([{"key": "test", "sheets": [], "rows": rows}], {"layer": "Ống đồng", "unit": "m"})
        self.assertEqual(result, 4)
        self.assertEqual(used, {("matched", None)})

    def test_synthetic_quote_groups_and_reference_text(self):
        config = read_case(CASES / "synthetic" / "case.yaml")
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            synthetic.generate(path)
            lines, skipped, _ = read_quote(path / "synthetic.xlsx", config["quote"]["sheets"])
            groups = reference_lines(config["anchors"], lines)
            self.assertFalse(skipped)
            self.assertEqual(groups["pipe"][0].quantity, 20)
            self.assertEqual(groups["pipe"][0].value, 400)
            config["anchors"][0]["quote_text"] = "Wrong reference"
            with self.assertRaisesRegex(ValueError, "text .* changed"):
                reference_lines(config["anchors"], lines)

    def test_heldout_manifest_and_application_commit_guards(self):
        path = CASES / "heldout_template" / "case.yaml"
        with TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "attempts.sqlite3"
            with patch("benchmarks.run.git", return_value=b"different content"):
                with self.assertRaisesRegex(ValueError, "must be committed"):
                    register_heldout(path, "first", False, ledger)
            self.assertFalse(ledger.exists())
            with patch("benchmarks.run.git", return_value=path.read_bytes()):
                self.assertEqual(register_heldout(path, "first", False, ledger), ("first", False))
                self.assertEqual(register_heldout(path, "first", False, ledger), ("first", False))
                with self.assertRaisesRegex(ValueError, "requires --allow-rerun"):
                    register_heldout(path, "other", False, ledger)
                self.assertEqual(register_heldout(path, "other", True, ledger), ("first", True))
                self.assertEqual(register_heldout(path, "first", False, ledger), ("first", False))
