"""Fixes from the 2026-12-10 user simulation report (six simulated users, eight suggestions).

Tested through the entry points only: check.check_folder for one Target Test's folder, and
batch.main for many. Each test names the report situation it covers.
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "forms"))
sys.path.insert(0, str(HERE))

import batch  # noqa: E402
import check  # noqa: E402
import integrate  # noqa: E402
from test_forms_262 import minimal  # noqa: E402

ORDER = ["locate", "expect", "actual", "judgment", "report"]


def write(folder, name, data):
    (Path(folder) / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class Folder:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.path = base / "review"
        self.path.mkdir()
        self.root = base / "repo"
        self.root.mkdir()
        (self.root / "t.py").write_text("x = 1\ny = 2\nassert x\n", encoding="utf-8")
        (self.root / "spec.md").write_text("驗證 OCR 結果\n應該回傳文字\n", encoding="utf-8")

    def check(self):
        return check.check_folder(self.path, root=self.root)


class MissingIsNotRejected(unittest.TestCase):
    """Report scenario 6: a deliverable not yet handed in was counted as a rejection, and
    three rounds of waiting accepted it as 驗收未過."""

    def test_missing_deliverable_is_pending_not_rejected(self):
        f = Folder()
        for _ in range(5):
            out = f.check()
            self.assertEqual(out["result"], "尚未交件", out)
            self.assertEqual(out["reject_count"], 0)
            self.assertFalse(out["accepted"])
            self.assertEqual(out["next"], "locate")
        ledger = json.loads((f.path / "ledger.json").read_text(encoding="utf-8")) \
            if (f.path / "ledger.json").exists() else {"rejects": {}, "unverified": []}
        self.assertEqual(ledger.get("rejects", {}), {})
        self.assertEqual(ledger.get("unverified", []), [])


class BatchAdvancesEverythingSubmitted(unittest.TestCase):
    """Report scenario 2: check advanced one deliverable per round, so five rounds were needed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        (self.root / "t.py").write_text("x = 1\ny = 2\nassert x\n", encoding="utf-8")
        (self.root / "spec.md").write_text("驗證 OCR 結果\n應該回傳文字\n", encoding="utf-8")
        self.reviews = base / "reviews"
        self.targets = base / "targets.json"
        self.targets.write_text(json.dumps([{"path": "t.py", "tests": ["test_a"]}]), encoding="utf-8")

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = batch.main(["batch.py", *[str(a) for a in args]])
        text = out.getvalue()
        return code, (json.loads(text) if text.strip() else None)

    def test_one_check_accepts_every_deliverable_already_handed_in(self):
        code, start = self.cli("start", self.reviews, "--targets", self.targets, "--root", self.root)
        self.assertEqual(code, 0, start)
        folder = Path(start["targets"][0]["folder"])
        for name in ORDER:
            write(folder, name, minimal(name))
        code, out = self.cli("check", self.reviews, start["run_id"])
        self.assertEqual(code, 0, out)
        self.assertEqual(out["integrated"]["coverage"]["ok"], True, out["integrated"]["coverage"])

    def test_only_checks_the_named_target(self):
        targets = json.loads(self.targets.read_text(encoding="utf-8"))
        targets[0]["tests"] = ["test_a", "test_b"]
        self.targets.write_text(json.dumps(targets), encoding="utf-8")
        _, start = self.cli("start", self.reviews, "--targets", self.targets, "--root", self.root)
        one, two = start["targets"]
        write(Path(one["folder"]), "locate", minimal("locate"))
        code, out = self.cli("check", self.reviews, start["run_id"], "--only", one["id"])
        self.assertEqual(code, 0, out)
        self.assertEqual([r["id"] for r in out["ran"]], [one["id"]])
        self.assertFalse((Path(two["folder"]) / "ledger.json").exists())


class RootIsRememberedByTheRun(unittest.TestCase):
    """Report scenario 2: start had no --root, and check needed one."""

    def test_check_without_root_uses_the_root_given_at_start(self):
        tmp = tempfile.TemporaryDirectory()
        base = Path(tmp.name)
        root = base / "repo"
        root.mkdir()
        (root / "t.py").write_text("x = 1\ny = 2\nassert x\n", encoding="utf-8")
        (root / "spec.md").write_text("驗證 OCR 結果\n應該回傳文字\n", encoding="utf-8")
        reviews = base / "reviews"
        targets = base / "targets.json"
        targets.write_text(json.dumps([{"path": "t.py", "tests": ["test_a"]}]), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            batch.main(["batch.py", "start", str(reviews), "--targets", str(targets), "--root", str(root)])
        run_id = json.loads(out.getvalue())["run_id"]
        folder = Path(json.loads(out.getvalue())["targets"][0]["folder"])
        write(folder, "locate", minimal("locate"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = batch.main(["batch.py", "check", str(reviews), run_id])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["ran"][0]["result"], "通過")


class SpecConflictIsRecorded(unittest.TestCase):
    """Report scenario 4: a Spec that contradicts itself had no place to be written, so the
    expect form locked the contradiction and the result was simply 不過 for the wrong reason."""

    def conflicted_locate(self):
        data = minimal("locate")
        data["spec_conflicts"] = [{
            "id": "C1", "text": "第 1 行說任一不過整體不過，第 2 行說多數過整體過",
            "refs": [{"file": "spec.md", "start_line": 1, "end_line": 1, "quote": "驗證 OCR 結果"},
                     {"file": "spec.md", "start_line": 2, "end_line": 2, "quote": "應該回傳文字"}]}]
        return data

    def test_conflict_needs_two_spec_refs(self):
        f = Folder()
        data = self.conflicted_locate()
        data["spec_conflicts"][0]["refs"] = data["spec_conflicts"][0]["refs"][:1]
        write(f.path, "locate", data)
        out = f.check()
        self.assertEqual(out["result"], "退件", out)

    def test_expect_must_say_which_side_it_adopted(self):
        f = Folder()
        write(f.path, "locate", self.conflicted_locate())
        self.assertEqual(f.check()["result"], "通過")
        write(f.path, "expect", minimal("expect"))
        out = f.check()
        self.assertEqual(out["result"], "退件", out)
        self.assertIn("spec_conflict_unresolved", [e["type"] for e in out["errors"]])

    def test_adopting_a_side_lets_expect_through_but_result_is_capped(self):
        f = Folder()
        write(f.path, "locate", self.conflicted_locate())
        f.check()
        expect = minimal("expect")
        expect["conflict_choices"] = [{"conflict_id": "C1", "adopted": "採用第 2 行，理由：後出現的規則較具體"}]
        write(f.path, "expect", expect)
        self.assertEqual(f.check()["result"], "通過")
        for name in ["actual", "judgment", "report"]:
            write(f.path, name, minimal(name))
            f.check()
        small = json.loads((f.path / "small-report.json").read_text(encoding="utf-8"))
        self.assertTrue(small["provisional"], small)
        self.assertTrue(any("Spec 自相矛盾" in c for c in small["caps"]), small["caps"])


class ReportSourceKinds(unittest.TestCase):
    """Report scenario 4 and 6: the Spec gap written by the report was filed as a Target Test
    error, and the Agent's own process notes were filed the same way."""

    def base_rec(self, **kw):
        rec = {"id": "t.py::test_a", "path": "t.py", "test": "test_a", "folder": Path("/x"),
               "complete": True, "next": None, "small": {"checks": {}, "result": "待確認"},
               "judgment": None, "locate": {"spec_status": "found"}, "report": None}
        rec.update(kw)
        return rec

    def test_finding_marked_spec_gap_is_not_a_target_test_error(self):
        report = {"findings": [{"source": "Spec 第 5 行與第 7 行互相矛盾", "text": "矛盾", "line": 5,
                                "kind": "spec_gap"}]}
        issues = integrate.issues_of(self.base_rec(report=report))
        self.assertEqual([i["kind"] for i in issues], ["Spec 缺口"])

    def test_default_finding_kind_is_still_target_test_error(self):
        report = {"findings": [{"source": "x", "text": "y", "line": None}]}
        issues = integrate.issues_of(self.base_rec(report=report))
        self.assertEqual([i["kind"] for i in issues], ["Target Test 的錯"])

    def test_process_notes_are_not_counted_as_target_errors(self):
        small = {"checks": {}, "result": "待確認",
                 "problems": [{"deliverable": "ledger", "text": "batch check 顯示 ran=[]，誤以為沒跑"}]}
        rec = self.base_rec(small=small)
        issues = integrate.issues_of(rec)
        self.assertEqual([i["kind"] for i in issues], ["流程紀錄"])
        row = integrate._target_row(rec, issues)
        self.assertEqual(row["issue_count"], 0)

    def test_same_problem_listed_twice_appears_once(self):
        small = {"checks": {}, "result": "待確認",
                 "problems": [{"deliverable": "report", "text": "同一條"},
                              {"deliverable": "report", "text": "同一條"}]}
        issues = integrate.issues_of(self.base_rec(small=small))
        self.assertEqual(len(issues), 1)


class ReferenceMismatchShowsOriginal(unittest.TestCase):
    """Report scenario 5: a one-bracket copy error was rejected with only file:line."""

    def test_mismatch_message_carries_the_original_line(self):
        import refs
        ledger = {"files": {}, "auto_problems": []}
        root = Path(tempfile.mkdtemp())
        (root / "t.py").write_text("assert f(x)\n", encoding="utf-8")
        errs, _ = refs.check_refs("actual", [{"file": "t.py", "start": 1, "end": 1,
                                              "text": "assert f(x", "loc": "conclusion"}], root, ledger)
        self.assertEqual(errs[0]["type"], "ref_text_mismatch")
        self.assertIn("assert f(x)", errs[0]["msg"])


class StatusSaysWhatIsAwaited(unittest.TestCase):
    """Report scenario 6: the status column said '做到 X', which did not say what to hand in."""

    def test_unfinished_status_names_the_awaited_deliverable(self):
        rec = {"id": "a", "path": "a.py", "test": "t", "folder": Path("/x"), "complete": False,
               "next": "expect", "small": None, "judgment": None, "locate": {}, "report": None}
        row = integrate._target_row(rec, [])
        self.assertEqual(row["status"], "等待交 expect")


if __name__ == "__main__":
    unittest.main()
