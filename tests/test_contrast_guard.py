#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Mamdouh Aboammar <mamdouhfces1997@gmail.com> and contributors

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# Add scripts directory to sys.path
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from contrast_guard import (
    calculate_contrast_ratio,
    evaluate_contrast,
    parse_color,
    relative_luminance,
    run_selftest,
    scan_file_for_contrast,
)


class ContrastGuardTests(unittest.TestCase):
    def test_parse_color_hex_and_named(self):
        self.assertEqual(parse_color("#FFFFFF"), (255, 255, 255))
        self.assertEqual(parse_color("FFF"), (255, 255, 255))
        self.assertEqual(parse_color("black"), (0, 0, 0))
        self.assertEqual(parse_color("slate-900"), (15, 23, 42))

    def test_parse_color_new_tailwind_shades(self):
        self.assertEqual(parse_color("slate-950"), (2, 6, 23))
        self.assertEqual(parse_color("slate-600"), (71, 85, 105))
        self.assertEqual(parse_color("slate-400"), (148, 163, 184))
        self.assertEqual(parse_color("gray-950"), (3, 7, 18))
        self.assertEqual(parse_color("gray-800"), (31, 41, 55))
        self.assertEqual(parse_color("gray-50"), (249, 250, 251))
        self.assertEqual(parse_color("zinc-950"), (9, 9, 11))
        self.assertEqual(parse_color("zinc-700"), (63, 63, 70))
        self.assertEqual(parse_color("zinc-50"), (250, 250, 250))

    def test_evaluate_contrast_with_tailwind_neutral_shades(self):
        res = evaluate_contrast("slate-950", "#FFFFFF")
        self.assertEqual(res["overall_status"], "PASS")
        self.assertGreater(res["ratio"], 15.0)

        res_fail = evaluate_contrast("gray-50", "#FFFFFF")
        self.assertEqual(res_fail["overall_status"], "FAIL")
        self.assertLess(res_fail["ratio"], 1.5)

    def test_parse_color_invalid(self):
        with self.assertRaises(ValueError):
            parse_color("not-a-color")
        with self.assertRaises(ValueError):
            parse_color("#12345")

    def test_relative_luminance_extremes(self):
        self.assertAlmostEqual(relative_luminance((0, 0, 0)), 0.0, places=4)
        self.assertAlmostEqual(relative_luminance((255, 255, 255)), 1.0, places=4)

    def test_contrast_ratio_black_white(self):
        ratio = calculate_contrast_ratio((0, 0, 0), (255, 255, 255))
        self.assertAlmostEqual(ratio, 21.0, places=2)

    def test_evaluate_contrast_pass_and_fail(self):
        pass_res = evaluate_contrast("#FFFFFF", "#1E293B")
        self.assertTrue(pass_res["wcag_aa_normal"])
        self.assertEqual(pass_res["overall_status"], "PASS")

        fail_res = evaluate_contrast("#555555", "#000000")
        self.assertFalse(fail_res["wcag_aa_normal"])
        self.assertFalse(fail_res["wcag_aa_large"])
        self.assertEqual(fail_res["overall_status"], "FAIL")

        large_only = evaluate_contrast("#777777", "#FFFFFF")
        self.assertFalse(large_only["wcag_aa_normal"])
        self.assertTrue(large_only["wcag_aa_large"])
        self.assertEqual(large_only["overall_status"], "PASS_LARGE_ONLY")

    def test_evaluate_contrast_thresholds_use_unrounded_ratio(self):
        # #775cf8 on white computes to ~4.496: displays as 4.5 but is below the AA threshold
        below = evaluate_contrast("#775CF8", "#FFFFFF")
        self.assertEqual(below["ratio"], 4.5)
        self.assertFalse(below["wcag_aa_normal"])
        self.assertFalse(below["wcag_aaa_large"])
        self.assertTrue(below["wcag_aa_large"])
        self.assertEqual(below["overall_status"], "PASS_LARGE_ONLY")

        # #775afd on white computes to ~4.501: same displayed 4.5, genuinely above the threshold
        above = evaluate_contrast("#775AFD", "#FFFFFF")
        self.assertEqual(above["ratio"], 4.5)
        self.assertTrue(above["wcag_aa_normal"])
        self.assertTrue(above["wcag_aaa_large"])
        self.assertEqual(above["overall_status"], "PASS")

    def test_cli_below_threshold_pair_exits_1(self):
        script = str(SCRIPTS_DIR / "contrast_guard.py")
        res = subprocess.run([sys.executable, script, "#775CF8", "#FFFFFF", "--json"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        self.assertIn('"wcag_aa_normal": false', res.stdout)

    def test_selftest_passes(self):
        self.assertTrue(run_selftest())

    def test_cli_invocation(self):
        script = str(SCRIPTS_DIR / "contrast_guard.py")
        # Direct CLI execution
        res = subprocess.run([sys.executable, script, "#FFFFFF", "#1E293B", "--json"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertIn('"overall_status": "PASS"', res.stdout)

        # Selftest CLI execution
        res_selftest = subprocess.run([sys.executable, script, "--selftest"], capture_output=True, text=True)
        self.assertEqual(res_selftest.returncode, 0)

    def test_scan_missing_path_is_input_error(self):
        script = str(SCRIPTS_DIR / "contrast_guard.py")
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "does-not-exist")

            res_text = subprocess.run([sys.executable, script, "--scan", missing], capture_output=True, text=True)
            self.assertEqual(res_text.returncode, 2)
            self.assertIn(missing, res_text.stderr)

            res_json = subprocess.run([sys.executable, script, "--scan", missing, "--json"], capture_output=True, text=True)
            self.assertEqual(res_json.returncode, 2)
            payload = json.loads(res_json.stdout)
            self.assertIn(missing, payload["error"])

    def test_scan_existing_file_and_empty_directory_still_scan(self):
        script = str(SCRIPTS_DIR / "contrast_guard.py")
        with tempfile.TemporaryDirectory() as tmp:
            res_dir = subprocess.run([sys.executable, script, "--scan", tmp, "--json"], capture_output=True, text=True)
            self.assertEqual(res_dir.returncode, 0)
            self.assertEqual(json.loads(res_dir.stdout), {"findings": [], "total": 0})

            css = Path(tmp) / "ok.css"
            css.write_text(".a { color: #000; }\n", encoding="utf-8")
            res_file = subprocess.run([sys.executable, script, "--scan", str(css), "--json"], capture_output=True, text=True)
            self.assertEqual(res_file.returncode, 0)
            self.assertEqual(json.loads(res_file.stdout)["total"], 0)


class CssLiteralPairScanTests(unittest.TestCase):
    def _scan(self, css: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "styles.css"
            path.write_text(css, encoding="utf-8")
            return scan_file_for_contrast(str(path))

    def test_white_on_white_literal_css_reported(self):
        findings = self._scan("p { color: #fff; background-color: #fff; }")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["ratio"], 1.0)
        self.assertEqual(findings[0]["fg"], "#fff")
        self.assertEqual(findings[0]["bg"], "#fff")
        self.assertEqual(findings[0]["line"], 1)

    def test_black_on_white_literal_css_clean(self):
        self.assertEqual(self._scan("p { color: #000; background-color: #fff; }"), [])

    def test_multiline_rule_detected(self):
        css = "p {\n  color: #ffffff;\n  background-color: #ffffff;\n}\n"
        findings = self._scan(css)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["line"], 2)

    def test_declarations_in_different_rules_not_paired(self):
        css = "p { color: #fff; }\na { background-color: #fff; }"
        self.assertEqual(self._scan(css), [])

    def test_background_shorthand_literal_detected(self):
        findings = self._scan("p { color: white; background: white; }")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["ratio"], 1.0)

    def test_color_without_background_not_paired(self):
        self.assertEqual(self._scan("p { color: #fff; }"), [])


if __name__ == "__main__":
    unittest.main()
