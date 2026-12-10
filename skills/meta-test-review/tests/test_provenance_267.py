"""keeps fingerprints, the Git record and the receipt.

Tested through the check entry point only, like the other tests: a review folder in, one
result out. Files are written by the test; code decides and records.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "forms"))

from test_forms_262 import Folder, minimal  # noqa: E402
import provenance  # noqa: E402


def accept_locate_then(f: Folder):
    for name in ["locate", "expect", "actual", "judgment"]:
        f.write(name, minimal(name))
        assert f.check()["result"] == "通過", name


class Fingerprint(unittest.TestCase):
    def test_locate_records_target_fingerprint_and_non_git_record(self):
        f = Folder()
        f.write("locate", minimal("locate"))
        self.assertEqual(f.check()["result"], "通過")
        ledger = json.loads((f.path / "ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(ledger["target"]["path"], "t.py")
        self.assertEqual(ledger["target"]["provenance"]["sha256"],
                         provenance.sha_file(f.root / "t.py"))
        self.assertEqual(ledger["target"]["provenance"]["kind"], "non-git")

    def test_target_changed_before_report_is_recorded_not_rejected(self):
        f = Folder()
        accept_locate_then(f)
        (f.root / "t.py").write_text("changed\n", encoding="utf-8")
        f.write("report", minimal("report"))
        out = f.check()
        self.assertEqual(out["result"], "通過", out)
        ledger = json.loads((f.path / "ledger.json").read_text(encoding="utf-8"))
        texts = [p["text"] for p in ledger["auto_problems"]]
        self.assertTrue(any("被改" in t for t in texts), texts)

    def test_accepted_report_writes_receipt_with_fingerprints(self):
        f = Folder()
        accept_locate_then(f)
        f.write("report", minimal("report"))
        self.assertEqual(f.check()["result"], "通過")
        receipt = json.loads((f.path / provenance.RECEIPT).read_text(encoding="utf-8"))
        self.assertEqual(receipt["accepted"], ["locate", "expect", "actual", "judgment", "report"])
        self.assertIn("judgment", receipt["received"])
        self.assertEqual(receipt["target"]["path"], "t.py")


class GitRecord(unittest.TestCase):
    def _git(self, repo, *args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                       env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                            "PATH": "/usr/bin:/bin:/usr/local/bin"})

    def test_tracked_clean_then_dirty(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            self._git(repo, "init", "-q")
            t = repo / "t.py"
            t.write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "t.py")
            self._git(repo, "commit", "-q", "-m", "init")
            clean = provenance.target_provenance(t)
            self.assertEqual(clean["kind"], "git")
            self.assertTrue(clean["tracked"])
            self.assertFalse(clean["dirty"])
            self.assertIsNotNone(clean["commit"])
            t.write_text("x = 2\n", encoding="utf-8")
            self.assertTrue(provenance.target_provenance(t)["dirty"])

    def test_explicit_non_git_mode(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "t.py"
            t.write_text("x\n", encoding="utf-8")
            self.assertEqual(provenance.target_provenance(t, "non-git")["kind"], "non-git")


if __name__ == "__main__":
    unittest.main()
