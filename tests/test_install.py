import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import install as app


class Package(unittest.TestCase):
    def test_release_and_pin(self):
        self.assertEqual(app.fingerprint(app.SOURCE), app.PIN.read_text().strip())
        self.assertTrue(all(".." not in Path(path).parts for path in app.FILES))


@unittest.skipUnless(os.name == "posix", "POSIX snapshot installation")
class Updates(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.src = self.home / "src"
        shutil.copytree(app.SOURCE, self.src)
        self.pin = app.fingerprint(self.src)

    def deploy(self, *hosts):
        return app.install(list(hosts), home=self.home, source=self.src, pin=self.pin)

    def update(self):
        path = self.src / "SKILL.md"
        path.write_bytes(path.read_bytes() + b"\n")
        self.pin = app.fingerprint(self.src)

    def test_repeat_and_upgrade_either_order(self):
        for first, second in [("codex", "claude"), ("claude", "codex")]:
            prior = self.deploy(first).resolve()
            self.deploy(second)
            self.assertEqual(self.deploy(first).resolve(), prior)
            self.update()
            newest = self.deploy(first).resolve()
            self.assertNotEqual(prior, newest)
            self.assertTrue(prior.exists())
            self.assertEqual((self.home / app.HOSTS[second] / app.NAME).resolve(), newest)

    def test_failure_after_switch_restores_old_and_preserves_snapshot(self):
        current = self.deploy("codex")
        old = current.resolve()
        self.update()
        with patch.object(app, "verify", side_effect=OSError("readback")):
            with self.assertRaises(OSError):
                self.deploy("codex", "claude")
        self.assertEqual(app.current_target(current), old)
        self.assertFalse(os.path.lexists(self.home / app.HOSTS["claude"] / app.NAME))
        self.assertTrue((old / "SKILL.md").exists())

    def test_failure_during_switch_leaves_existing_install_ready(self):
        current = self.deploy("codex")
        previous = current.resolve()
        self.update()
        with patch.object(os, "replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.deploy("codex")
        self.assertEqual(current.resolve(), previous)

    def test_error_reports_recovery_path_if_restoration_fails(self):
        old = self.deploy("codex").resolve()
        self.update()
        original = app.switch

        def fail_on_restore(link, path):
            if path == old:
                raise OSError("restore")
            original(link, path)

        with patch.object(app, "switch", side_effect=fail_on_restore), patch.object(
                app, "verify", side_effect=OSError("readback")):
            with self.assertRaises(app.InstallError) as caught:
                self.deploy("codex")
        self.assertIn(str(old), str(caught.exception))
        self.assertTrue(old.exists())

    def test_modifications_block_both_first_install_and_upgrade(self):
        for attempt in range(2):
            correct = self.pin
            self.update()
            self.pin = correct
            with self.assertRaises(app.InstallError):
                self.deploy("claude")
            self.pin = app.fingerprint(self.src)
            self.deploy("claude")
        installed = self.deploy("claude").resolve()
        (installed / "SKILL.md").write_text("personal edit")
        with self.assertRaises(app.InstallError):
            self.deploy("claude")
        self.assertEqual((installed / "SKILL.md").read_text(), "personal edit")

    def test_foreign_link_is_preserved(self):
        link = self.home / app.HOSTS["claude"] / app.NAME
        link.parent.mkdir(parents=True)
        link.symlink_to(self.src)
        with self.assertRaises(app.InstallError):
            self.deploy("claude", "codex")
        self.assertEqual(link.resolve(), self.src)
        self.assertFalse(os.path.lexists(self.home / app.HOSTS["codex"] / app.NAME))

    def test_snapshot_rejects_extra_files_and_links(self):
        extra = self.src / "notes"
        extra.write_bytes(b"keep")
        with self.assertRaises(app.InstallError):
            self.deploy("claude")
        extra.unlink()
        (self.src / "SKILL.md").unlink()
        (self.src / "SKILL.md").symlink_to(app.SOURCE / "SKILL.md")
        with self.assertRaises(app.InstallError):
            self.deploy("claude")
