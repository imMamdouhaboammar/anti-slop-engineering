#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Mamdouh Aboammar <mamdouhfces1997@gmail.com> and contributors

"""
Unit Tests for Cognitive Bandwidth & Attention Economy Guard (scripts/attention_guard.py)
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# Add scripts directory to path
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import attention_guard  # noqa: E402


class AttentionGuardTests(unittest.TestCase):

    def test_explicit_empty_diff_does_not_audit_unchanged_readme(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            for args in (
                ("init", "-q", "-b", "main"),
                ("config", "user.name", "Attention Test"),
                ("config", "user.email", "attention-test@example.invalid"),
            ):
                subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
            (repo / "README.md").write_text("word " * 150 + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "initial readme"], cwd=repo, check=True)
            command = [sys.executable, str(SCRIPTS_DIR / "attention_guard.py"), "--json", "--fail-on-blocker"]

            diff = subprocess.run([*command, "--base", "HEAD"], cwd=repo, capture_output=True, text=True)
            self.assertEqual(diff.returncode, 0, diff.stdout)
            self.assertEqual(json.loads(diff.stdout)["findings"], [])

            for args in ([], ["--file", "README.md"]):
                with self.subTest(args=args):
                    readme = subprocess.run([*command, *args], cwd=repo, capture_output=True, text=True)
                    self.assertEqual(readme.returncode, 2, readme.stdout)
                    self.assertTrue(any(f["severity"] == "blocker" for f in json.loads(readme.stdout)["findings"]))

    def test_diff_audits_quoted_non_ascii_markdown_paths(self):
        for filename in ("café.md", "plain.md"):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as temp:
                repo = Path(temp)
                for args in (
                    ("init", "-q", "-b", "main"),
                    ("config", "user.name", "Attention Test"),
                    ("config", "user.email", "attention-test@example.invalid"),
                    ("config", "core.quotePath", "true"),
                ):
                    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
                doc = repo / filename
                doc.write_text("# Title\n\nShort intro.\n", encoding="utf-8")
                subprocess.run(["git", "add", "--", filename], cwd=repo, check=True)
                subprocess.run(["git", "commit", "-qm", "initial doc"], cwd=repo, check=True)

                doc.write_text("# Title\n\nShort intro.\n\n" + " ".join(["word"] * 110) + "\n", encoding="utf-8")
                command = [
                    sys.executable,
                    str(SCRIPTS_DIR / "attention_guard.py"),
                    "--base",
                    "HEAD",
                    "--json",
                    "--fail-on-blocker",
                ]
                proc = subprocess.run(command, cwd=repo, capture_output=True, text=True)
                self.assertEqual(proc.returncode, 2, proc.stdout)
                payload = json.loads(proc.stdout)
                self.assertEqual(payload["metrics"]["word_count"], 110)
                self.assertTrue(
                    any(f["rule"] == "RULE-01-MAX-WALL-WORDS" for f in payload["findings"]),
                    payload,
                )

    def test_scannability_metrics_clean(self):
        text = "**Result.** Deploy succeeded. All services active.\n\n→ Next: run smoke tests."
        m = attention_guard.calculate_scannability_metrics(text)
        self.assertEqual(m["words_to_emphasis"], 0)
        self.assertTrue(m["answer_first"])
        self.assertLessEqual(m["longest_wall_words"], 15)
        self.assertGreater(m["landing_per_100w"], 5.0)

    def test_scannability_flags_long_wall_of_text(self):
        # 85 words in one continuous paragraph without bold, anchors or headings
        wall = (
            "In modern software development when building microservices architectures teams often face "
            "multiple competing tradeoffs regarding operational reliability, observability pipelines, "
            "deployment frequencies, continuous integration workflows, container orchestration platforms, "
            "service mesh configurations, and database query optimization strategies across diverse distributed "
            "computing clusters and heterogeneous cloud environments where latency spikes and resource contention "
            "can create cascading outages and catastrophic cascading failure modes across interdependent upstream services "
            "leading to complete customer disruption and high MTTR."
        )
        record = attention_guard.audit_text(wall, max_wall_words=60)
        self.assertEqual(record["status"], 422)
        self.assertEqual(record["code"], "ERR_EXCESSIVE_WALL_OF_TEXT")
        self.assertTrue(any(f["category"] == "COGNITIVE-SCANNABILITY" for f in record["findings"]))

    def test_scannability_flags_time_to_point_delay(self):
        delayed = (
            "We have spent several hours investigating the distributed tracing logs from yesterday morning. "
            "There were several unexpected metrics in the queue worker pool, but after deeper analysis, "
            "**the root cause was connection exhaustion** in the Redis adapter."
        )
        record = attention_guard.audit_text(delayed, max_ttp=20)
        self.assertEqual(record["status"], 422)
        self.assertTrue(any(f["category"] == "COGNITIVE-TIME-TO-POINT" for f in record["findings"]))

    def test_deliverable_purity_flags_opener_wrapper(self):
        deliverable = "Here is the SQL migration for the users table:\n\nCREATE TABLE users (id UUID PRIMARY KEY);"
        pure, reasons = attention_guard.check_deliverable_purity(deliverable)
        self.assertFalse(pure)
        self.assertIn("opener-wrapper", reasons)

    def test_deliverable_purity_flags_closer_offer(self):
        deliverable = "git commit -m 'fix: race condition'\n\nHope this helps! Let me know if you need any adjustments!"
        pure, reasons = attention_guard.check_deliverable_purity(deliverable)
        self.assertFalse(pure)
        self.assertIn("closer-offer", reasons)

    def test_deliverable_purity_flags_lead_in_to_block(self):
        deliverable = "Here is the configuration:\n\n```json\n{\"active\": true}\n```"
        pure, reasons = attention_guard.check_deliverable_purity(deliverable)
        self.assertFalse(pure)
        self.assertTrue(any(r in ("opener-wrapper", "lead-in-to-block") for r in reasons))

    def test_blocking_placement_passes_clean_terminal(self):
        reply = (
            "Before I apply the migration, please review the plan.\n\n"
            "We will add 2 indexes to the orders table.\n\n"
            "Should I proceed with the schema migration?"
        )
        ok, meta = attention_guard.check_blocking_placement(reply)
        self.assertTrue(ok)
        self.assertTrue(meta["is_terminal"])
        self.assertTrue(meta["line_one_flagged"])

    def test_blocking_placement_waives_line_one_for_short_reply(self):
        # Short reply (< 40 words) does not require line 1 flag
        short_reply = "The test build passed.\n\nReady to push?"
        ok, meta = attention_guard.check_blocking_placement(short_reply)
        self.assertTrue(ok)
        self.assertTrue(meta["short_reply"])

    def test_blocking_placement_flags_buried_question(self):
        buried = (
            "Before I proceed, should I run the database reset now?\n\n"
            "Meanwhile, here are some notes on yesterday's benchmark results. "
            "Throughput increased by 15% across all endpoints, and p99 latency dropped "
            "from 120ms to 85ms on the authentication cluster. Everything is stable."
        )
        ok, meta = attention_guard.check_blocking_placement(buried)
        self.assertFalse(ok)
        self.assertFalse(meta["is_terminal"])

    def test_blocking_placement_allows_options_list_after_terminal_question(self):
        with_options = (
            "Confirm the destructive cleanup before I proceed.\n\n"
            "Are you ready to purge the expired test caches?\n"
            "- yes\n"
            "- no\n"
            "- cancel"
        )
        ok, meta = attention_guard.check_blocking_placement(with_options)
        self.assertTrue(ok)
        self.assertTrue(meta["is_terminal"])

    def test_blocking_placement_detects_imperative_ask(self):
        imperative = (
            "Confirm the branch merge before I push to production.\n\n"
            "All unit and integration tests are passing.\n\n"
            "Confirm before I proceed with the release."
        )
        ok, meta = attention_guard.check_blocking_placement(imperative)
        self.assertTrue(ok)
        self.assertTrue(meta["has_ask"])
        self.assertTrue(meta["is_terminal"])

    def test_blocking_placement_accepts_verdict_opener(self):
        verdict = (
            "No — do not deploy this commit.\n\n"
            "The memory leak in the connection pool has not been resolved.\n\n"
            "Should I roll back to v1.5.2?"
        )
        ok, meta = attention_guard.check_blocking_placement(verdict)
        self.assertTrue(ok)
        self.assertTrue(meta["line_one_flagged"])

    def test_working_memory_bounds_flags_list_over_5_items(self):
        long_list = (
            "**Tasks:**\n"
            "- Item 1\n"
            "- Item 2\n"
            "- Item 3\n"
            "- Item 4\n"
            "- Item 5\n"
            "- Item 6\n"
            "- Item 7\n"
        )
        max_len, violations = attention_guard.check_working_memory_bounds(long_list)
        self.assertEqual(max_len, 7)
        self.assertEqual(len(violations), 1)

    def test_working_memory_bounds_loose_lists_and_continuations(self):
        loose_six = "\n\n".join(f"- Item {i}" for i in range(1, 7))
        max_len, violations = attention_guard.check_working_memory_bounds(loose_six)
        self.assertEqual(max_len, 6)
        self.assertEqual(violations, [{"start_line": 1, "count": 6}])

        loose_audit = attention_guard.audit_text(loose_six)
        self.assertTrue(
            any(f["category"] == "COGNITIVE-WORKING-MEMORY" for f in loose_audit["findings"]),
            loose_audit,
        )

        loose_five = "\n\n".join(f"- Item {i}" for i in range(1, 6))
        max_len_five, violations_five = attention_guard.check_working_memory_bounds(loose_five)
        self.assertEqual(max_len_five, 5)
        self.assertEqual(violations_five, [])

        split_by_heading = (
            "- A1\n\n- A2\n\n- A3\n\n"
            "## Next section\n\n"
            "- B1\n\n- B2\n\n- B3\n"
        )
        max_len_split, violations_split = attention_guard.check_working_memory_bounds(split_by_heading)
        self.assertEqual(max_len_split, 3)
        self.assertEqual(violations_split, [])

        with_continuations = (
            "- Item 1\n"
            "  indented continuation\n\n"
            "  second paragraph of item 1\n\n"
            "- Item 2\n"
            "lazy continuation\n"
            "- Item 3\n"
            "- Item 4\n"
            "- Item 5\n"
            "- Item 6\n"
        )
        max_len_cont, violations_cont = attention_guard.check_working_memory_bounds(with_continuations)
        self.assertEqual(max_len_cont, 6)
        self.assertEqual(violations_cont, [{"start_line": 1, "count": 6}])

    def test_cli_invalid_base_fails_closed(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "attention_guard.py"), "--base", "NOPE_INVALID_REF", "--json"],
            cwd=str(SCRIPTS_DIR.parent),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("NOPE_INVALID_REF", proc.stdout + proc.stderr)

    def test_cli_base_matching_filename_succeeds(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir)
            for cmd in (
                ["git", "init", "-q", "-b", "main"],
                ["git", "config", "user.name", "Test Committer"],
                ["git", "config", "user.email", "test@example.com"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "main").write_text("binary placeholder\n", encoding="utf-8")
            (repo / "README.md").write_text("**Result.** Initial doc.\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-qm", "initial"], cwd=repo, check=True, capture_output=True)
            (repo / "README.md").write_text("**Result.** Updated doc.\n", encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "attention_guard.py"), "--base", "main", "--json"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            record = json.loads(proc.stdout)
            self.assertEqual(record["code"], "NO_ATTENTION_FINDINGS")

    def test_cli_help(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "attention_guard.py"), "--help"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("--check-deliverable", proc.stdout)
        self.assertIn("100% deliverable purity", proc.stdout)

    def test_cli_invocation_text_and_json(self):
        cmd = [
            sys.executable,
            str(SCRIPTS_DIR / "attention_guard.py"),
            "--text",
            "**Verdict.** Clean deploy.\n\nAll tests green.",
            "--json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], 200)
        self.assertEqual(data["code"], "NO_ATTENTION_FINDINGS")
        self.assertEqual(data["remediation"]["action"], "NO_ACTION_REQUIRED")

    def test_cli_fail_on_blocker_exit_code(self):
        # A buried ask triggers blocker finding and exit code 2
        cmd = [
            sys.executable,
            str(SCRIPTS_DIR / "attention_guard.py"),
            "--text",
            "Should we deploy now?\n\nHere are some extra notes about the server load and the weather.",
            "--fail-on-blocker",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
