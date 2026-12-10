"""Hardcoded-values list in the judgment form: format and line-reference checks only.
Whether the list is complete is a semantic question for the reviewing Agent; no code checks it.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "forms"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import ValidationError  # noqa: E402

import schema  # noqa: E402
import test_forms_262 as base  # noqa: E402
import test_locks_merge_265 as lm  # noqa: E402

REF = {"file": "t.py", "line": 3, "text": "assert x"}


def item(**kw):
    d = {"at": REF, "value": "11250", "assumed_rule": "目標值由窗口、門檻、區塊大小算出，沒有預留空間",
         "rule_source": "copied_from_old_output", "source_note": "舊程式輸出"}
    d.update(kw)
    return d


def judgment_with(hv):
    d = base.minimal("judgment")
    d["hardcoded_values"] = hv
    return d


class FormatTests(unittest.TestCase):
    def test_field_is_required(self):
        d = base.minimal("judgment")
        del d["hardcoded_values"]
        with self.assertRaises(ValidationError):
            schema.JudgmentForm(**d)

    def test_listed_item_is_accepted(self):
        schema.JudgmentForm(**judgment_with({"items": [item()]}))

    def test_empty_list_needs_a_reason(self):
        with self.assertRaises(ValidationError):
            schema.JudgmentForm(**judgment_with({"items": []}))

    def test_empty_list_with_pending_reason_is_accepted(self):
        schema.JudgmentForm(**judgment_with({"items": [], "pending_reason": "檔案太大沒讀完，請補讀"}))

    def test_rule_source_unknown_is_refused_pending_is_accepted(self):
        with self.assertRaises(ValidationError):
            schema.JudgmentForm(**judgment_with({"items": [item(rule_source="unknown")]}))
        schema.JudgmentForm(**judgment_with({"items": [item(rule_source="pending", source_note="查不出，請寫測試的人補")]}))

    def test_item_needs_rule_and_source_note(self):
        for k in ("assumed_rule", "source_note"):
            with self.assertRaises(ValidationError):
                schema.JudgmentForm(**judgment_with({"items": [item(**{k: ""})]}))

    def test_item_needs_a_line_reference(self):
        bad = item()
        del bad["at"]
        with self.assertRaises(ValidationError):
            schema.JudgmentForm(**judgment_with({"items": [bad]}))


class RefCheckTests(unittest.TestCase):
    """Through the entry point: the general line-reference check also covers the new list."""

    def _run(self, hv):
        f = base.Folder()
        lm.accept_three(f)
        d = base.minimal("judgment")
        d["hardcoded_values"] = hv
        f.write("judgment", d)
        out = f.check()
        self.assertEqual(out["result"], "通過", out)
        return out["small_report"]

    def test_right_line_and_text_leave_no_bad_refs(self):
        rep = self._run({"items": [item()]})
        self.assertEqual([r for r in rep["bad_refs"] if "hardcoded" in r["loc"]], [])

    def test_wrong_copied_text_is_reported_with_its_location(self):
        rep = self._run({"items": [item(at={**REF, "text": "assert something_else"})]})
        locs = [r["loc"] for r in rep["bad_refs"]]
        self.assertIn("judgment.hardcoded_values.items.0.at", locs)

    def test_line_beyond_file_is_reported(self):
        rep = self._run({"items": [item(at={**REF, "line": 99})]})
        self.assertTrue(any("hardcoded" in r["loc"] for r in rep["bad_refs"]))


if __name__ == "__main__":
    unittest.main()
