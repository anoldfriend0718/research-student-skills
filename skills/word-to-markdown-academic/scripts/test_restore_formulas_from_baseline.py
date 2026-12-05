#!/usr/bin/env python3
"""Exercise baseline formula restoration through its CLI."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("restore_formulas_from_baseline.py")


def display(tag: str) -> str:
    return f"$$\nx={tag}\\tag{{{tag}}}\n$$\n"


class RestoreFormulasTests(unittest.TestCase):
    def run_restore(self, fresh_text: str, baseline_text: str, *options: str):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fresh = root / "fresh.md"
            baseline = root / "baseline.md"
            output = root / "output.md"
            report = root / "report.json"
            fresh.write_text(fresh_text, encoding="utf-8")
            baseline.write_text(baseline_text, encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable, "-B", str(SCRIPT),
                    "--fresh", str(fresh), "--baseline", str(baseline),
                    "-o", str(output), "--json-report", str(report), *options,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            restored = output.read_text(encoding="utf-8") if output.exists() else None
            summary = json.loads(report.read_text(encoding="utf-8")) if report.exists() else None
            return result, restored, summary

    def test_matching_candidates_restore_equations_in_place(self):
        fresh = "Before.\n\n![eq](eq1.png) (1)\n\nBetween.\n\n![eq](eq2.png) (2)\n"
        baseline = display("1") + "\n" + display("2")
        result, restored, summary = self.run_restore(fresh, baseline)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(restored, "Before.\n\n" + display("1") + "\nBetween.\n\n" + display("2"))
        self.assertTrue(summary["tag_sequence_match"])
        self.assertEqual(summary["restored_equations"], 2)

    def test_reordered_output_tags_are_detected_at_equal_count(self):
        baseline = display("1") + "\n" + display("2")
        fresh = display("2") + "\n![restore](eq1.png) (1)\n"
        result, restored, summary = self.run_restore(fresh, baseline, "--allow-unmatched")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(restored, display("2") + "\n" + display("1"))
        self.assertEqual(summary["restored_equations"], 1)
        self.assertIn("tag_sequence_match=false", result.stdout)
        self.assertFalse(summary["tag_sequence_match"])
        self.assertEqual(summary["tag_sequence_differences"], [
            {"position": 1, "baseline": "1", "output": "2"},
            {"position": 2, "baseline": "2", "output": "1"},
        ])

    def test_mismatch_keeps_all_surplus_placeholder_lines(self):
        extra = '![keep](eq2%20copy.png) (2)\n\n<img src="eq3.png" alt="keep"> (3)  \n'
        fresh = "![replace](eq1.png) (1)\n\n" + extra
        result, restored, summary = self.run_restore(fresh, display("1"), "--allow-unmatched")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(restored, display("1") + "\n" + extra)
        self.assertIn("preserved_unmatched_placeholders=2", result.stdout)
        self.assertEqual(summary["preserved_unmatched_placeholders"], 2)
        self.assertEqual(summary["preserved_placeholder_source_lines"], [3, 5])
        self.assertEqual(summary["removed_extra_candidates"], 0)

    def test_missing_candidates_do_not_stack_equations(self):
        fresh = "![replace](eq1.png) (1)\n\nAfter.\n"
        baseline = display("1") + "\n" + display("2")
        result, restored, summary = self.run_restore(fresh, baseline, "--allow-unmatched")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(restored, display("1") + "\nAfter.\n")
        self.assertEqual(summary["unplaced_baseline_equations"], 1)
        self.assertEqual(summary["tag_sequence_differences"], [
            {"position": 2, "baseline": "2", "output": None},
        ])

    def test_strict_count_mismatch_does_not_write(self):
        result, restored, summary = self.run_restore("", display("1"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("candidate/equation count mismatch", result.stderr)
        self.assertIsNone(restored)
        self.assertIsNone(summary)


if __name__ == "__main__":
    unittest.main()
