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

from asset_provenance_guard import (
    calculate_sha256,
    evaluate_asset_provenance,
    load_asset_ledger,
    save_asset_ledger,
)


class AssetProvenanceGuardTests(unittest.TestCase):
    def test_calculate_sha256(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"test data 123")
            f_path = Path(f.name)
        try:
            sha = calculate_sha256(f_path)
            self.assertEqual(len(sha), 64)
            self.assertEqual(sha, "cfd1939e8cb0b3a3670c73642debb427d00ea1397da81b689a16e94da0cc90bc")
        finally:
            f_path.unlink()

    def test_clean_asset_and_ledger_passes(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            asset_file = asset_dir / "model.gltf"
            asset_file.write_bytes(b'{"asset": {"version": "2.0"}}')
            sha = calculate_sha256(asset_file)

            ledger_file = Path(tmp_dir) / "asset-ledger.jsonl"
            ledger_file.write_text(json.dumps({
                "path": "model.gltf",
                "sha256": sha,
                "source_url": "https://polyhaven.com/a/sample",
                "license": "CC0",
                "attribution": "Poly Haven"
            }) + "\n", encoding="utf-8")

            report = evaluate_asset_provenance(asset_dir, ledger_file)
            self.assertEqual(report["verdict"], "PROCEED")
            self.assertEqual(report["verified_clean_assets_count"], 1)
            self.assertEqual(report["unverified_assets_count"], 0)

    def test_missing_provenance_record_rejects(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            asset_file = asset_dir / "untracked.png"
            asset_file.write_bytes(b"\x89PNG\r\n\x1a\n")

            ledger_file = Path(tmp_dir) / "empty-ledger.jsonl"
            ledger_file.write_text("", encoding="utf-8")

            report = evaluate_asset_provenance(asset_dir, ledger_file)
            self.assertEqual(report["verdict"], "REJECT")
            self.assertTrue(any(f["class"] == "MISSING_PROVENANCE_RECORD" for f in report["findings"]))

    def test_unapproved_license_rejects(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            asset_file = asset_dir / "pirated.mp3"
            asset_file.write_bytes(b"ID3\x03\x00\x00\x00")
            sha = calculate_sha256(asset_file)

            ledger_file = Path(tmp_dir) / "asset-ledger.jsonl"
            ledger_file.write_text(json.dumps({
                "path": "pirated.mp3",
                "sha256": sha,
                "source_url": "https://unknown.site/audio.mp3",
                "license": "ALL_RIGHTS_RESERVED",
                "attribution": "Commercial Artist"
            }) + "\n", encoding="utf-8")

            report = evaluate_asset_provenance(asset_dir, ledger_file)
            self.assertEqual(report["verdict"], "REJECT")
            self.assertTrue(any(f["class"] == "UNAPPROVED_LICENSE" for f in report["findings"]))

    def test_sha256_hash_mismatch_rejects(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            asset_file = asset_dir / "tampered.svg"
            asset_file.write_bytes(b"<svg></svg>")

            ledger_file = Path(tmp_dir) / "asset-ledger.jsonl"
            ledger_file.write_text(json.dumps({
                "path": "tampered.svg",
                "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
                "source_url": "https://iconify.design",
                "license": "MIT",
                "attribution": "Iconify"
            }) + "\n", encoding="utf-8")

            report = evaluate_asset_provenance(asset_dir, ledger_file)
            self.assertEqual(report["verdict"], "REJECT")
            self.assertTrue(any(f["class"] == "HASH_MISMATCH" for f in report["findings"]))

    def test_json_ledger_round_trip_single_and_multiple_entries(self):
        entries = [
            {"path": "a.png", "sha256": "a" * 64, "license": "CC0"},
            {"path": "b.png", "sha256": "b" * 64, "license": "MIT"},
        ]
        with tempfile.TemporaryDirectory() as tmp_dir:
            ledger_file = Path(tmp_dir) / "ledger.json"
            save_asset_ledger(ledger_file, {e["path"]: e for e in entries[:1]})
            self.assertEqual(load_asset_ledger(ledger_file), {"a.png": entries[0]})

            save_asset_ledger(ledger_file, {e["path"]: e for e in entries})
            raw = json.loads(ledger_file.read_text(encoding="utf-8"))
            self.assertIsInstance(raw, dict)
            self.assertEqual(load_asset_ledger(ledger_file), {e["path"]: e for e in entries})

    def test_jsonl_ledger_round_trip_unchanged(self):
        entries = [
            {"path": "a.png", "sha256": "a" * 64, "license": "CC0"},
            {"path": "b.png", "sha256": "b" * 64, "license": "MIT"},
        ]
        with tempfile.TemporaryDirectory() as tmp_dir:
            ledger_file = Path(tmp_dir) / "ledger.jsonl"
            save_asset_ledger(ledger_file, {e["path"]: e for e in entries})
            lines = ledger_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual([json.loads(line) for line in lines], entries)
            self.assertEqual(load_asset_ledger(ledger_file), {e["path"]: e for e in entries})

    def test_record_missing_preserves_existing_json_records(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            asset_a = asset_dir / "a.png"
            asset_a.write_bytes(b"\x89PNG\r\n\x1a\nalpha")
            asset_b = asset_dir / "b.png"
            asset_b.write_bytes(b"\x89PNG\r\n\x1a\nbeta")
            existing = {
                "path": "a.png",
                "sha256": calculate_sha256(asset_a),
                "source_url": "https://polyhaven.com/a/alpha",
                "license": "CC0",
                "attribution": "Poly Haven",
            }
            ledger_file = Path(tmp_dir) / "ledger.json"
            ledger_file.write_text(json.dumps({"assets": [existing]}), encoding="utf-8")

            report = evaluate_asset_provenance(asset_dir, ledger_file, record_missing=True)
            self.assertEqual(report["verdict"], "PROCEED")
            self.assertEqual(report["scanned_assets_count"], 2)
            self.assertEqual(report["verified_clean_assets_count"], 2)
            self.assertEqual(report["unverified_assets_count"], 0)
            self.assertEqual(report["newly_recorded_assets_count"], 1)

            json.loads(ledger_file.read_text(encoding="utf-8"))
            reloaded = load_asset_ledger(ledger_file)
            self.assertEqual(reloaded["a.png"], existing)
            self.assertEqual(reloaded["b.png"]["license"], "Hand-Authored")

            followup = evaluate_asset_provenance(asset_dir, ledger_file)
            self.assertEqual(followup["verdict"], "PROCEED")
            self.assertEqual(followup["verified_clean_assets_count"], 2)
            self.assertEqual(followup["unverified_assets_count"], 0)
            self.assertEqual(followup["newly_recorded_assets_count"], 0)

    def test_record_missing_jsonl_and_mixed_asset_counters(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            asset_ok = asset_dir / "ok.png"
            asset_ok.write_bytes(b"\x89PNG\r\n\x1a\nok")
            asset_new = asset_dir / "new.png"
            asset_new.write_bytes(b"\x89PNG\r\n\x1a\nnew")
            asset_bad = asset_dir / "bad.png"
            asset_bad.write_bytes(b"\x89PNG\r\n\x1a\nbad")

            jsonl_ledger = Path(tmp_dir) / "empty.jsonl"
            jsonl_ledger.write_text("", encoding="utf-8")
            single_dir = Path(tmp_dir) / "single"
            single_dir.mkdir()
            (single_dir / "only.png").write_bytes(b"\x89PNG\r\n\x1a\nonly")

            initial = evaluate_asset_provenance(single_dir, jsonl_ledger, record_missing=True)
            self.assertEqual(initial["verdict"], "PROCEED")
            self.assertEqual(initial["scanned_assets_count"], 1)
            self.assertEqual(initial["verified_clean_assets_count"], 1)
            self.assertEqual(initial["unverified_assets_count"], 0)
            self.assertEqual(initial["newly_recorded_assets_count"], 1)

            followup = evaluate_asset_provenance(single_dir, jsonl_ledger)
            self.assertEqual(followup["verdict"], "PROCEED")
            self.assertEqual(followup["scanned_assets_count"], 1)
            self.assertEqual(followup["verified_clean_assets_count"], 1)
            self.assertEqual(followup["unverified_assets_count"], 0)
            self.assertEqual(followup["newly_recorded_assets_count"], 0)

            mixed_ledger = Path(tmp_dir) / "mixed.jsonl"
            mixed_entries = [
                {
                    "path": "ok.png",
                    "sha256": calculate_sha256(asset_ok),
                    "source_url": "https://polyhaven.com/a/ok",
                    "license": "CC0",
                    "attribution": "Poly Haven",
                },
                {
                    "path": "bad.png",
                    "sha256": "0" * 64,
                    "source_url": "https://polyhaven.com/a/bad",
                    "license": "CC0",
                    "attribution": "Poly Haven",
                },
            ]
            mixed_ledger.write_text(
                "\n".join(json.dumps(entry) for entry in mixed_entries) + "\n",
                encoding="utf-8",
            )

            mixed = evaluate_asset_provenance(asset_dir, mixed_ledger, record_missing=True)
            self.assertEqual(mixed["verdict"], "REJECT")
            self.assertEqual(mixed["scanned_assets_count"], 3)
            self.assertEqual(mixed["verified_clean_assets_count"], 2)
            self.assertEqual(mixed["unverified_assets_count"], 1)
            self.assertEqual(mixed["newly_recorded_assets_count"], 1)
            self.assertEqual(load_asset_ledger(mixed_ledger)["new.png"]["license"], "Hand-Authored")

    def test_malformed_json_ledger_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            (asset_dir / "a.png").write_bytes(b"\x89PNG\r\n\x1a\nalpha")
            ledger_file = Path(tmp_dir) / "ledger.json"
            ledger_file.write_text('{"assets": [', encoding="utf-8")

            with self.assertRaises(ValueError):
                evaluate_asset_provenance(asset_dir, ledger_file, record_missing=True)
            self.assertEqual(ledger_file.read_text(encoding="utf-8"), '{"assets": [')

    def test_malformed_jsonl_ledger_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            (asset_dir / "a.png").write_bytes(b"\x89PNG\r\n\x1a\nalpha")
            ledger_file = Path(tmp_dir) / "ledger.jsonl"
            ledger_file.write_text('{"path": "a.png"\n', encoding="utf-8")

            with self.assertRaises(ValueError):
                evaluate_asset_provenance(asset_dir, ledger_file, record_missing=True)
            self.assertEqual(ledger_file.read_text(encoding="utf-8"), '{"path": "a.png"\n')

    def test_cli_malformed_ledger_record_missing_errors(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            asset_dir = Path(tmp_dir) / "assets"
            asset_dir.mkdir()
            (asset_dir / "a.png").write_bytes(b"\x89PNG\r\n\x1a\nalpha")
            ledger_file = Path(tmp_dir) / "ledger.json"
            ledger_file.write_text("not json", encoding="utf-8")

            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / "asset_provenance_guard.py"),
                "--scan", str(asset_dir),
                "--ledger", str(ledger_file),
                "--record-missing",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 1)
            self.assertIn("malformed", res.stderr)
            self.assertEqual(ledger_file.read_text(encoding="utf-8"), "not json")

    def test_cli_selftest(self):
        cmd = [sys.executable, str(SCRIPTS_DIR / "asset_provenance_guard.py"), "--selftest"]
        res = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertIn("PASS", res.stdout)


if __name__ == "__main__":
    unittest.main()
