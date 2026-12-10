"""many Target Tests in one run, the integrated report, batch query, coverage and
resume.

Tested through the two entry points only: batch.main (start, check, report, query) and
check.check_folder (for each Target Test's deliverables). Scripted answers stand in for
Agents, so these tests check the runtime's rules, not whether any reading is right.
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMS = HERE.parent / "forms"
sys.path.insert(0, str(FORMS))
sys.path.insert(0, str(HERE))

import batch  # noqa: E402
import check  # noqa: E402
import schema  # noqa: E402
from test_forms_262 import COMMON, minimal  # noqa: E402

ORDER = ["locate", "expect", "actual", "judgment", "report"]
CRITERIA = ["take_right_thing", "data_complete", "data_useful", "no_irrelevant",
            "criterion_aligned", "doubt_not_pass", "merge_correct", "independent", "warrant"]


KINDS = ["明顯對", "明顯錯", "可能被冤枉", "可能被放過", "突變", "蛻變"]


def full_expect():
    """An expect form with all six case kinds, so the completeness list stays empty."""
    data = minimal("expect")
    data["items"][0]["cases"] = [{"kind": k, "description": f"{k}的例子"} for k in KINDS]
    return data


class Env:
    """A source repo with one Target Test file and a Spec, plus an empty reviews root."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        (self.root / "t.py").write_text("x = 1\ny = 2\nassert x\n", encoding="utf-8")
        (self.root / "spec.md").write_text("驗證 OCR 結果\n應該回傳文字\n", encoding="utf-8")
        self.reviews = base / "reviews"

    def cli(self, *args):
        """Run batch.main with the given arguments; return (exit code, parsed stdout JSON)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = batch.main(["batch.py", *[str(a) for a in args]])
        text = out.getvalue()
        return code, (json.loads(text) if text.strip() else None)

    def start(self, targets, run_mode="one_agent", agents=1):
        path = Path(self.tmp.name) / f"targets-{len(list(Path(self.tmp.name).glob('targets-*')))}.json"
        path.write_text(json.dumps(targets, ensure_ascii=False), encoding="utf-8")
        code, out = self.cli("start", self.reviews, "--targets", path, "--model", "test-model",
                             "--run-mode", run_mode, "--agents", agents)
        assert code == 0, out
        return out

    def check(self, run_id):
        return self.cli("check", self.reviews, run_id, "--root", self.root)

    def write(self, folder, name, data):
        (Path(folder) / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def finish(self, folder, judgment=None, actual=None):
        """Deliver all five deliverables of one Target Test, checking each as it is written."""
        data = {"locate": minimal("locate"), "expect": full_expect(),
                "actual": actual or minimal("actual"),
                "judgment": judgment or minimal("judgment"), "report": minimal("report")}
        for name in ORDER:
            self.write(folder, name, data[name])
            out = check.check_folder(Path(folder), root=self.root)
            assert out["errors"] == [] or out["result"] == "收下（驗收未過）", out


def targets_of(out):
    return {t["id"]: t for t in out["targets"]}


class StartLayout(unittest.TestCase):
    def test_each_test_gets_its_own_round_folder_under_the_run(self):
        env = Env()
        out = env.start([{"path": "t.py", "tests": ["test_a", "test_b"]}],
                        run_mode="two_subagents", agents=2)
        run_dir = env.reviews / "runs" / out["run_id"]
        run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run["schema_version"], schema.SCHEMA_VERSION)
        self.assertEqual(run["model"], "test-model")
        self.assertEqual(run["run_mode"], "two_subagents")
        self.assertEqual(run["agents"], 2)
        self.assertEqual({t["id"] for t in run["targets"]}, {"t.py::test_a", "t.py::test_b"})
        folders = {t["id"]: Path(t["folder"]) for t in out["targets"]}
        self.assertEqual(len(set(folders.values())), 2, "same file, two tests: two folders")
        for folder in folders.values():
            self.assertTrue(folder.is_dir())
            self.assertEqual(folder.name, "round-1")
            self.assertTrue(str(folder).startswith(str(run_dir / "targets")))


class RunPointers(unittest.TestCase):
    def test_last_and_second_last_run_and_explicit_id_all_find_the_run(self):
        env = Env()
        first = env.start([{"path": "t.py", "tests": ["test_a"]}])["run_id"]
        second = env.start([{"path": "t.py", "tests": ["test_a"]}])["run_id"]
        third = env.start([{"path": "t.py", "tests": ["test_a"]}])["run_id"]
        self.assertEqual(env.cli("report", env.reviews, "上次", "--root", env.root)[1]["run_id"], third)
        self.assertEqual(env.cli("report", env.reviews, "上上次", "--root", env.root)[1]["run_id"], second)
        self.assertEqual(env.cli("report", env.reviews, first, "--root", env.root)[1]["run_id"], first)


class CoverageAndResume(unittest.TestCase):
    def test_missing_targets_are_listed_at_the_top_of_the_markdown(self):
        env = Env()
        out = env.start([{"path": "t.py", "tests": ["test_a", "test_b", "test_c"]}])
        t = targets_of(out)
        env.finish(t["t.py::test_a"]["folder"])
        env.finish(t["t.py::test_b"]["folder"])
        _, res = env.check(out["run_id"])
        cov = res["integrated"]["coverage"]
        self.assertEqual((cov["selected"], cov["with_result"], cov["ok"]), (3, 2, False))
        self.assertEqual([m["id"] for m in cov["missing"]], ["t.py::test_c"])
        self.assertEqual(cov["missing"][0]["next"], "locate")
        md = (env.reviews / "runs" / out["run_id"] / "integrated-report.md").read_text(encoding="utf-8")
        head = md.split("## 有問題的", 1)[0]
        self.assertIn("t.py::test_c", head, "missing target must be named before the first page content")

    def test_resume_touches_only_the_unfinished_targets(self):
        env = Env()
        out = env.start([{"path": "t.py", "tests": ["test_a", "test_b"]}])
        t = targets_of(out)
        done = Path(t["t.py::test_a"]["folder"])
        env.finish(done)
        before = (done / "ledger.json").read_bytes()
        _, res = env.check(out["run_id"])
        self.assertEqual(res["skipped"], ["t.py::test_a"])
        self.assertEqual([r["id"] for r in res["ran"]], ["t.py::test_b"])
        self.assertEqual((done / "ledger.json").read_bytes(), before)


class IntegratedReport(unittest.TestCase):
    def test_sorted_by_most_severe_then_count_with_pendings_apart(self):
        env = Env()
        out = env.start([{"path": "t.py", "tests": ["test_x", "test_y", "test_z"]}])
        t = targets_of(out)

        # test_x: a fail with evidence -> 嚴重
        jx = minimal("judgment")
        jx["take_right_thing"] = {"verdict": "fail", "reason": "拿的是佔位字串", "evidence": ["t.py:3"], "evidence_kind": "direct"}
        env.finish(t["t.py::test_x"]["folder"], judgment=jx)

        # test_y: only a problem the Agent recorded -> 輕
        ay = minimal("actual")
        ay["problems"] = [{"text": "某條路線追不下去", "where": "route"}]
        env.finish(t["t.py::test_y"]["folder"], actual=ay)

        # test_z: no issues, one pending -> shown under 待確認, not as a problem
        jz = minimal("judgment")
        jz["data_useful"] = {"verdict": "pending", "reason": "讀不出來", "evidence": [], "pending_reasons": [{"reason": "guess_not_run", "next_step": "跑測試確認"}]}
        env.finish(t["t.py::test_z"]["folder"], judgment=jz)

        _, res = env.check(out["run_id"])
        integrated = res["integrated"]
        self.assertEqual([x["id"] for x in integrated["targets"]],
                         ["t.py::test_x", "t.py::test_y", "t.py::test_z"])
        self.assertEqual(integrated["targets"][0]["severity"], "嚴重")
        self.assertEqual(integrated["targets"][1]["severity"], "輕")
        self.assertEqual(integrated["targets"][2]["issue_count"], 0)
        self.assertEqual(integrated["groups"][0]["code"], "t.py:3:take_right_thing")
        self.assertEqual(integrated["groups"][0]["severity"], "嚴重")
        self.assertEqual(integrated["pending"][0]["target"], "t.py::test_z")
        self.assertEqual(integrated["pending"][0]["check"], "data_useful")
        self.assertEqual(integrated["meta"]["model"], "test-model")
        self.assertEqual(integrated["meta"]["run_mode"], "one_agent")
        self.assertEqual(integrated["meta"]["agents"], 1)
        self.assertIn("warnings", integrated)

    def test_five_answers_come_first(self):
        env = Env()
        out = env.start([{"path": "t.py", "tests": ["test_x"]}])
        env.finish(targets_of(out)["t.py::test_x"]["folder"])
        _, res = env.check(out["run_id"])
        self.assertEqual(len(res["integrated"]["answers"]["lines"]), 5)


class BatchQuery(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.out = self.env.start([{"path": "t.py", "tests": ["test_a"]}])
        self.env.finish(targets_of(self.out)["t.py::test_a"]["folder"])
        self.env.check(self.out["run_id"])

    def test_default_returns_exactly_four_columns(self):
        _, res = self.env.cli("query", self.env.reviews, self.out["run_id"], '{"select":["*"]}')
        self.assertEqual(res["schema_version"], schema.SCHEMA_VERSION)
        self.assertEqual(len(res["rows"]), 1)
        self.assertEqual(set(res["rows"][0]), {"target", "status", "result", "severity"})

    def test_named_fields_only(self):
        _, res = self.env.cli("query", self.env.reviews, self.out["run_id"],
                              '{"select":["t.py::test_a"],"fields":["target","issue_count"]}')
        self.assertEqual(res["rows"], [{"target": "t.py::test_a", "issue_count": 0}])

    def test_unknown_field_is_refused(self):
        code, res = self.env.cli("query", self.env.reviews, self.out["run_id"],
                                 '{"select":["*"],"fields":["nope"]}')
        self.assertEqual(code, 2)
        self.assertIn("nope", res["error"])


class NoFixAdvice(unittest.TestCase):
    def test_no_form_or_report_field_asks_for_a_fix(self):
        banned = ("fix", "suggest", "修", "建議")
        for model in schema.FORMS.values():
            for field in model.model_fields:
                self.assertFalse(any(b in field.lower() for b in banned), field)
        env = Env()
        out = env.start([{"path": "t.py", "tests": ["test_a"]}])
        env.finish(targets_of(out)["t.py::test_a"]["folder"])
        _, res = env.check(out["run_id"])
        for key in res["integrated"]:
            self.assertFalse(any(b in key.lower() for b in banned), key)


if __name__ == "__main__":
    unittest.main()
