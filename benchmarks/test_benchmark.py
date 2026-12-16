from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from benchmarks import synthetic
from benchmarks.quote import read_quote, reference_lines
from benchmarks.report import quantities
from benchmarks.run import CASES, read_case, register_heldout


class BenchmarkTests(TestCase):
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
