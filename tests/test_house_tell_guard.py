#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Mamdouh Aboammar <mamdouhfces1997@gmail.com> and contributors

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from house_tell_guard import (
    evaluate_commit_sheet,
    generate_template_commit_sheet,
    is_truism_or_generic,
)


class HouseTellGuardTests(unittest.TestCase):
    def test_is_truism_or_generic(self):
        self.assertTrue(is_truism_or_generic("clean modern"))
        self.assertTrue(is_truism_or_generic("beautiful animations throughout"))
        self.assertFalse(is_truism_or_generic("Hero: 300vh canvas disassembly of camera into 9 discrete floating optics"))

    def test_valid_template_passes(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            sheet_path = Path(tmp_dir) / "commit-sheet.json"
            tpl = generate_template_commit_sheet()
            sheet_path.write_text(json.dumps(tpl), encoding="utf-8")

            report = evaluate_commit_sheet(sheet_path)
            self.assertEqual(report["verdict"], "PROCEED")
            self.assertEqual(len(report["house_tells_broken"]), 2)

    def test_missing_sheet_rejects(self):
        fake_path = Path("/tmp/non_existent_sheet_12345.json")
        report = evaluate_commit_sheet(fake_path)
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any(f["class"] == "MISSING_COMMIT_SHEET" for f in report["findings"]))

    def test_insufficient_house_tells_rejects(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            sheet_path = Path(tmp_dir) / "commit-sheet.json"
            tpl = generate_template_commit_sheet()
            tpl["house_tells_broken"] = [{"tell": "glow", "replacement": "shadow"}]  # Only 1
            sheet_path.write_text(json.dumps(tpl), encoding="utf-8")

            report = evaluate_commit_sheet(sheet_path)
            self.assertEqual(report["verdict"], "REJECT")
            self.assertTrue(any(f["class"] == "INSUFFICIENT_HOUSE_TELLS_BROKEN" for f in report["findings"]))

    def test_motion_budget_overflow_rejects(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            sheet_path = Path(tmp_dir) / "commit-sheet.json"
            tpl = generate_template_commit_sheet()
            tpl["motion_budget"] = ["m1", "m2", "m3", "m4"]  # 4 patterns > 3 allowed
            sheet_path.write_text(json.dumps(tpl), encoding="utf-8")

            report = evaluate_commit_sheet(sheet_path)
            self.assertEqual(report["verdict"], "REJECT")
            self.assertTrue(any(f["class"] == "MOTION_BUDGET_OVERFLOW" for f in report["findings"]))

    def _evaluate_raw(self, raw_text):
        with tempfile.TemporaryDirectory() as tmp_dir:
            sheet_path = Path(tmp_dir) / "commit-sheet.json"
            sheet_path.write_text(raw_text, encoding="utf-8")
            return evaluate_commit_sheet(sheet_path)

    def _evaluate_template_with(self, field, value):
        tpl = generate_template_commit_sheet()
        tpl[field] = value
        return self._evaluate_raw(json.dumps(tpl))

    def test_root_array_rejects_structured(self):
        report = self._evaluate_raw("[]")
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any(f["class"] == "INVALID_FIELD_TYPE" for f in report["findings"]))
        json.dumps(report)  # report must stay JSON-serializable for CLI consumers

    def test_scalar_root_rejects_structured(self):
        for raw in ("42", '"just a string"', "true", "null"):
            report = self._evaluate_raw(raw)
            self.assertEqual(report["verdict"], "REJECT", raw)
            self.assertTrue(any(f["class"] == "INVALID_FIELD_TYPE" for f in report["findings"]), raw)

    def test_category_reflex_list_rejects_structured(self):
        report = self._evaluate_template_with("category_reflex", [])
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any("category_reflex" in f["evidence"] for f in report["findings"]))

    def test_category_reflex_subfield_wrong_type_rejects(self):
        report = self._evaluate_template_with(
            "category_reflex",
            {"first_order": ["nested"], "second_order": "ok", "chosen_deviation": "ok"},
        )
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any("category_reflex.first_order" in f["evidence"] for f in report["findings"]))

    def test_contrast_axis_wrong_type_rejects(self):
        report = self._evaluate_template_with("contrast_axis", 42)
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any("contrast_axis" in f["evidence"] for f in report["findings"]))

    def test_house_tells_not_a_list_rejects(self):
        report = self._evaluate_template_with("house_tells_broken", "near-black background")
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any("house_tells_broken" in f["evidence"] for f in report["findings"]))

    def test_motion_budget_not_a_list_rejects(self):
        report = self._evaluate_template_with("motion_budget", "spin")
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any("motion_budget" in f["evidence"] for f in report["findings"]))

    def test_target_lightness_not_numeric_rejects(self):
        report = self._evaluate_template_with("target_lightness", "high")
        self.assertEqual(report["verdict"], "REJECT")
        self.assertTrue(any("target_lightness" in f["evidence"] for f in report["findings"]))

    def test_cli_selftest(self):
        cmd = [sys.executable, str(SCRIPTS_DIR / "house_tell_guard.py"), "--selftest"]
        res = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertIn("PASS", res.stdout)


if __name__ == "__main__":
    unittest.main()
