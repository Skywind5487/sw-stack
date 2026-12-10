"""Three outcomes, decisions 1–5: results are 通過 / 不過 / 待確認 only; every pending carries reasons
with next steps; the merge rule is decided by code on bare verdicts; no old unknown anywhere.
Scripted answers stand in for Agents: these tests check rules, not any reading."""
import itertools
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "forms"))

from test_forms_262 import Folder, minimal  # noqa: E402
from test_locks_merge_265 import accept_three, judgment  # noqa: E402

import integrate  # noqa: E402
import merge  # noqa: E402
import schema  # noqa: E402

CHOICES = ["pass", "fail", "pending"]


class CombineRule(unittest.TestCase):
    def test_every_case_of_three_checks_follows_the_rule(self):
        for combo in itertools.product(CHOICES, repeat=3):
            got = merge.combine(list(combo))
            if "fail" in combo:
                want = "不過"
            elif "pending" in combo:
                want = "待確認"
            else:
                want = "通過"
            self.assertEqual(got, want, combo)

    def test_a_fail_wins_over_pending(self):
        self.assertEqual(merge.combine(["pending"] * 8 + ["fail"]), "不過")

    def test_pending_without_fail_is_pending(self):
        self.assertEqual(merge.combine(["pass"] * 8 + ["pending"]), "待確認")
        self.assertEqual(merge.combine(["pending"] * 9), "待確認")

    def test_only_all_pass_is_pass(self):
        self.assertEqual(merge.combine(["pass"] * 9), "通過")

    def test_only_three_outcomes_exist(self):
        results = {merge.combine(list(c)) for c in itertools.product(CHOICES, repeat=2)}
        self.assertEqual(results, {"通過", "不過", "待確認"})


class ReasonTable(unittest.TestCase):
    def test_every_listed_code_has_a_description_with_a_next_step(self):
        from typing import get_args
        codes = set(get_args(schema.PendingReasonCode))
        self.assertEqual(codes, set(schema.PENDING_REASONS))
        for code, text in schema.PENDING_REASONS.items():
            self.assertIn("下一步", text, code)

    def test_the_six_reasons_are_present(self):
        self.assertEqual(len(schema.PENDING_REASONS), 6)
        self.assertIn("mock_source_unknown", schema.PENDING_REASONS)

    def test_schema_version_is_the_incompatible_new_major(self):
        self.assertEqual(schema.SCHEMA_VERSION, "meta-test-forms/3")

    def test_no_form_accepts_the_word_unknown_as_a_result(self):
        with self.assertRaises(Exception):
            schema.Criterion(verdict="unknown", reason="x")


class AutomaticPendingCarriesReasons(unittest.TestCase):
    def test_a_vanished_deliverable_makes_dependants_pending_with_a_next_step(self):
        f = Folder()
        accept_three(f)
        f.write("judgment", judgment(run_mode="two_subagents"))
        f.check()
        (f.path / "actual.json").unlink()
        rep = f.check()["small_report"]
        row = rep["checks"]["take_right_thing"]
        self.assertEqual(row["verdict"], "pending")
        self.assertEqual(row["pending_reasons"][0]["reason"], "data_unavailable")
        self.assertTrue(row["pending_reasons"][0]["next_step"].strip())
        self.assertEqual(rep["result"], "待確認")
        self.assertTrue(any(p["check"] == "take_right_thing" for p in rep["pending"]))

    def test_an_agent_pending_keeps_its_own_reasons_in_the_report(self):
        f = Folder()
        accept_three(f)
        j = judgment({"warrant": "pending"}, run_mode="two_subagents")
        j["warrant"]["pending_reasons"] = [
            {"reason": "guess_not_run", "next_step": "跑 test_a 看是否通過"},
            {"reason": "mock_source_unknown", "next_step": "補上替身與真的被測物的對照"}]
        f.write("judgment", j)
        rep = f.check()["small_report"]
        self.assertEqual(rep["result"], "待確認")
        reasons = [r["reason"] for r in rep["checks"]["warrant"]["pending_reasons"]]
        self.assertEqual(reasons, ["guess_not_run", "mock_source_unknown"])

    def test_fail_with_other_checks_pending_is_fail(self):
        f = Folder()
        accept_three(f)
        f.write("judgment", judgment({"warrant": "pending", "take_right_thing": "fail"}, run_mode="two_subagents"))
        self.assertEqual(f.check()["small_report"]["result"], "不過")

    def test_a_cap_never_makes_a_pending_better_and_is_not_a_fourth_outcome(self):
        f = Folder()
        accept_three(f)
        f.write("judgment", judgment({"warrant": "pending"}, run_mode="one_agent"))
        rep = f.check()["small_report"]
        self.assertEqual(rep["result"], "待確認")
        self.assertFalse(rep["provisional"])


class IntegratedReportShowsReasons(unittest.TestCase):
    def test_markdown_lists_each_pending_with_reason_and_next_step_and_no_unknown(self):
        integrated = {
            "run_id": "r1", "meta": {"run_mode": "one_agent", "agents": 1, "model": "m"},
            "coverage": {"ok": True, "selected": 1, "with_result": 1, "missing": []},
            "answers": {"lines": ["有沒有問題：沒有"]}, "targets": [], "groups": [],
            "pending": [{"target": "t.py::a", "check": "warrant", "reason": "讀不出來",
                         "pending_reasons": [{"reason": "guess_not_run", "next_step": "跑 test_a"}]}],
            "clean": [], "warnings": []}
        md = integrate.render_markdown(integrated)
        self.assertIn("待確認", md)
        self.assertIn("guess_not_run：跑 test_a", md)
        self.assertNotIn("unknown", md)
        self.assertNotIn("未判定", md)


if __name__ == "__main__":
    unittest.main()


class SkillTextDecision5(unittest.TestCase):
    """Text-presence only: the decision itself is semantic and stays with the reviewing Agent."""

    def test_skill_item_9_keeps_both_points_and_is_no_longer_open(self):
        skill = (Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("尚未定案：決定 5", skill)
        self.assertIn("沒有執行過", skill)
        self.assertIn("這是推測", skill)
        self.assertIn("guess_not_run", skill)
