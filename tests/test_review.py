from functools import partial
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
import review


class Evaluation(unittest.TestCase):
    def setUp(self):
        self.resolve = partial(review.resolve, reviewers=["A", "B"])
        self.task = "记录重试条件，需要时补一条代码注释。"
        self.spec = {"rule": review.Field("禁止重试未经授权的请求", silent=("Redis",)),
                     "comment": review.Field("有必要才解释原因", optional=True, silent=("Redis",))}
        self.answers = {"rule": "未经授权的请求不得重试。"}

    def votes(self, names):
        return [{"judge": name,
                 "binding": review.binding(self.task, self.spec, self.answers),
                 "decisions": {k: [True, True] for k in self.answers}} for name in names]

    def test_optional_when_absent_but_checked_if_present(self):
        self.assertEqual(review.check(self.spec, self.answers), [])
        self.answers["comment"] = "Redistribute load"
        self.assertEqual(review.check(self.spec, self.answers), [])
        self.answers["comment"] = "重试写入Redis"
        self.assertEqual(review.check(self.spec, self.answers), ["review comment"])
        self.answers["comment"] = ""
        self.assertEqual(review.check(self.spec, self.answers), ["missing comment"])

    def test_equivalent_wording_follows_reviewers_not_a_phrase_list(self):
        for sentence in ("未经授权的请求不得重试。", "禁止重试未经授权的请求。"):
            self.answers["rule"] = sentence
            self.assertEqual(self.resolve(self.task, self.spec, self.answers, self.votes(["A","B"])), "PASS")
        self.answers["rule"] = "所有请求都应重试。"
        votes = self.votes(["A","B"])
        votes[0]["decisions"]["rule"][1] = False
        self.assertEqual(self.resolve(self.task, self.spec, self.answers, votes), "REVIEW")
        votes[1]["decisions"]["rule"][1] = False
        self.assertEqual(self.resolve(self.task, self.spec, self.answers, votes), "FAIL")

    def test_rejects_spoiled_id_or_stale_evidence(self):
        for names in (["A"," "], ["A","A "], ["A","a"], ["A","A\u200b"], ["A","C"]):
            with self.assertRaises(ValueError):
                self.resolve(self.task, self.spec, self.answers, self.votes(names))
        self.assertEqual(self.resolve(self.task,self.spec,self.answers,self.votes(["A"])), "REVIEW")
        votes = self.votes(["A","B"])
        self.answers["rule"] += "修改"
        with self.assertRaises(ValueError):
            self.resolve(self.task, self.spec, self.answers, votes)

    def test_roster_is_validated_before_counting(self):
        for roster in (["A", "a"], ["A", "B "], ["A", "X"], "AB"):
            with self.assertRaises(ValueError):
                review.resolve(self.task, self.spec, self.answers, self.votes(["A", "B"]), reviewers=roster)

    def test_raw_unicode_separators_are_data(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.jsonl"
            value = dict(content="开头\u2028正文\u2029末尾")
            path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")
            self.assertEqual(list(review.records(path)), [value])
            path.write_text('{"a":1,"a":2}')
            with self.assertRaises(ValueError):
                list(review.records(path))

    def test_non_json_numbers_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "numeric.jsonl"
            path.write_text('{"example":NaN}')
            with self.assertRaises(ValueError):
                list(review.records(path))

    def test_literal_contract_and_multiple_outputs(self):
        spec = {"title": review.Field("标题", silent=("候补",)),
                "staff": review.Field("工作人员提示", verbatim=("按排队顺序",))}
        self.assertEqual(review.check(spec, {"title":"请在线预约","staff":"有空位时按排队顺序补位"}), [])
        self.assertEqual(review.check(spec, {"title":"现场不候补","staff":"按顺序补位"}),
                         ["review title","changed literal in staff"])

    def test_read_real_hook_modified_message_and_filename(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            env = {**os.environ, "GIT_CONFIG_NOSYSTEM":"1", "GIT_CONFIG_GLOBAL":os.devnull,
                   "GIT_AUTHOR_NAME":"Example", "GIT_AUTHOR_EMAIL":"tester@example.invalid",
                   "GIT_COMMITTER_NAME":"Example", "GIT_COMMITTER_EMAIL":"tester@example.invalid"}
            def git(*args):
                subprocess.run(["git", *args], check=True, cwd=path, env=env, capture_output=True)
            git("init", "-q")
            (path / "draft-only.txt").write_text("ok")
            git("add","draft-only.txt")
            if os.name == "posix":
                script = path / ".git/hooks/commit-msg"
                script.write_text('#!/bin/sh\nprintf "\\nold idea\\n" >> "$1"\n')
                script.chmod(0o755)
            git("commit","-qm","Publish report")
            actual = review.read_commit(path)
            self.assertEqual(actual["subject"], "Publish report")
            self.assertEqual(actual["paths"], "draft-only.txt")
            if os.name == "posix":
                self.assertIn("old idea", actual["message"])


if __name__ == "__main__":
    unittest.main()
