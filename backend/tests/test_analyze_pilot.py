"""Local synthetic fixtures only. Never run tests against the configured pilot pack."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from scripts import analyze_pilot as pilot


class PilotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.events = self.folder / "ndr_events.jsonl"
        self.samples = self.folder / "sample_conversations.jsonl"
        self.events.touch()
        self.samples.touch()
        self.event = {
            "awb": "test-a", "ndr_id": "test-n", "reason_code": "ADDRESS_ISSUE",
            "customer": {"preferred_language": "hi"}, "attempt_no": 1,
            "brand": "Plum", "payment_mode": "COD",
        }
        self.sample = {"language": "en", "customer_turns": ["test-turn"],
                       "gold": {"action": "redirect"}}

    def write(self, path, *rows):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def test_totals_and_distributions(self):
        other = dict(self.event, awb="test-b", ndr_id="test-m", attempt_no=2)
        self.write(self.events, self.event, other)
        self.write(self.samples, self.sample)
        summary, events, samples = pilot.analyze(self.folder)
        self.assertEqual(summary["NDR events"], 2)
        self.assertEqual(summary["Sample conversations"], 1)
        self.assertEqual(events["Attempt number"], {1: 1, 2: 1})
        self.assertEqual(events["Failure reason"], {"ADDRESS_ISSUE": 2})
        self.assertEqual(samples["Gold action"], {"redirect": 1})
        self.assertTrue(all(c.total() == 2 for c in events.values()))
        self.assertTrue(all(c.total() == 1 for c in samples.values()))
        self.assertEqual(pilot.percentage(1, 3), "33.33%")

    def test_missing_preferences(self):
        self.write(self.events, *(dict(self.event, customer=c) for c in
                   [{}, {"preferred_language": None}, {"preferred_language": " "}]))
        summary, events, _ = pilot.analyze(self.folder)
        self.assertEqual(summary["Missing preferred language"], 3)
        self.assertEqual(events["Preferred language"]["Missing"], 3)

    def test_duplicate_identifiers(self):
        self.write(self.events, self.event, self.event, dict(self.event, ndr_id="test-m"))
        summary, _, _ = pilot.analyze(self.folder)
        self.assertEqual(summary["Unique AWBs"], 1)
        self.assertEqual(summary["Unique NDR IDs"], 2)
        self.assertEqual(summary["Repeated AWBs"], 1)
        self.assertEqual(summary["Repeated NDR IDs"], 1)
        self.assertEqual(summary["Extra AWB occurrences"], 2)
        self.assertEqual(summary["Extra NDR ID occurrences"], 1)

    def test_empty_turns_independent_of_label(self):
        self.write(self.samples, self.sample, dict(self.sample, customer_turns=[]))
        summary, _, _ = pilot.analyze(self.folder)
        self.assertEqual(summary["No reply (empty customer turns)"], 1)

    def test_empty_files(self):
        report = pilot.render(*pilot.analyze(self.folder))
        self.assertEqual(pilot.percentage(0, 0), "0.00%")
        self.assertEqual(report.count("| Total | 0 | 0.00% |"), 7)

    def assert_safe_failure(self, expected):
        output = self.folder / "report.md"
        output.write_text("previous", encoding="utf-8")
        errors = io.StringIO()
        with patch.object(pilot, "REPORT", output), redirect_stderr(errors), \
                patch("sys.argv", ["analysis", "--data-dir", str(self.folder)]):
            self.assertEqual(pilot.main(), 1)
        self.assertIn(expected, errors.getvalue())
        self.assertNotIn("test-secret", errors.getvalue())
        self.assertEqual(output.read_text(encoding="utf-8"), "previous")

    def test_malformed_json(self):
        self.write(self.events, self.event)
        with self.events.open("a", encoding="utf-8") as lines:
            lines.write("{test-secret\n")
        self.assert_safe_failure("ndr_events.jsonl, line 2")

    def test_invalid_turns(self):
        self.write(self.samples, dict(self.sample, customer_turns="test-secret"))
        self.assert_safe_failure("sample_conversations.jsonl, line 1")

    def test_missing_file(self):
        self.samples.unlink()
        self.assert_safe_failure("JSONL")

    def test_only_reviewed_labels_reach_output(self):
        self.write(self.events, self.event, dict(self.event, brand="test-secret", attempt_no=123456))
        self.write(self.samples, self.sample)
        report = pilot.render(*pilot.analyze(self.folder))
        self.assertIn("Other (unreviewed)", report)
        self.assertNotIn("123456", report)
        self.assertNotIn("test-", report)

    def test_configuration_precedence(self):
        (self.folder / ".env").write_text('PILOT_DATA_DIR="local pack"\n', encoding="utf-8")
        with patch.object(pilot, "ROOT", self.folder), patch.dict(pilot.os.environ, clear=True):
            self.assertEqual(pilot.data_dir(), Path("local pack"))
            pilot.os.environ["PILOT_DATA_DIR"] = "process"
            self.assertEqual(pilot.data_dir(), Path("process"))
            self.assertEqual(pilot.data_dir(Path("override")), Path("override"))


if __name__ == "__main__":
    unittest.main()
