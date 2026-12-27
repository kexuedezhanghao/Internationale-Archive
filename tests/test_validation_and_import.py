"""Negative tests for validate.py (including -O) and offline importer tests."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import import_antiwarsongs


def copy_repo(dest: Path):
    for folder in ["scripts", "data", "catalogue", "docs", "lyrics"]:
        shutil.copytree(ROOT / folder, dest / folder)
    for fname in ["README.md", "CONTRIBUTING.md", "LICENSE.md", "RIGHTS.md", "CHANGELOG.md", "catalogue.html"]:
        shutil.copy2(ROOT / fname, dest / fname)


class ValidationAndImportTests(unittest.TestCase):
    def test_modified_lyric_fails_even_under_python_O(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            copy_repo(repo)
            lyric = repo / "lyrics/fr/fr-pottier-1887.md"
            lyric.write_text(lyric.read_text(encoding="utf-8") + "\n<!-- tampered -->\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-O", str(repo / "scripts/validate.py")],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Text changed without updating record", proc.stderr + proc.stdout)

    def test_unregistered_lyric_file_fails_under_python_O(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            copy_repo(repo)
            extra = repo / "lyrics/fr/unregistered-test.md"
            extra.write_text("# Unregistered\n\n```text\n" + ("a" * 300) + "\n```\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-O", str(repo / "scripts/validate.py")],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Unregistered lyric text", proc.stderr + proc.stdout)

    def test_import_antiwarsongs_offline_fixture(self):
        html_fixture = """<!doctype html><html><body>
        <div class="boxsong">
          <div id="lyrics_song">Debout les damnés</div>
          <div class="boxlingua"><a href="?langcode=fre">French</a></div>
          <div class="song-lyrics"><span lang="fr">Debout</span></div>
        </div>
        <div class="boxvers">
          <a id="agg1"></a>
          <div class="commento"><strong>Test English Literal<br>Word-for-word</strong></div>
          <div class="boxlingua"><a href="?langcode=eng">English</a></div>
          <div class="song-lyrics"><span lang="en">Arise</span></div>
          <a href="https://example.org/source">External</a>
          <a href="https://www.antiwarsongs.org/canzone.php?filter_maxDate=2020-05-01">Date</a>
        </div>
        </body></html>"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "fixture.html"
            p.write_text(html_fixture, encoding="utf-8")
            records, snapshot = import_antiwarsongs.import_page(p)
        self.assertEqual(len(records), 2)
        self.assertEqual(snapshot["source_entries"], 2)
        self.assertEqual(snapshot["entries_with_lyrics"], 2)
        self.assertEqual(records[0]["id"], "aws-2003-original")
        self.assertEqual(records[0]["kind_suggestion"], "original")
        self.assertTrue(records[1]["heading_metadata_only"])
        self.assertEqual(records[1]["kind_suggestion"], "literal-translation-candidate")
        self.assertEqual(records[1]["source_submission_date"], "2020-05-01")
        self.assertEqual(records[1]["external_links"], ["https://example.org/source"])


if __name__ == "__main__":
    unittest.main()
