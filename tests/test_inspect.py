from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest


SCAN = Path(__file__).resolve().parents[1] / "skills/final-copy/scripts/inspect_copy.py"


class TextAndPath(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base / "draft"
        self.root.mkdir()
        self.file = self.root / "publish.txt"
        self.terms = self.base / "terms"
        self.terms.write_bytes("Redis\n旧题\n".encode("utf-8-sig"))

    def run_scan(self, path, *options):
        p = subprocess.run([sys.executable, "-I", "-B", str(SCAN), "--terms", str(self.terms),
                            *options, str(path)], text=True, capture_output=True)
        self.assertEqual(p.stderr, "")
        self.assertNotIn("redis", p.stdout.lower())
        self.assertNotIn(str(path), p.stdout)
        result = json.loads(p.stdout)
        self.assertEqual(p.returncode, {"CLEAR": 0, "MATCH": 1, "REVIEW": 1, "ERROR": 2}[result["status"]])
        return result["status"]

    def test_technical_names_and_literal_search(self):
        for text, status in [("Redistribute", "CLEAR"), ("用Ｒｅｄｉｓ处理", "MATCH"),
                             ("foo_redis.py", "MATCH"), ("新旧题目", "MATCH"),
                             ("文案✈️", "CLEAR"), ("re\u200bdis", "REVIEW"), ("测试\x00", "REVIEW")]:
            self.file.write_bytes(text.encode("utf-16"))
            self.assertEqual(self.run_scan(self.file), status)
        self.file.write_bytes(b"Redistribute")
        self.assertEqual(self.run_scan(self.file, "--literal"), "MATCH")

    @unittest.skipUnless(os.name == "posix", "descriptor-based scan")
    def test_root_is_bound_at_read_time(self):
        outside = self.base / "external"
        (outside / "sub").mkdir(parents=True)
        (outside / self.file.name).write_bytes(b"clean")
        self.file.write_bytes(b"redis")
        link = self.root / "redirect"
        link.symlink_to(outside / "sub", target_is_directory=True)
        for path in (link / ".." / self.file.name, link / "x", outside / self.file.name):
            self.assertEqual(self.run_scan(path, "--root", str(self.root)), "ERROR")
        (self.root / "Redis").mkdir()
        nested = self.root / "Redis" / "sample"
        nested.write_bytes(b"clean")
        self.assertEqual(self.run_scan(nested, "--root", str(self.root)), "MATCH")
        self.assertEqual(self.run_scan(nested), "CLEAR")

    def test_invalid_input_does_not_pass(self):
        self.file.write_bytes(b"\xff")
        self.assertEqual(self.run_scan(self.file), "ERROR")
        self.terms.write_bytes(b"\n")
        self.file.write_bytes(b"ok")
        self.assertEqual(self.run_scan(self.file), "ERROR")
