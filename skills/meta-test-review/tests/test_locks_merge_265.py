"""lock of accepted deliverables, receipt order, completeness list, the merge of
the nine checks, the small report, and property tests of the merge.

Tested through the check entry point only: a review folder in, one JSON object out.
Property tests use hypothesis (pip install hypothesis) to draw many verdict combinations.
Scripted answers stand in for Agents, so these tests check the runtime's rules, not any reading.
"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "forms"))

from test_forms_262 import Folder, minimal  # noqa: E402

import merge  # noqa: E402
from hypothesis import HealthCheck, given, settings, strategies as st  # noqa: E402

CRITERIA = merge.CRITERIA
RANK = merge.RANK


def judgment(verdicts=None, reasons=None, run_mode="one_agent"):
    """A format-valid judgment. verdicts: criterion -> pass/fail/pending (default pass)."""
    data = minimal("judgment")
    data["run_mode"] = run_mode
    for c in CRITERIA:
        v = (verdicts or {}).get(c, "pass")
        reason = (reasons or {}).get(c) or ("讀不出來" if v == "pending" else "看過了")
        data[c] = {"verdict": v, "reason": reason, "evidence": ["t.py:3"] if v != "pending" else [], "evidence_kind": "direct"}
        if v == "pending":
            data[c]["pending_reasons"] = [{"reason": "guess_not_run", "next_step": "跑一次再看結果"}]
    return data


def accept_three(f, locate=None, expect=None, actual=None):
    """Write and accept locate, expect and actual, each checked as it is written."""
    for name, data in (("locate", locate), ("expect", expect), ("actual", actual)):
        f.write(name, data if data is not None else minimal(name))
        out = f.check()
        assert out["result"] == "通過", out
    return out


def report_of(f):
    """Run the entry point once more and return the small report it holds (None if none)."""
    return f.check()["small_report"]


class LockAfterAcceptance(unittest.TestCase):
    def test_expect_changed_after_acceptance_is_a_problem_not_a_rejection(self):
        f = Folder()
        accept_three(f, actual=None)  # the actual is accepted too; expect stays locked
        changed = minimal("expect")
        changed["items"][0]["statement"] = "改過的預想"
        f.write("expect", changed)
        f.write("judgment", judgment())
        out = f.check()
        self.assertEqual(out["deliverable"], "judgment")
        self.assertEqual(out["result"], "通過", out)  # changed expect does not reject judgment
        rep = out["small_report"]
        self.assertNotEqual(rep["result"], "通過")
        self.assertEqual(rep["checks"]["independent"]["verdict"], "pending")
        self.assertTrue(any("預想鎖住後被改" in p["text"] for p in rep["problems"]))

    def test_expect_rejected_then_fixed_is_locked_at_acceptance_not_at_first_receipt(self):
        f = Folder()
        f.write("locate", minimal("locate"))
        assert f.check()["result"] == "通過"
        broken = minimal("expect")
        broken["items"] = "not a list"
        f.write("expect", broken)
        self.assertEqual(f.check()["result"], "退件")
        f.write("expect", minimal("expect"))          # fixed before acceptance: not tampering
        self.assertEqual(f.check()["result"], "通過")
        f.write("actual", minimal("actual"))
        self.assertEqual(f.check()["result"], "通過")
        f.write("judgment", judgment())
        rep = f.check()["small_report"]
        self.assertFalse(any("預想鎖住後被改" in p["text"] for p in rep["problems"]), rep)

    def test_accepted_judgment_changed_later_makes_its_dependants_pending_not_a_rejection(self):
        f = Folder()
        accept_three(f)
        f.write("judgment", judgment())
        self.assertEqual(f.check()["result"], "通過")
        (f.path / "actual.json").unlink()            # actual vanishes after acceptance
        rep = f.check()["small_report"]
        self.assertEqual(rep["checks"]["take_right_thing"]["verdict"], "pending")
        self.assertEqual(rep["checks"]["merge_correct"]["verdict"], "pass")
        self.assertIn("依賴的 actual", rep["checks"]["take_right_thing"]["reason"])


class ReceiptOrder(unittest.TestCase):
    def test_actual_received_before_expect_is_a_problem(self):
        f = Folder()
        f.write("locate", minimal("locate"))
        assert f.check()["result"] == "通過"
        f.write("actual", minimal("actual"))          # the Agent writes 實際 first
        out = f.check()                                # expect is still missing: waiting, not rejected
        self.assertEqual(out["result"], "尚未交件")
        f.write("expect", minimal("expect"))
        self.assertEqual(f.check()["result"], "通過")
        self.assertEqual(f.check()["result"], "通過")  # actual is accepted on the next run
        f.write("judgment", judgment())
        rep = f.check()["small_report"]
        self.assertTrue(any("實際比預想早被收到" in p["text"] for p in rep["problems"]), rep)
        self.assertTrue(rep["provisional"], rep)

    def test_expect_received_first_is_not_a_problem(self):
        f = Folder()
        accept_three(f)
        f.write("judgment", judgment())
        rep = f.check()["small_report"]
        self.assertFalse(any("實際比預想早" in p["text"] for p in rep["problems"]))


class Completeness(unittest.TestCase):
    def test_missing_cases_and_unanswered_needs_are_listed_and_do_not_reject(self):
        f = Folder()
        expect = minimal("expect")
        expect["items"][0]["needs"] = ["OCR 輸出", "截圖尺寸"]     # 截圖尺寸 is never answered in actual
        expect["items"][0]["cases"] = [{"kind": "明顯對", "description": "對的輸出"}]
        expect["items"][0]["not_applicable"] = {"蛻變": ""}          # empty reason is not a reason
        accept_three(f, expect=expect)
        f.write("judgment", judgment())
        out = f.check()
        self.assertEqual(out["result"], "通過", out)
        incomplete = out["small_report"]["incomplete"]
        self.assertTrue(any("截圖尺寸" in s for s in incomplete), incomplete)
        self.assertTrue(any("缺「突變」" in s for s in incomplete), incomplete)
        self.assertTrue(any("蛻變" in s and "空" in s for s in incomplete), incomplete)


class ReportContents(unittest.TestCase):
    def test_small_report_is_written_to_the_folder_once_judgment_is_accepted(self):
        f = Folder()
        accept_three(f)
        f.write("judgment", judgment())
        out = f.check()
        self.assertIsNotNone(out["small_report"])
        on_disk = json.loads((f.path / "small-report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["result"], out["small_report"]["result"])

    def test_no_small_report_before_judgment_is_accepted(self):
        f = Folder()
        f.write("locate", minimal("locate"))
        self.assertIsNone(f.check()["small_report"])
        self.assertFalse((f.path / "small-report.json").exists())

    def test_a_reference_whose_file_changed_after_acceptance_is_reported_unverifiable(self):
        f = Folder()
        accept_three(f)
        f.write("judgment", judgment())
        f.check()
        (f.root / "t.py").write_text("x = 9\n", encoding="utf-8")
        rep = f.check()["small_report"]
        self.assertTrue(rep["unverifiable"] or rep["bad_refs"], rep)

    def test_problems_recorded_by_each_deliverable_are_collected(self):
        f = Folder()
        locate = minimal("locate")
        locate["problems"] = [{"text": "Spec 第二段寫得含糊", "where": "spec.md:2"}]
        accept_three(f, locate=locate)
        f.write("judgment", judgment())
        rep = f.check()["small_report"]
        self.assertTrue(any(p["text"] == "Spec 第二段寫得含糊" and p["deliverable"] == "locate"
                            for p in rep["problems"]), rep)

    def test_guessed_spec_and_one_agent_cap_the_result_at_provisional_pass(self):
        f = Folder()
        locate = minimal("locate")
        locate["spec_status"] = "guessed"
        locate["guess_basis"] = "從 Target Test 的註解推出"
        accept_three(f, locate=locate)
        f.write("judgment", judgment(run_mode="two_subagents"))
        rep = f.check()["small_report"]
        self.assertEqual(rep["result"], "通過")
        self.assertTrue(rep["provisional"])
        self.assertTrue(any("猜的" in w for w in rep["warnings"]))

    def test_no_spec_makes_every_check_pending_so_the_result_is_pending(self):
        f = Folder()
        locate = minimal("locate")
        locate["spec_status"] = "none"
        locate["spec_refs"] = []
        accept_three(f, locate=locate)
        f.write("judgment", judgment(run_mode="two_subagents"))
        rep = f.check()["small_report"]
        self.assertEqual(rep["result"], "待確認")
        self.assertTrue(all(c["verdict"] == "pending" for c in rep["checks"].values()))
        for c in rep["checks"].values():
            self.assertEqual(c["pending_reasons"][0]["reason"], "spec_missing_or_conflict")
            self.assertTrue(c["pending_reasons"][0]["next_step"].strip())


class MergeRules(unittest.TestCase):
    def run_vector(self, verdicts, run_mode="two_subagents", spec="found"):
        f = Folder()
        try:
            locate = minimal("locate")
            if spec == "guessed":
                locate["spec_status"] = "guessed"
                locate["guess_basis"] = "猜的依據"
            accept_three(f, locate=locate)
            f.write("judgment", judgment(dict(zip(CRITERIA, verdicts)), run_mode=run_mode))
            return f.check()["small_report"]
        finally:
            f.tmp.cleanup()

    def test_all_pass_with_two_subagents_and_found_spec_is_pass(self):
        self.assertEqual(self.run_vector(["pass"] * 9)["result"], "通過")

    def test_all_pass_with_one_agent_is_pass_but_provisional(self):
        rep = self.run_vector(["pass"] * 9, run_mode="one_agent")
        self.assertEqual(rep["result"], "通過")
        self.assertTrue(rep["provisional"])
        self.assertFalse(self.run_vector(["pass"] * 9)["provisional"])

    def test_a_single_fail_is_fail_even_when_the_rest_are_unknown(self):
        v = ["pending"] * 9
        v[4] = "fail"
        self.assertEqual(self.run_vector(v)["result"], "不過")

    def test_some_pass_and_some_pending_without_fail_is_pending(self):
        v = ["pass"] * 8 + ["pending"]
        self.assertEqual(self.run_vector(v)["result"], "待確認")

    def test_all_pending_without_fail_is_pending_with_a_reason_for_each(self):
        rep = self.run_vector(["pending"] * 9)
        self.assertEqual(rep["result"], "待確認")
        self.assertEqual(len(rep["pending"]), 9)
        self.assertTrue(all(p["pending_reasons"] for p in rep["pending"]))


# ---- property tests (hypothesis) --------------------------------------------------------

VERDICT = st.sampled_from(["pass", "fail", "pending"])
VECTOR = st.lists(VERDICT, min_size=9, max_size=9)
MODE = st.sampled_from(["one_agent", "two_subagents"])
SPEC = st.sampled_from(["found", "guessed"])
PROPERTY = settings(max_examples=60, deadline=None,
                    suppress_health_check=[HealthCheck.function_scoped_fixture])


class MergeProperties(unittest.TestCase):
    def result(self, verdicts, run_mode, spec):
        return MergeRules.run_vector(MergeRules(), verdicts, run_mode, spec)["result"]

    @PROPERTY
    @given(VECTOR, MODE, SPEC)
    def test_an_evidence_bearing_fail_always_gives_fail(self, verdicts, run_mode, spec):
        if "fail" in verdicts:
            self.assertEqual(self.result(verdicts, run_mode, spec), "不過")

    @PROPERTY
    @given(VECTOR, MODE, SPEC)
    def test_pass_only_when_all_pass_and_spec_given_and_independent(self, verdicts, run_mode, spec):
        r = self.result(verdicts, run_mode, spec)
        if r == "通過":
            self.assertTrue(all(v == "pass" for v in verdicts), verdicts)
        if r == "通過":
            rep = MergeRules.run_vector(MergeRules(), verdicts, run_mode, spec)
            self.assertEqual(rep["provisional"], (run_mode, spec) != ("two_subagents", "found"))

    @PROPERTY
    @given(VECTOR, st.integers(min_value=0, max_value=8), MODE, SPEC)
    def test_one_more_unknown_never_makes_the_result_better(self, verdicts, i, run_mode, spec):
        if verdicts[i] != "pass":
            return
        worse = list(verdicts)
        worse[i] = "pending"
        self.assertLessEqual(RANK[self.result(worse, run_mode, spec)],
                             RANK[self.result(verdicts, run_mode, spec)])

    @PROPERTY
    @given(VECTOR, st.integers(min_value=0, max_value=8), MODE, SPEC)
    def test_turning_an_unknown_into_pass_never_makes_the_result_worse(self, verdicts, i, run_mode, spec):
        if verdicts[i] != "pending":
            return
        better = list(verdicts)
        better[i] = "pass"
        self.assertGreaterEqual(RANK[self.result(better, run_mode, spec)],
                                RANK[self.result(verdicts, run_mode, spec)])


class ExtraMergeTruths(unittest.TestCase):
    def test_merge_result_space_is_exactly_the_three_names(self):
        self.assertEqual(set(RANK), {"不過", "待確認", "通過"})


if __name__ == "__main__":
    unittest.main()
