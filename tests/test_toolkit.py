from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout, redirect_stderr
from io import BytesIO, StringIO, TextIOWrapper
import unittest
from unittest.mock import patch
import hashlib
import json
import os
import errno

from markdown_toolkit.scan import scan, parse_note
from markdown_toolkit.report import render_html, write_reports
from markdown_toolkit.cli import main


class ToolkitTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "notes"
        self.root.mkdir()

    def note(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_heading_code_and_duplicates(self):
        n = parse_note("x.md", "# Title\n## 中文 标题\n## 中文 标题\n```\n# Fake\n[x](no.md)\n```\n`[y](no.md)`\nSubheading\n----------")
        self.assertEqual([(h.text, h.anchor) for h in n.headings],
                         [("Title", "title"), ("中文 标题", "中文-标题"),
                          ("中文 标题", "中文-标题-1"), ("Subheading", "subheading")])
        self.assertEqual(n.links, [])

    def test_utf8_and_percent_encoded_links(self):
        self.note("guide/学习 笔记.md", "# 中文 标题\n")
        self.note("a.md", "[ok](guide/%E5%AD%A6%E4%B9%A0%20%E7%AC%94%E8%AE%B0.md#%E4%B8%AD%E6%96%87-%E6%A0%87%E9%A2%98)\n[space](<guide/学习 笔记.md>)\n[bad](guide/学习%20笔记.md#bad)")
        r = scan(self.root)
        self.assertEqual(r["summary"]["notes"], 2)
        self.assertEqual([i["status"] for i in r["issues"]], ["missing_anchor"])

    def test_wikilinks_ambiguity_and_missing(self):
        self.note("one/Topic.md", "# Title")
        self.note("two/Topic.md", "# Title")
        self.note("a.md", "[[Topic]] [[one/Topic#Title|A]] [[missing]] [[one/Topic#^block]]")
        r = scan(self.root)
        self.assertEqual({i["status"] for i in r["issues"]}, {"ambiguous", "missing", "unsupported"})
        self.assertEqual(scan(self.root, wikilinks=False)["summary"]["issues"], 0)

    def test_exclusion_and_root_escape(self):
        self.note(".git/hidden.md", "# hidden")
        self.note("drafts/no.md", "# excluded")
        self.note("yes.md", "[escape](../private.md) [remote](https://example.invalid) [absolute](/etc/passwd)")
        r = scan(self.root, excludes={"drafts"})
        self.assertEqual(r["summary"]["notes"], 1)
        self.assertEqual({i["status"] for i in r["issues"]}, {"outside_root", "unsupported"})

    def test_symlink(self):
        target = self.base / "outside.md"
        target.write_text("# secret", encoding="utf-8")
        try:
            (self.root / "alias.md").symlink_to(target)
            (self.root / "dir").symlink_to(self.base, target_is_directory=True)
        except OSError:
            self.skipTest("symbolic links unavailable")
        self.note("note.md", "[unsafe](alias.md) [unsafe2](dir/../note.md)")
        r = scan(self.root)
        self.assertEqual(r["summary"]["notes"], 1)
        self.assertEqual([i["status"] for i in r["issues"]], ["symlink", "symlink"])

    def test_target_filesystem_error_is_local_diagnostic(self):
        self.note("a.md", "# Title\n[bad](inaccessible.md)\n[missing](b.md)")
        original_is_symlink = Path.is_symlink

        def check_path(path):
            if path.name == "inaccessible.md":
                raise OSError(errno.ENAMETOOLONG, "File name too long")
            return original_is_symlink(path)

        with patch.object(Path, "is_symlink", check_path):
            report = scan(self.root)
        self.assertEqual(report["summary"], {"notes": 1, "headings": 1, "links": 2, "issues": 2})
        self.assertEqual([i["status"] for i in report["issues"]], ["unreadable", "missing"])
        self.assertEqual(report["issues"][0]["target"], "inaccessible.md")

    def test_overlong_filename_does_not_abort_other_checks(self):
        long_target = "x" * 500 + ".md"
        self.note("a.md", f"[bad]({long_target})\n[missing](b.md)")
        report = scan(self.root)
        self.assertEqual(report["summary"]["issues"], 2)
        # Some OS/Python versions suppress filename-length errors and simply
        # report no such path. Both are diagnostics, not a failed scan.
        self.assertIn(report["issues"][0]["status"], {"unreadable", "missing"})
        self.assertEqual(report["issues"][1]["status"], "missing")

    def test_no_html_injection(self):
        self.note("malicious.md", "# <script>alert(1)</script>\n[bad](<missing\"><img src=x onerror=alert(1)>)")
        page = render_html(scan(self.root))
        self.assertNotIn("<script>", page)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("Content-Security-Policy", page)

    def test_output_safety_and_source_unchanged(self):
        source = self.note("a.md", "# Note\n")
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        report = scan(self.root)
        with self.assertRaises(ValueError):
            write_reports(report, self.root / "output", self.root)
        out = self.base / "output"
        paths = write_reports(report, out, self.root)
        self.assertTrue(all(p.exists() for p in paths))
        original = [p.read_bytes() for p in paths]
        with self.assertRaises(FileExistsError):
            write_reports(report, out, self.root)
        self.assertEqual(original, [p.read_bytes() for p in paths])
        write_reports(report, out, self.root, force=True)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)

    def test_output_symlink_refusal(self):
        self.note("a.md", "# Note")
        out = self.base / "output"
        out.mkdir()
        outside = self.base / "unchanged.txt"
        outside.write_text("keep", encoding="utf-8")
        try:
            (out / "report.html").symlink_to(outside)
        except OSError:
            self.skipTest("symbolic links unavailable")
        with self.assertRaises(ValueError):
            write_reports(scan(self.root), out, self.root, force=True)
        self.assertEqual(outside.read_text(), "keep")
        self.assertFalse((out / "index.json").exists())

    def test_force_does_not_truncate_hardlinked_source(self):
        source = self.note("a.md", "# Preserve this note")
        out = self.base / "output"
        out.mkdir()
        try:
            os.link(source, out / "report.html")
        except OSError:
            self.skipTest("hard links unavailable")
        original = source.read_bytes()
        write_reports(scan(self.root), out, self.root, force=True)
        self.assertEqual(source.read_bytes(), original)
        self.assertNotEqual((out / "report.html").read_bytes(), original)

    def test_cli_limited_console_encoding_preserves_reports(self):
        source = self.note("学习.md", "# 学习\n[丢失](不存在.md)")
        original = source.read_bytes()
        out = self.base / "报告"
        buffer = BytesIO()
        with TextIOWrapper(buffer, encoding="cp1252", errors="strict") as stream:
            with redirect_stdout(stream), redirect_stderr(stream):
                self.assertEqual(main([str(self.root), "--out", str(out), "--strict"]), 1)
            stream.flush()
            output = buffer.getvalue().decode("cp1252")
        self.assertIn("notes: 1", output)
        self.assertIn("links: 1", output)
        self.assertIn("issues: 1", output)
        self.assertIn(r"\u5b66\u4e60.md:2: missing:", output)
        self.assertIn(r"\u4e0d\u5b58\u5728.md", output)
        self.assertEqual(output.count("saved:"), 2)
        report = json.loads((out / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(report["issues"][0]["path"], "学习.md")
        self.assertEqual(report["issues"][0]["target"], "不存在.md")
        self.assertIn("学习.md", (out / "report.html").read_text(encoding="utf-8"))
        self.assertEqual(source.read_bytes(), original)

    def test_cli_limited_stderr_encoding_preserves_error_exit(self):
        buffer = BytesIO()
        with TextIOWrapper(buffer, encoding="cp1252", errors="strict") as stream:
            with redirect_stderr(stream):
                self.assertEqual(main([str(self.base / "不存在")]), 2)
            stream.flush()
            output = buffer.getvalue().decode("cp1252")
        self.assertIn("error:", output)
        self.assertIn(r"\u4e0d\u5b58\u5728", output)

    def test_cli_strict_and_readonly(self):
        self.note("a.md", "# Title\n[missing](b.md)")
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main([str(self.root)]), 0)
            self.assertEqual(list(self.root.iterdir()), [self.root / "a.md"])
            out = self.base / "output"
            self.assertEqual(main([str(self.root), "--out", str(out), "--strict"]), 1)
            self.assertEqual(main([str(self.root), "--out", str(out)]), 2)
        self.assertEqual(json.loads((out / "index.json").read_text(encoding="utf-8"))["summary"]["issues"], 1)

class ExampleTests(unittest.TestCase):
    def test_checked_in_example_matches_generated_reports(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        report = scan(examples / "notes")
        self.assertEqual(report["summary"], {"notes": 3, "headings": 9, "links": 8, "issues": 2})
        self.assertEqual(report, json.loads((examples / "sample_report" / "index.json").read_text(encoding="utf-8")))
        self.assertEqual(render_html(report), (examples / "sample_report" / "report.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
