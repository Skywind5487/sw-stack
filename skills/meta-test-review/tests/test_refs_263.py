"""reference checks (file exists, fingerprint, line in range, whole-line text),
cross-file references, locate pointing only at Spec, mid-review changes, unverifiable
cases that do not reject, and the ledger's first-receipt record. Tested through the check
entry point only: a review folder and a source root in, one result out.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMS = HERE.parent / "forms"
sys.path.insert(0, str(FORMS))

import check  # noqa: E402  (the entry point under test)

COMMON = {
    "schema_version": "meta-test-forms/3",
    "run_mode": "one_agent",
    "by": "agent-1",
    "problems": [],
    "halt": False,
    "halt_reason": "",
}
SPEC_QUOTE = "驗證 OCR 結果\n應該回傳文字"


def locate_data(spec_file="spec.md", start=1, end=2, quote=SPEC_QUOTE, target="t.py"):
    return {**COMMON, "target_path": target, "test_names": ["test_a"],
            "purpose": {"value": "驗證 OCR 結果", "reason": ""},
            "spec_status": "found",
            "spec_refs": [{"file": spec_file, "start_line": start, "end_line": end, "quote": quote}],
            "guess_basis": "", "git": "非 Git"}


def expect_data():
    return {**COMMON, "items": [{"id": "1", "statement": "應該回傳 OCR 文字"}]}


def ref(file="t.py", line=3, text="assert x"):
    return {"file": file, "line": line, "text": text}


def actual_data(conclusion=None, route=None, needs=None):
    c = conclusion or ref()
    # 272 requires the route to end at exactly one line marked terminal (the last one)
    steps = route or [c]
    steps = [{**s, "terminal": True} if i == len(steps) - 1 else s for i, s in enumerate(steps)]
    return {**COMMON, "conclusion": c, "route": steps,
            "needs": needs or [],
            "actual_standard": {"value": "只比對字串", "reason": ""}}


def judgment_data():
    c = {"verdict": "pass", "reason": "看過了", "evidence": []}
    keys = ["take_right_thing", "data_complete", "data_useful", "no_irrelevant",
            "criterion_aligned", "doubt_not_pass", "merge_correct", "independent", "warrant"]
    return {**COMMON, **{k: dict(c) for k in keys}}


def report_data():
    return {**COMMON, "answer": "沒有問題", "findings": [], "pendings": []}


class Env:
    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.review = base / "review"
        self.root = base / "repo"
        self.review.mkdir()
        self.root.mkdir()
        self.src("t.py", "x = 1\ny = 2\nassert x\n")
        self.src("spec.md", "驗證 OCR 結果\n應該回傳文字\n")

    def src(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            p.write_bytes(text)
        else:
            p.write_text(text, encoding="utf-8")
        return p

    def deliver(self, name, data):
        (self.review / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def check(self):
        return check.check_folder(self.review, root=self.root)

    def ledger(self):
        return json.loads((self.review / "ledger.json").read_text(encoding="utf-8"))

    def through_actual(self):
        """Accept locate and expect with good data so the next check reaches actual."""
        self.deliver("locate", locate_data())
        assert self.check()["result"] == "通過"
        self.deliver("expect", expect_data())
        assert self.check()["result"] == "通過"


class WholeLineText(unittest.TestCase):
    def test_whole_line_ignoring_head_tail_spaces_and_newline_passes(self):
        env = Env()
        env.through_actual()
        env.deliver("actual", actual_data(conclusion=ref(text="   assert x  \n")))
        out = env.check()
        self.assertEqual(out["result"], "通過", out)
        self.assertEqual(out["unverifiable"], [])

    def test_partial_snippet_of_the_line_is_rejected(self):
        env = Env()
        env.through_actual()
        env.deliver("actual", actual_data(conclusion=ref(text="assert")))
        out = env.check()
        self.assertEqual(out["result"], "退件")
        e = out["errors"][0]
        self.assertEqual(e["type"], "ref_text_mismatch")
        self.assertEqual(e["loc"], "conclusion")
        self.assertIn("整行", e["zh"])


class LineAndFile(unittest.TestCase):
    def test_line_beyond_file_end_is_rejected(self):
        env = Env()
        env.through_actual()
        env.deliver("actual", actual_data(conclusion=ref(line=99, text="assert x")))
        out = env.check()
        self.assertEqual(out["result"], "退件")
        self.assertEqual(out["errors"][0]["type"], "ref_line_out_of_range")

    def test_file_that_does_not_exist_is_rejected(self):
        env = Env()
        env.through_actual()
        env.deliver("actual", actual_data(conclusion=ref(file="nope.py", line=1, text="x")))
        out = env.check()
        self.assertEqual(out["result"], "退件")
        self.assertEqual(out["errors"][0]["type"], "ref_file_missing")

    def test_every_file_in_a_route_is_checked_and_error_points_at_its_step(self):
        env = Env()
        env.through_actual()
        route = [ref(file="t.py", line=3, text="assert x"),
                 ref(file="spec.md", line=2, text="應該回傳")]   # wrong: only part of the line
        env.deliver("actual", actual_data(conclusion=route[0], route=route))
        out = env.check()
        self.assertEqual(out["result"], "退件")
        self.assertEqual([e["loc"] for e in out["errors"]], ["route.1"])

    def test_cross_file_route_all_correct_passes(self):
        env = Env()
        env.through_actual()
        route = [ref(file="t.py", line=3), ref(file="spec.md", line=1, text="驗證 OCR 結果")]
        env.deliver("actual", actual_data(conclusion=route[0], route=route))
        self.assertEqual(env.check()["result"], "通過")

    def test_pending_found_at_is_not_checked_as_a_reference(self):
        env = Env()
        env.through_actual()
        needs = [{"name": "OCR 輸出", "found_at": {"value": "pending", "reason": "拿不到", "pending_reasons": [{"reason": "data_unavailable", "next_step": "重新取得"}]}}]
        env.deliver("actual", actual_data(needs=needs))
        self.assertEqual(env.check()["result"], "通過")


class SpecRange(unittest.TestCase):
    def test_range_quote_matching_whole_lines_passes(self):
        env = Env()
        env.deliver("locate", locate_data())
        self.assertEqual(env.check()["result"], "通過")

    def test_range_quote_that_is_only_part_of_the_lines_is_rejected(self):
        env = Env()
        env.deliver("locate", locate_data(quote="驗證 OCR"))
        out = env.check()
        self.assertEqual(out["result"], "退件")
        self.assertEqual(out["errors"][0]["type"], "ref_text_mismatch")
        self.assertEqual(out["errors"][0]["loc"], "spec_refs.0")

    def test_range_beyond_end_of_spec_is_rejected(self):
        env = Env()
        env.deliver("locate", locate_data(start=1, end=9, quote=SPEC_QUOTE))
        out = env.check()
        self.assertEqual(out["result"], "退件")
        self.assertEqual(out["errors"][0]["type"], "ref_line_out_of_range")

    def test_locate_pointing_at_target_test_is_rejected(self):
        env = Env()
        env.deliver("locate", locate_data(spec_file="t.py", start=1, end=1,
                                          quote="x = 1"))
        out = env.check()
        self.assertEqual(out["result"], "退件")
        self.assertEqual(out["errors"][0]["type"], "spec_points_to_target")


class MidReviewAndUnverifiable(unittest.TestCase):
    def test_file_changed_after_first_receipt_is_unverifiable_and_not_rejected(self):
        env = Env()
        env.deliver("locate", locate_data())           # registers spec.md's fingerprint
        env.check()
        env.src("spec.md", "被改過的內容\n")              # changed mid-review
        env.deliver("expect", expect_data())
        env.check()
        env.deliver("actual", actual_data(conclusion=ref(file="spec.md", line=1, text="驗證 OCR 結果")))
        out = env.check()
        self.assertEqual(out["result"], "通過", out)
        # conclusion and route.0 both cite the changed file
        self.assertEqual({u["loc"] for u in out["unverifiable"]}, {"conclusion", "route.0"})
        self.assertTrue(all(u["file"] == "spec.md" for u in out["unverifiable"]))
        self.assertTrue(env.ledger()["auto_problems"])

    def test_non_text_file_is_unverifiable_not_an_error(self):
        env = Env()
        env.src("data.bin", b"\x00\x01abc\n")
        env.through_actual()
        env.deliver("actual", actual_data(conclusion=ref(file="data.bin", line=1, text="x")))
        out = env.check()
        self.assertEqual(out["result"], "通過", out)
        self.assertEqual(out["unverifiable"][0]["file"], "data.bin")

    def test_too_big_file_is_unverifiable_not_an_error(self):
        env = Env()
        env.src("big.txt", b"a\n" * (1024 * 1024 + 10))   # over 2 MiB
        env.through_actual()
        env.deliver("actual", actual_data(conclusion=ref(file="big.txt", line=1, text="a")))
        out = env.check()
        self.assertEqual(out["result"], "通過", out)
        self.assertEqual(out["unverifiable"][0]["file"], "big.txt")


class Ledger(unittest.TestCase):
    def test_first_receipt_records_deliverable_fingerprint_and_time_and_file_fingerprint(self):
        env = Env()
        env.deliver("locate", locate_data())
        env.check()
        led = env.ledger()
        loc = led["received"]["locate"]
        self.assertRegex(loc["sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(loc["at"])
        spec_bytes = (env.root / "spec.md").read_bytes()
        self.assertEqual(led["files"]["spec.md"]["sha256"], hashlib.sha256(spec_bytes).hexdigest())
        self.assertTrue(led["files"]["spec.md"]["at"])


if __name__ == "__main__":
    unittest.main()
