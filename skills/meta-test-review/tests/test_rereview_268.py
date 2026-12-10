"""re-review only the Target Tests whose fingerprint changed, compare two rounds by
the fixed issue codes, and mark a wrong judgment with a reason.

Tested through batch.main (rereview, compare, mark, and check) and check.check_folder for each
review folder's deliverables. Scripted answers stand in for Agents, so these tests check the
runtime's rules, not whether any reading is right.
"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMS = HERE.parent / "forms"
sys.path.insert(0, str(FORMS))
sys.path.insert(0, str(HERE))

import check  # noqa: E402
from test_forms_262 import minimal  # noqa: E402
from test_batch_266 import Env, ORDER, full_expect, targets_of  # noqa: E402


def finish_for(env, folder, target_path, judgment=None):
    """Deliver all five deliverables of one review, with locate pointing at target_path."""
    data = {"locate": {**minimal("locate"), "target_path": target_path},
            "expect": full_expect(), "actual": minimal("actual"),
            "judgment": judgment or minimal("judgment"), "report": minimal("report")}
    for name in ORDER:
        env.write(folder, name, data[name])
        out = check.check_folder(Path(folder), root=env.root)
        assert out["errors"] == [] or out["result"] == "收下（驗收未過）", out


def judged(**verdicts):
    """A judgment where each named check gets a verdict, all others pass."""
    j = minimal("judgment")
    for name, (verdict, reason, evidence) in verdicts.items():
        j[name] = {"verdict": verdict, "reason": reason, "evidence": evidence, "evidence_kind": "direct"}
    return j


def wrong_take():
    return judged(take_right_thing=("fail", "拿的是佔位字串", ["t.py:3"]))


def wrong_useful():
    return judged(data_useful=("fail", "拿到的資料沒用", ["t.py:2"]))


class Rounds(unittest.TestCase):
    """Round 1 of two Target Tests in two files; then t.py is fixed and only it changes."""

    def setUp(self):
        self.env = Env()
        (self.env.root / "u.py").write_text("p = 1\nassert p\n", encoding="utf-8")
        self.first = self.env.start([{"path": "t.py", "tests": ["test_a"]},
                                     {"path": "u.py", "tests": ["test_b"]}])
        self.r1 = targets_of(self.first)
        finish_for(self.env, self.r1["t.py::test_a"]["folder"], "t.py", judgment=wrong_take())
        finish_for(self.env, self.r1["u.py::test_b"]["folder"], "u.py")
        self.env.check(self.first["run_id"])
        (self.env.root / "t.py").write_text("x = 2\ny = 2\nassert x\n", encoding="utf-8")

    def rereview(self, prev="上次"):
        code, out = self.env.cli("rereview", self.env.reviews, prev, "--root", self.env.root)
        self.assertEqual(code, 0, out)
        return out


class ReReviewOnlyChanged(Rounds):
    def test_only_the_target_whose_fingerprint_changed_is_reviewed_again(self):
        out = self.rereview()
        self.assertEqual(out["reviewed"], ["t.py::test_a"])
        self.assertEqual(out["carried"], ["u.py::test_b"])
        self.assertEqual(out["base_run"], self.first["run_id"])

    def test_the_new_review_is_round_two_and_the_unchanged_one_has_no_folder(self):
        out = self.rereview()
        run_dir = self.env.reviews / "runs" / out["run_id"]
        (folder,) = [Path(t["folder"]) for t in out["targets"]]
        self.assertEqual(folder.name, "round-2")
        self.assertTrue(str(folder).startswith(str(run_dir / "targets")))
        self.assertEqual(sorted(p.name for p in (run_dir / "targets").iterdir()),
                         [Path(folder).parent.name])

    def test_nothing_changed_means_nothing_is_reviewed(self):
        (self.env.root / "t.py").write_text("x = 1\ny = 2\nassert x\n", encoding="utf-8")
        out = self.rereview()
        self.assertEqual(out["reviewed"], [])
        self.assertEqual(sorted(out["carried"]), ["t.py::test_a", "u.py::test_b"])
        self.assertTrue(any("沒有" in w for w in out["warnings"]))

    def test_an_unfinished_round_is_reviewed_again_even_if_unchanged(self):
        (self.env.root / "t.py").write_text("x = 1\ny = 2\nassert x\n", encoding="utf-8")
        unfinished = self.env.start([{"path": "u.py", "tests": ["test_c"]}])
        out = self.env.cli("rereview", self.env.reviews, unfinished["run_id"], "--root", self.env.root)[1]
        self.assertEqual(out["reviewed"], ["u.py::test_c"])


class CompareRounds(Rounds):
    def test_compare_lists_codes_that_disappeared_and_appeared(self):
        out = self.rereview()
        finish_for(self.env, out["targets"][0]["folder"], "t.py", judgment=wrong_useful())
        self.env.check(out["run_id"])
        code, cmp = self.env.cli("compare", self.env.reviews, self.first["run_id"], out["run_id"])
        self.assertEqual(code, 0, cmp)
        self.assertEqual(cmp["disappeared"],
                         [{"target": "t.py::test_a", "code": "t.py:3:take_right_thing"}])
        self.assertEqual(cmp["new"], [{"target": "t.py::test_a", "code": "t.py:2:data_useful"}])
        self.assertEqual(cmp["reviewed"], ["t.py::test_a"])

    def test_compare_takes_pointers_like_上次_and_上上次(self):
        out = self.rereview()
        finish_for(self.env, out["targets"][0]["folder"], "t.py", judgment=wrong_useful())
        self.env.check(out["run_id"])
        code, cmp = self.env.cli("compare", self.env.reviews, "上上次", "上次")
        self.assertEqual(code, 0, cmp)
        self.assertEqual(cmp["base_run"], self.first["run_id"])
        self.assertEqual(cmp["new_run"], out["run_id"])


class MarkWrongJudgment(Rounds):
    def test_mark_records_the_reason_and_the_finding_text(self):
        code, rec = self.env.cli("mark", self.env.reviews, "上次", "t.py::test_a",
                                 "t.py:3:take_right_thing", "--reason", "這條其實是對的")
        self.assertEqual(code, 0, rec)
        marks = json.loads((self.env.reviews / "marks.json").read_text(encoding="utf-8"))["marks"]
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0]["target"], "t.py::test_a")
        self.assertEqual(marks[0]["code"], "t.py:3:take_right_thing")
        self.assertEqual(marks[0]["reason"], "這條其實是對的")
        self.assertIn("拿的是佔位字串", marks[0]["text"])

    def test_empty_reason_is_refused(self):
        code, out = self.env.cli("mark", self.env.reviews, "上次", "t.py::test_a",
                                 "t.py:3:take_right_thing", "--reason", "  ")
        self.assertEqual(code, 2)
        self.assertIn("理由", out["error"])
        self.assertFalse((self.env.reviews / "marks.json").exists())

    def test_a_code_the_target_does_not_have_is_refused(self):
        code, out = self.env.cli("mark", self.env.reviews, "上次", "t.py::test_a",
                                 "t.py:99:no_such", "--reason", "理由")
        self.assertEqual(code, 2)
        self.assertIn("沒有代號", out["error"])

    def test_marks_survive_a_later_round(self):
        self.env.cli("mark", self.env.reviews, "上次", "t.py::test_a",
                     "t.py:3:take_right_thing", "--reason", "誤判")
        out = self.rereview()
        finish_for(self.env, out["targets"][0]["folder"], "t.py", judgment=wrong_useful())
        self.env.check(out["run_id"])
        marks = json.loads((self.env.reviews / "marks.json").read_text(encoding="utf-8"))["marks"]
        self.assertEqual([m["code"] for m in marks], ["t.py:3:take_right_thing"])


if __name__ == "__main__":
    unittest.main()
