"""docs mode: defaults, no early stop, guessed-Spec warning."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "scripts" / "meta_test_review.py"
TARGET = HERE / "fixtures" / "target_pad.py"
IDS = ["1", "2", "4", "5", "6", "7", "8", "independence", "warrant"]


def run(report: dict, with_target=True):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "report.json"
        p.write_text(json.dumps(report), encoding="utf-8")
        cmd = [sys.executable, str(CLI), "docs", "check", "--report", str(p)]
        if with_target:
            cmd += ["--target", str(TARGET)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        md = p.with_suffix(".md").read_text(encoding="utf-8") if p.with_suffix(".md").exists() else ""
        return r.returncode, (json.loads(r.stdout) if r.stdout else None), md


def passing(origin="spec"):
    spec = {"origin": origin}
    if origin == "guessed":
        spec["guessed_from"] = ["docstring"]
    return {"spec": spec, "questions": {i: {"status": "pass"} for i in IDS}}


class DocsMode(unittest.TestCase):
    def test_all_pass(self):
        code, out, _ = run(passing())
        self.assertEqual((code, out["verdict"]), (0, "pass"))

    def test_unknown_does_not_stop_and_is_listed_with_findings(self):
        rep = passing()
        rep["questions"]["2"] = {"status": "unknown", "reason": "Spec 沒說要拿什麼"}
        rep["questions"]["4"] = {"status": "fail", "reason": "代理指標沒配套", "evidence": [{"line": 1}]}
        rep["findings"] = [{"title": "第 4 條有問題"}]
        code, out, md = run(rep)
        self.assertEqual((code, out["verdict"]), (1, "fail"))
        self.assertEqual(len(out["unknowns"]), 1)
        self.assertIn("第 4 條有問題", md)
        self.assertIn("Spec 沒說要拿什麼", md)

    def test_unknown_without_fail_is_undetermined(self):
        rep = passing()
        rep["questions"]["7"] = {"status": "unknown", "reason": "看不出來"}
        code, out, _ = run(rep)
        self.assertEqual((code, out["verdict"]), (2, "undetermined"))

    def test_missing_answers_become_unknown_not_crash(self):
        code, out, _ = run({"spec": {"origin": "spec"}, "questions": {}})
        self.assertEqual(code, 2)
        self.assertEqual(len(out["unknowns"]), len(IDS))

    def test_guessed_spec_warns_and_is_never_a_clean_pass(self):
        code, out, md = run(passing("guessed"))
        self.assertEqual((code, out["verdict"]), (2, "provisional_pass"))
        self.assertIn("Spec 是猜的", md)
        self.assertIn("建立在猜的 Spec 上", md)

    def test_guessed_spec_without_basis_is_warned(self):
        rep = passing("guessed")
        del rep["spec"]["guessed_from"]
        _, out, _ = run(rep)
        self.assertTrue(any("guessed_from" in w for w in out["warnings"]))

    def test_bad_line_number_is_warning_not_fatal(self):
        rep = passing()
        rep["questions"]["1"] = {"status": "fail", "reason": "x", "evidence": [{"line": 99999}]}
        code, out, _ = run(rep)
        self.assertEqual(code, 1)
        self.assertTrue(any("99999" in w for w in out["warnings"]))

    def test_router_has_two_entries_and_hides_ref_from_cli_mode(self):
        skill = (HERE.parent / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("playbook.md", skill)
        self.assertIn("--help", skill)
        self.assertIn("預設只派一個", skill)
        self.assertIn("預設只派一個", (HERE.parent / "playbook.md").read_text(encoding="utf-8"))
        self.assertNotIn("ref/", skill, "CLI-mode agents must not be told where ref is")
        for p in (HERE.parent / "prompts").glob("*.md"):
            self.assertNotIn("ref/", p.read_text(encoding="utf-8"), p.name)
        self.assertTrue((HERE.parent / "playbook.md").is_file())
        r = subprocess.run([sys.executable, str(CLI), "start", "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
