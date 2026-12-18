import unittest
from decimal import Decimal

from benchmarks.analysis.work_list_links import evaluate, qualified_targets


class WorkListLinkMetricsTests(unittest.TestCase):
    def test_partial_family_hit_does_not_credit_accurately_linked_value(self):
        ranked = {"by_line": {"line": [{"cad_id": "a"}, {"cad_id": "b"}]},
                  "by_family": {"a": [{"line_id": "line"}], "b": [{"line_id": "other"}, {"line_id": "line"}]}}
        result = evaluate(ranked, {"line": (Decimal(10), Decimal(500))},
                          {"line": {"ids": {"a", "b"}, "missing": 0, "tolerance": Decimal(0)}},
                          {"a": Decimal(4), "b": Decimal(6)})
        self.assertEqual(result["metrics"]["1"]["linked_vnd"], "500")
        self.assertEqual(result["metrics"]["1"]["linked_and_accurate_vnd"], "0")
        self.assertEqual(result["metrics"]["3"]["linked_and_accurate_vnd"], "500")
        self.assertEqual(result["metrics"]["1"]["family_hit_rate"], 0.5)

    def test_candidate_only_lines_do_not_become_ground_truth(self):
        sample = {"quote_sheet": "Quote", "quote_row": 9, "sources": [{"layer": "Pipe"}], "confidence": "high"}
        evidence = {"cases": [{"case": "dev", "rows": [{**sample, "state": "c"}, {**sample, "state": "a", "quote_row": 10}]}]}
        self.assertEqual([row["quote_row"] for row in qualified_targets(evidence, "dev")], [10])
