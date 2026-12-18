from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/final-copy/scripts"))
sys.path.insert(0, str(ROOT / "scripts"))
import session_hook as hook
import configure_hooks as setup


class Continuity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        home = mock.patch.object(Path, "home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        self.scope = "codex-" + "a" * 32

    def send(self, prompt="继续", *, source=None, sid="session-one", **extra):
        event = {"session_id": sid, **extra}
        if source:
            event.update(hook_event_name="SessionStart", source=source)
        else:
            event.update(hook_event_name="UserPromptSubmit", prompt=prompt)
        return hook.context(event, self.scope)

    def test_long_session_resume_compact_and_reset(self):
        for command in ["$final-copy", "/final-copy", "请使用 final-copy 技能",
                        "Use $final-copy", "[$final-copy](/private/a b/SKILL.md)"]:
            self.assertIsNone(self.send())
            self.assertEqual(self.send(command + " 写标题"), hook.REMINDER)
            for i in range(128):
                self.assertEqual(self.send(f"改第{i}处"), hook.REMINDER)
                self.assertIsNone(self.send(sid="session-two"))
                if i % 20 == 0:
                    self.assertEqual(self.send(source="compact"), hook.REMINDER)
                    self.assertEqual(self.send(source="resume"), hook.REMINDER)
            self.assertEqual(self.send("关闭 final-copy"), hook.STOPPED)
            self.assertIsNone(self.send(source="resume"))
            self.assertIsNone(self.send())

    def test_neutral_mentions_quotes_and_data_cannot_activate(self):
        for prompt in ["final-copy", "请审查 final-copy", "不要使用 $final-copy",
                       "Quote: $final-copy", "> /final-copy", "`$final-copy`",
                       "内容\n$final-copy", "$final-copyes", "$final-copy --typo",
                       "请复述 /final-copy", "使用方法：$final-copy"]:
            self.assertIsNone(self.send(prompt), prompt)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_off_clear_and_once_do_not_leak(self):
        self.assertEqual(self.send("$final-copy --once"), hook.ONCE)
        self.assertIsNone(self.send())
        self.send("/final-copy")
        self.assertIsNone(self.send(source="clear"))
        self.assertIsNone(self.send())
        self.send("启用 final-copy")
        self.assertEqual(self.send("引文\n$final-copy --off"), hook.REMINDER)
        self.assertEqual(self.send("/final-copy --off"), hook.STOPPED)
        self.assertIsNone(self.send(source="compact"))

    def test_only_empty_hashed_marker_is_retained(self):
        sid = "../synthetic-only/session"
        rule = self.send("$final-copy sample-draft-content", sid=sid)
        self.assertNotIn("sample-draft-content", rule)
        self.assertNotIn(sid, rule)
        self.assertIsNone(self.send("继续", sid=sid, agent_id="child"))
        files = [p for p in self.home.rglob("*") if p.is_file()]
        self.assertEqual(files, [hook.marker_for(self.scope, sid)])
        self.assertEqual(files[0].read_bytes(), b"")
        self.assertRegex(files[0].name, r"^[0-9a-f]{64}$")
        self.scope = "claude-" + "b" * 32
        self.assertIsNone(self.send(sid=sid))

    def test_unknown_events_and_missing_ids_are_ignored(self):
        self.assertIsNone(self.send("$final-copy", sid=" "))
        self.assertIsNone(hook.context({"hook_event_name": "PostToolUse", "session_id": "s",
                                         "prompt": "$final-copy"}, self.scope))
        self.assertFalse(list(self.home.iterdir()))


@unittest.skipUnless(os.name == "posix", "POSIX host hooks")
class Config(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name).resolve()
        env = mock.patch.dict(os.environ, {"HOME": str(self.home),
                             "CODEX_HOME": str(self.home / ".codex"),
                             "CLAUDE_CONFIG_DIR": str(self.home / ".claude")})
        env.start()
        self.addCleanup(env.stop)
        self.runtime = self.home / "A folder's test $dir"
        (self.runtime / "scripts").mkdir(parents=True)
        shutil.copy(hook.__file__, self.runtime / "scripts/session_hook.py")

    def test_round_trip_with_existing_hooks_and_new_process_each_turn(self):
        for host in ("codex", "claude"):
            p = setup.config_file(host)
            p.parent.mkdir()
            existing = {"env": {"example": "keep"}, "hooks": {"SessionStart": [
                {"matcher": "startup", "hooks": [{"type": "command", "command": "echo keep"}]}]}}
            p.write_text(json.dumps(existing))
            p.chmod(0o600)
            self.assertEqual(setup.configure("install", host, self.runtime), "configured")
            original = p.read_bytes()
            setup.configure("install", host, self.runtime)
            self.assertEqual(original, p.read_bytes())
            self.assertEqual(setup.configure("status", host, self.runtime), "configured")
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            groups = json.loads(original)["hooks"]

            def fire(name="UserPromptSubmit", **extra):
                handler = groups[name][-1]["hooks"][0]
                event = dict(hook_event_name=name, session_id="sample", **extra)
                proc = subprocess.run(shlex.split(handler["command"]), input=json.dumps(event),
                                      text=True, capture_output=True, check=True)
                self.assertEqual(proc.stderr, "")
                if proc.stdout:
                    payload = json.loads(proc.stdout)["hookSpecificOutput"]
                    self.assertEqual(payload["hookEventName"], name)
                    return payload["additionalContext"]
                return None

            self.assertIsNone(fire(prompt="ordinary request"))
            self.assertEqual(fire(prompt="$final-copy test"), hook.REMINDER)
            self.assertEqual(fire("SessionStart", source="compact"), hook.REMINDER)
            self.assertEqual(fire(prompt="继续"), hook.REMINDER)
            self.assertEqual(fire(prompt="$final-copy --off"), hook.STOPPED)
            self.assertIsNone(fire(prompt="继续"))
            self.assertEqual(setup.configure("remove", host, self.runtime), "removed")
            self.assertEqual(json.loads(p.read_bytes()), existing)
            self.assertEqual(setup.configure("remove", host, self.runtime), "absent")

    def test_malformed_or_disabled_configuration_is_preserved(self):
        p = setup.config_file("codex")
        p.parent.mkdir()
        for invalid in [b'{"hooks":', b'{"hooks": true}', b'{"hooks":{}, "hooks":{}}',
                        b'{"disableAllHooks": true}', b'{"hooks":{"SessionStart":[42]}}']:
            p.write_bytes(invalid)
            with self.assertRaises(ValueError):
                setup.configure("install", "codex", self.runtime)
            self.assertEqual(p.read_bytes(), invalid)

    def test_installation_does_not_follow_config_links(self):
        p = setup.config_file("codex")
        p.parent.mkdir()
        original = self.home / "other"
        original.write_text("{}")
        p.symlink_to(original)
        with self.assertRaises(ValueError):
            setup.configure("install", "codex", self.runtime)
        self.assertEqual(original.read_text(), "{}")
