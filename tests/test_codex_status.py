import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_codex as probe
from configure_hooks import make_group


@unittest.skipUnless(os.name == "posix", "POSIX host inspection")
class CodexStatus(unittest.TestCase):
    def setUp(self):
        self.runtime = ROOT / "skills/final-copy"
        self.scope = "codex-" + "1"*32
        self.skill = dict(name="final-copy", enabled=True, path=str(self.runtime / "SKILL.md"))
        self.skills = dict(skills=[self.skill])
        self.rows = []
        for event in probe.EVENTS:
            group = make_group(event, self.runtime, self.scope)
            self.rows.append(dict(eventName=event[0].lower()+event[1:], enabled=True,
                                  command=group["hooks"][0]["command"], handlerType="command",
                                  matcher=group.get("matcher"), trustStatus="trusted"))
        self.hooks = dict(hooks=self.rows)

    def read(self):
        return probe.inspect(self.skills, self.hooks)

    def report(self):
        with patch.object(probe, "inventory", return_value=(self.skills, self.hooks)), \
                contextlib.redirect_stdout(io.StringIO()) as stream:
            code = probe.main()
        return code, stream.getvalue()

    def test_registered_and_approved_is_distinct_from_unreviewed(self):
        self.assertEqual(self.report()[0], 0)
        self.rows[0]["trustStatus"] = "untrusted"
        self.rows[1]["trustStatus"] = "modified"
        code, message = self.report()
        self.assertEqual(code, 1)
        self.assertIn("/hooks", message)
        self.assertIn("SessionStart: modified", message)
        self.assertIn("UserPromptSubmit: untrusted", message)
        self.assertNotIn(str(self.runtime), message)
        self.assertNotIn(self.scope, message)

    def test_missing_disabled_unknown_and_duplicate(self):
        self.rows.pop()
        self.assertEqual(self.read()["SessionStart"], "missing")
        self.rows[0].update(enabled=False)
        self.assertEqual(self.read()["UserPromptSubmit"], "disabled")
        self.rows[0].update(enabled=True, trustStatus="unverified")
        self.assertEqual(self.read()["UserPromptSubmit"], "unknown")
        self.rows.append(self.rows[0].copy())
        self.assertEqual(self.read()["UserPromptSubmit"], "multiple")
        self.skills["skills"] = []
        self.assertEqual(self.read()["skill"], "missing")
        self.skills["skills"] = [self.skill, self.skill]
        self.assertEqual(self.read()["skill"], "multiple")

    def test_mismatched_paths_scopes_matchers_and_modes(self):
        self.rows[1]["command"] = make_group("SessionStart", self.runtime / "extra", "codex-" + "2"*32)["hooks"][0]["command"]
        self.assertEqual(self.read()["SessionStart"], "different-runtime")
        self.assertEqual(self.read()["sessions"], "inconsistent")
        self.rows[1]["command"] = self.rows[0]["command"]
        self.rows[1]["matcher"] = "startup"
        self.assertEqual(self.read()["SessionStart"], "check-matcher")
        self.rows[0]["async"] = True
        self.assertEqual(self.read()["UserPromptSubmit"], "check-mode")
        self.skill["enabled"] = False
        self.assertEqual(self.read()["skill"], "disabled")

    def test_inventory_only_uses_lists_and_always_closes(self):
        class Recording(io.StringIO):
            def close(inner):
                inner.calls = [json.loads(line) for line in inner.getvalue().splitlines()]
                super().close()

        proc = Mock()
        proc.stdin = Recording()
        proc.stdout = io.StringIO("".join(json.dumps(dict(id=i, result=item)) + "\n" for i, item in [
            (1, {}), (2, {"data":[self.skills]}), (3, {"data":[self.hooks]})]))
        proc.poll.return_value = None
        with patch.object(subprocess, "Popen", return_value=proc):
            self.assertEqual(probe.inventory(), (self.skills, self.hooks))
        self.assertEqual([call["method"] for call in proc.stdin.calls],
                         ["initialize", "initialized", "skills/list", "hooks/list"])
        proc.terminate.assert_called_once()
        self.assertTrue(proc.stdout.closed)

    def test_cli_errors_do_not_disclose_paths_or_report_success(self):
        with patch.object(probe, "inventory", side_effect=TimeoutError("private text")), \
                contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(probe.main(), 2)
        self.assertNotIn("private text", stream.getvalue())
