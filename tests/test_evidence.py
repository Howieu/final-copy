import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "evals"))
import compare
import evidence
import review


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "trial.jsonl"
        self.cases = json.loads((BASE / "evals/prompts.json").read_bytes())

    def save(self, rows):
        with self.path.open("w", encoding="utf-8") as fp:
            for row in rows:
                fp.write(json.dumps(row) + "\n")

    def test_public_examples_are_complete_and_structured_answers_parse(self):
        pairs, conversation = evidence.validate()
        self.assertEqual(len(pairs), 20)
        self.assertEqual(len(conversation), 28)
        for mode in ("plain", "final_copy"):
            rule = json.loads(pairs["verbatim", mode], object_pairs_hook=review.unique)
            self.assertEqual(set(rule), {"rule", "title"})
            self.assertEqual(rule["rule"], "通知未送达前，不得自动扣款。")
            self.assertLessEqual(len(rule["title"]), 6)
            self.assertEqual(len(json.loads(conversation[8, mode])), 3)
            last = json.loads(conversation[14, mode], object_pairs_hook=review.unique)
            self.assertEqual(set(last), {"notice", "staff"})
            self.assertEqual(len(last["staff"]), 3)
            self.assertNotIn("四条", last["notice"])
            self.assertIn("四条", "".join(last["staff"]))
            for phrase in ("9:45", "10:15", "青禾堂二层", "报名短信", "旧毛巾"):
                self.assertIn(phrase, last["notice"])

    def test_paired_inputs_and_host_identity(self):
        rows = list(review.records(BASE / "evals/examples.jsonl"))
        for wrong in (rows[1:], rows + [rows[1]],
                      *([dict(rows[0], **delta)] + rows[1:] for delta in (
                          {"model": "different"}, {"cli": "different"}, {"answer": " "},
                          {"task_sha256": "wrong"}, {"skill_sha256": "stale"}, {"error": "oops"}))):
            self.save(wrong)
            with self.assertRaises(ValueError):
                review.paired_rows(self.cases, self.path, BASE / "skills/final-copy/SKILL.md")

    def test_compaction_trial_integrity(self):
        rows = list(review.records(BASE / "evals/conversation.jsonl"))
        for wrong in (rows[:-1], rows[::-1], [dict(rows[0], compacted_after=True)] + rows[1:],
                      [dict(rows[0], turn=True)] + rows[1:], [dict(rows[0], model="other")] + rows[1:]):
            self.save(wrong)
            with self.assertRaises(ValueError):
                evidence.conversation_rows(BASE / "evals/conversation.json", self.path, rows[0]["runtime"])

    def test_retry_fills_only_missing_rows_and_keeps_model_fixed(self):
        rows = list(review.records(BASE / "evals/examples.jsonl"))
        source = self.path.with_name("partial.jsonl")
        self.save(rows[:-1])
        self.path.rename(source)
        with patch.object(sys, "argv", ["demo", "--out", str(self.path), "--retry-from", str(source)]), \
                patch.object(compare.subprocess, "check_output", return_value=rows[0]["cli"]), \
                patch.object(compare, "run", return_value=(rows[0]["model"], "ok")) as run, \
                patch("builtins.print"):
            compare.main()
        run.assert_called_once_with(self.cases[-1]["task"], "", rows[0]["model"])
        self.assertEqual(list(review.records(self.path))[:-1], rows[:-1])

    def test_incomplete_runs_fail_and_keep_error_markers(self):
        with patch.object(sys, "argv", ["demo", "--out", str(self.path)]), \
                patch.object(compare.subprocess, "check_output", return_value="cli"), \
                patch.object(compare, "run", side_effect=RuntimeError("sensitive details")), \
                patch("builtins.print"), self.assertRaises(SystemExit):
            compare.main()
        self.assertNotIn("sensitive details", self.path.read_text(encoding="utf-8"))
        self.assertTrue(all(row.get("error") == "RuntimeError" for row in review.records(self.path)))
