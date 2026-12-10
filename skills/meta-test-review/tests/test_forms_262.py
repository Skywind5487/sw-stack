"""five deliverable forms, schema_version, format check, error wrapping,
unknown with reason, and the rejection cap. Tested through the check entry point only:
a review folder in, one JSON object out. Scripted answers stand in for Agents, so this
tests the runtime's behaviour, not whether any reading is correct.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
FORMS = HERE.parent / "forms"
sys.path.insert(0, str(FORMS))
import check  # noqa: E402  (the entry point under test)
import schema  # noqa: E402
ORDER = ["locate", "expect", "actual", "judgment", "report"]
COMMON = {
    "schema_version": "meta-test-forms/1",
    "run_mode": "one_agent",
    "by": "agent-1",
    "problems": [],
    "halt": False,
    "halt_reason": "",
}
def minimal(name):
    if name == "locate":
        return {**COMMON, "target_path": "t.py", "test_names": ["test_a"],
                "purpose": {"value": "驗證 OCR 結果", "reason": ""},
                "spec_status": "found",
                "spec_refs": [{"file": "spec.md", "start_line": 1, "end_line": 2, "quote": "驗證 OCR 結果\n應該回傳文字"}],
                "guess_basis": "", "git": "非 Git"}
    if name == "expect":
        return {**COMMON, "items": [{"id": "1", "statement": "應該回傳 OCR 文字"}]}
    if name == "actual":
        step = {"file": "t.py", "line": 3, "text": "assert x"}
        return {**COMMON, "conclusion": step, "route": [{**step, "terminal": True}],
                "needs": [{"name": "OCR 輸出", "found_at": {"value": step, "reason": ""}}],
                "actual_standard": {"value": "只比對字串", "reason": ""}}
    if name == "judgment":
        c = {"verdict": "pass", "reason": "看過了", "evidence": []}
        ref = {"file": "t.py", "line": 3, "text": "assert x"}
        invariant = {"statement": "輸出一定是字串", "steps": [
            {"code": "I1", "statement": "輸出是字串", "basis_refs": [ref]}]}
        return {**COMMON, "invariant": invariant, **{k: dict(c) for k in [
            "take_right_thing", "data_complete", "data_useful", "no_irrelevant",
            "criterion_aligned", "doubt_not_pass", "merge_correct", "independent", "warrant"]}}
    if name == "report":
        return {**COMMON, "answer": "沒有問題", "findings": [], "unknowns": []}
    raise KeyError(name)
class Folder:
    """A review folder plus a source root that holds the files the minimal forms cite."""
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "review"
        self.path.mkdir()
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        (self.root / "t.py").write_text("x = 1\ny = 2\nassert x\n", encoding="utf-8")
        (self.root / "spec.md").write_text("驗證 OCR 結果\n應該回傳文字\n", encoding="utf-8")
    def write(self, name, data):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        (self.path / f"{name}.json").write_text(text, encoding="utf-8")
    def check(self):
        return check.check_folder(self.path, root=self.root)
class FiveDeliverables(unittest.TestCase):
    def test_each_minimal_form_passes_and_names_the_next(self):
        f = Folder()
        for i, name in enumerate(ORDER):
            f.write(name, minimal(name))
            out = f.check()
            self.assertEqual(out["deliverable"], name)
            self.assertEqual(out["result"], "通過", out)
            self.assertTrue(out["accepted"])
            expected_next = ORDER[i + 1] if i + 1 < len(ORDER) else None
            self.assertEqual(out["next"], expected_next)
    def test_stdout_is_exactly_one_json_object(self):
        f = Folder()
        f.write("locate", minimal("locate"))
        proc = subprocess.run([sys.executable, str(FORMS / "check.py"), str(f.path),
                               "--root", str(f.root)],
                              capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["next"], "expect")
class FormatChecks(unittest.TestCase):
    def test_missing_wrong_type_and_bad_option_are_all_listed_at_once(self):
        f = Folder()
        bad = minimal("locate")
        del bad["target_path"]                 # missing
        bad["test_names"] = "not a list"       # wrong type
        bad["spec_status"] = "maybe"           # invalid option
        f.write("locate", bad)
        out = f.check()
        self.assertEqual(out["result"], "退件")
        self.assertFalse(out["accepted"])
        self.assertEqual(out["next"], "locate")
        types = {e["type"]: e for e in out["errors"]}
        self.assertIn("missing", types)
        self.assertEqual(types["missing"]["loc"], "target_path")
        self.assertIn("list_type", types)
        self.assertIn("literal_error", types)
        for e in out["errors"]:
            self.assertTrue(e["zh"])
            self.assertIn("loc", e)
            self.assertIn("msg", e)
    def test_unanticipated_error_passes_through_raw(self):
        from pydantic import ValidationError
        f = Folder()
        bad = minimal("actual")
        bad["conclusion"]["line"] = "zero"     # not in the wrapper's list of known errors on purpose
        # Build the raw pydantic error this would produce, for comparison.
        raw = None
        try:
            schema.model_for("actual").model_validate(bad)
        except ValidationError as exc:
            raw = exc.errors()[0]
        f.write("actual", bad)
        # Previous deliverables must be accepted first.
        for name in ["locate", "expect"]:
            f.write(name, minimal(name))
            f.check()
        out = f.check()
        self.assertEqual(out["result"], "退件")
        e = out["errors"][0]
        self.assertEqual(e["type"], raw["type"])
        self.assertEqual(e["loc"], ".".join(str(x) for x in raw["loc"]))
        self.assertEqual(e["msg"], raw["msg"])
    def test_wrong_schema_version_says_so_explicitly(self):
        f = Folder()
        data = minimal("locate")
        data["schema_version"] = "meta-test-forms/0"
        f.write("locate", data)
        out = f.check()
        self.assertEqual(out["result"], "退件")
        self.assertIn("版本不符", out["errors"][0]["zh"])
    def test_missing_file_is_pending_with_chinese_reason_not_a_rejection(self):
        # A deliverable not yet handed in is waiting,
        # not rejected. It never counts toward the three-rejection cap.
        f = Folder()
        out = f.check()
        self.assertEqual(out["result"], "尚未交件")
        self.assertEqual(out["reject_count"], 0)
        self.assertIn("找不到", out["errors"][0]["zh"])
    def test_invalid_json_is_a_rejection(self):
        f = Folder()
        f.write("locate", "{not json")
        out = f.check()
        self.assertEqual(out["result"], "退件")
        self.assertEqual(out["errors"][0]["type"], "json_invalid")
class UnknownWithReason(unittest.TestCase):
    def test_semantic_unknown_with_reason_passes(self):
        f = Folder()
        data = minimal("locate")
        data["purpose"] = {"value": "unknown", "reason": "Target Test 沒有說明文字"}
        f.write("locate", data)
        self.assertEqual(f.check()["result"], "通過")
    def test_semantic_unknown_without_reason_is_rejected(self):
        f = Folder()
        data = minimal("locate")
        data["purpose"] = {"value": "unknown", "reason": ""}
        f.write("locate", data)
        out = f.check()
        self.assertEqual(out["result"], "退件")
        self.assertIn("附理由", out["errors"][0]["zh"])
    def test_criterion_unknown_with_reason_passes_format(self):
        f = Folder()
        for name in ["locate", "expect", "actual"]:
            f.write(name, minimal(name))
            f.check()
        data = minimal("judgment")
        data["warrant"] = {"verdict": "unknown", "reason": "推論鏈讀不出來", "evidence": []}
        f.write("judgment", data)
        self.assertEqual(f.check()["result"], "通過")
class RejectionCap(unittest.TestCase):
    def test_third_rejection_is_accepted_as_unverified_and_review_moves_on(self):
        f = Folder()
        bad = minimal("locate")
        del bad["target_path"]
        f.write("locate", bad)
        r1, r2 = f.check(), f.check()
        self.assertEqual((r1["result"], r2["result"]), ("退件", "退件"))
        self.assertEqual(r2["next"], "locate")
        r3 = f.check()
        self.assertEqual(r3["result"], "收下（驗收未過）")
        self.assertTrue(r3["accepted"])
        self.assertTrue(r3["unverified"])
        self.assertEqual(r3["reject_count"], 3)
        self.assertEqual(r3["errors"][0]["type"], "missing")
        self.assertEqual(r3["next"], "expect")
        # Review continues: the next deliverable validates normally.
        f.write("expect", minimal("expect"))
        self.assertEqual(f.check()["result"], "通過")
if __name__ == "__main__":
    unittest.main()
