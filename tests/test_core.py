import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from link_auditor.core import audit, links

class LinkTests(unittest.TestCase):
    def test_extraction_and_code(self):
        text = '[ok](a.md)\n```md\n[skip](b.md)\n```\n`[skip](c.md)`\n![image](d.png)'
        self.assertEqual(list(links(text)), [(1, "a.md"), (6, "d.png")])

    def test_url_encoded_paths_and_fragments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a b.md").write_text("# Target", encoding="utf-8")
            (root / "index.md").write_text('[ok](a%20b.md#target) [anchor](#missing) [web](https://example.com)', encoding="utf-8")
            self.assertEqual(audit(root), [])

    def test_missing_and_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.md").write_text('[bad](missing.md) [escape](../secret.md)', encoding="utf-8")
            self.assertEqual([x["code"] for x in audit(root)], ["missing_target", "outside_root"])

    def test_root_relative_and_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.md").write_text('[self](/index.md "Title")', encoding="utf-8")
            self.assertEqual(audit(root), [])

    def test_invalid_root(self):
        with self.assertRaises(ValueError):
            audit(Path("missing-directory"))

    def test_read_error_is_opt_in_and_does_not_hide_later_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.md").touch()
            (root / "b.md").touch()
            with patch.object(Path, "read_text", side_effect=PermissionError("private")):
                with self.assertRaises(PermissionError):
                    audit(root)
            with patch.object(Path, "read_text", side_effect=[PermissionError("private"),
                                                             "[bad](missing.md)"]):
                self.assertEqual(audit(root, skip_unreadable=True), [
                    {"source": "a.md", "line": None, "target": None, "code": "unreadable_source"},
                    {"source": "b.md", "line": 1, "target": "missing.md", "code": "missing_target"},
                ])

    def test_cli_invalid_utf8_and_bad_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs/a.md").write_bytes(b"private text\xff")
            (root / "other.md").write_text("[bad](gone)", encoding="utf-8")
            cmd = [sys.executable, "-m", "link_auditor"]
            for args in [[tmp], ["--skip-unreadable", str(root / "absent")], ["--skip-unreadable"]]:
                with self.subTest(args=args):
                    error = subprocess.run(cmd + args, text=True, capture_output=True)
                    self.assertEqual(error.returncode, 2)
                    self.assertEqual(error.stdout, "")
                    self.assertNotIn("private text", error.stderr)
            result = subprocess.run(cmd + ["--skip-unreadable", tmp], text=True, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stderr, "")
            self.assertEqual(json.loads(result.stdout), {"issues": [
                {"source": "docs/a.md", "line": None, "target": None, "code": "unreadable_source"},
                {"source": "other.md", "line": 1, "target": "gone", "code": "missing_target"},
            ]})

    def test_cli(self):
        result = subprocess.run([sys.executable, "-m", "link_auditor", "examples/docs"],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
