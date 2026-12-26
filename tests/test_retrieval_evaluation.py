"""Retrieval metrics and command exit status on small, deterministic result sets."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import evaluate_retrieval as evaluation


class RetrievalEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.queries = [
            {"query_id": f"test-{i}", "origin": origin, "query": f"query-{i}",
             "tenant_id": "alpha", "department_id": "operations", "trip_date": "2026-10-09",
             "expected_policy_ids": ["alpha-hotel-current"]}
            for i, origin in enumerate(("human", "generated", "generated"))
        ]
        self.service = evaluation.prepare_database([], self.queries)
        self.addCleanup(self.service._folder.cleanup)

    def test_origin_metrics_keep_empty_results_in_the_denominator(self):
        hit = {"policy_id": "alpha-hotel-current"}
        other = {"policy_id": "alpha-train"}
        with patch.object(self.service, "search_policies", side_effect=[[hit], [other, hit], []]):
            measured = evaluation.run(self.service, self.queries)
        self.assertEqual(measured["recall"]["@1"], 1 / 3)
        self.assertEqual(measured["mrr"], 0.5)
        self.assertEqual(measured["leaks"], 0)
        human = measured["by_origin"]["human"]
        generated = measured["by_origin"]["generated"]
        self.assertEqual((human["queries"], human["recall"]["@1"]), (1, 1.0))
        self.assertEqual((generated["queries"], generated["recall"]["@3"]), (2, 0.5))
        self.assertEqual((generated["empty_results"], generated["mrr"]), (1, 0.25))

    def test_out_of_scope_result_fails_cli_and_preserves_diagnostics(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            raw, report = root / "results.json", root / "report.md"
            with (patch.multiple(evaluation, ROOT=root, RAW_PATH=raw, REPORT_PATH=report),
                  patch.object(evaluation, "load_queries", return_value=self.queries[:1]),
                  patch.object(evaluation, "prepare_database", return_value=self.service),
                  patch.object(self.service, "search_policies", return_value=[{"policy_id": "outside"}]),
                  patch("sys.argv", ["evaluate_retrieval.py", "--mode", "keyword"]),
                  redirect_stdout(io.StringIO())):
                code = evaluation.main()
            self.assertNotEqual(code, 0)
            result = json.loads(raw.read_text(encoding="utf-8"))[0]
            self.assertEqual(result["leaks"], 1)
            self.assertEqual(result["per_query"][0]["out_of_scope"], ["outside"])
            self.assertEqual(result["per_query"][0]["query_id"], "test-0")
            self.assertIsNone(result["per_query"][0]["rank"])
            self.assertIn("human", report.read_text(encoding="utf-8"))
