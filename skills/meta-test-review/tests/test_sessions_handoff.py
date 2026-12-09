"""Session layout , caller handoff receipt  and pinned reproducibility .

These tests drive the CLI only through its public commands. A run is ended with
`panic` so that no scripted reviewer answers are needed; what is tested is the
directory layout, the pins, the raw copies and the receipt, not review quality.
"""
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

import test_meta_test_review as B
from test_meta_test_review import A1


def _find_contract():
    """Standards' validator is a standalone tool, not part of this skill. Find it by env var
    (for an isolated candidate copy) or as a sibling skill in the maintained tree."""
    import os
    env = os.environ.get("STANDARDS_SCRIPTS")
    for base in ([Path(env)] if env else []):
        if (base / "workflow_contract.py").is_file():
            return base / "workflow_contract.py"
    return None


_path = _find_contract()
WC = None
if _path:
    _spec = importlib.util.spec_from_file_location("workflow_contract", _path)
    WC = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(WC)


class SessionTest(unittest.TestCase):
    # Borrow only the helpers; subclassing CLITest would re-run all of its tests here.
    setUp, tearDown, cli, cli_start, start, state, report = (
        B.CLITest.setUp, B.CLITest.tearDown, B.CLITest.cli, B.CLITest.cli_start, B.CLITest.start, B.CLITest.state, B.CLITest.report)

    def end_with_panic(self):
        self.cli("panic", "--run", str(self.run_dir), "--step", "A1", "--kind", "cannot_continue",
                 "--reason", "stop here", "--evidence", "none")

    def parent_ref(self, **over):
        ref = {"version": 1, "parent_session": "std-session-1", "parent_stage": "review", "parent_attempt": 1,
               "call_id": "call-0001", "input_sha256": "ab" * 32, "required_outputs": ["report", "report-md"],
               "result_type": "meta-test-review-verdict",
               "resume": ["python", "authoring.py", "next", "std-session-1"]}
        ref.update(over)
        f = Path(self.tmp.name) / "parent-ref.json"
        f.write_text(json.dumps(ref), encoding="utf-8")
        return ref, f


class SessionLayout(SessionTest):
    def test_start_creates_session_with_round_and_rejects_user_chosen_dir(self):
        self.start()
        sess = self.run_dir.parent.parent
        self.assertEqual(sess.parent, self.root)
        self.assertEqual(self.run_dir.name, "round-1")
        self.assertTrue((sess / "session.json").is_file())
        self.assertEqual(self.info["session"], sess.name)
        self.cli("start", "--spec", str(B.SPEC), "--target", str(B.PAD), "--run", str(Path(self.tmp.name) / "x"), ok=(2,))

    def test_session_dir_resolves_to_latest_round(self):
        self.start()
        sess = self.run_dir.parent.parent
        p = self.cli("status", "--run", str(sess))
        self.assertIn("下一步", p.stdout)

    def test_retry_needs_a_finished_round_and_keeps_old_round(self):
        self.start()
        sess = self.run_dir.parent.parent
        self.cli("retry", "--session", str(sess), ok=(3,))  # round-1 still open
        self.end_with_panic()
        p = self.cli("retry", "--session", str(sess))
        info = json.loads(p.stdout)
        self.assertEqual((info["round"], info["previous_round"]), (2, "round-1"))
        self.assertTrue((sess / "rounds" / "round-1" / "state.json").is_file())
        self.assertEqual(json.loads((sess / "session.json").read_text())["rounds"], ["round-1", "round-2"])
        self.assertEqual(self.state()["ended"]["status"], "undetermined")  # round-1 untouched
        r2 = json.loads((Path(info["run"]) / "state.json").read_text())
        self.assertIsNone(r2["ended"])
        self.assertEqual(r2["previous_round"], "round-1")


class PinnedFiles(SessionTest):
    def test_pins_cover_script_prompts_standards_and_inputs_are_copied(self):
        self.start()
        pins = json.loads((self.run_dir / "pins.json").read_text())
        for key in ("scripts/meta_test_review.py", "scripts/models.py", "SKILL.md", "prompts/A1.md",
                    "standards/4.md", "principles/reviewing-agent.md"):
            self.assertIn(key, pins["files"])
        self.assertEqual(pins["files"]["prompts/A1.md"],
                         hashlib.sha256((B.HERE.parent / "prompts" / "A1.md").read_bytes()).hexdigest())
        self.assertEqual((self.run_dir / "inputs" / "spec.md").read_bytes(), B.SPEC.read_bytes())
        self.assertEqual(list((self.run_dir / "inputs").glob("target*"))[0].read_bytes(), B.PAD.read_bytes())

    def test_changed_controller_bytes_end_the_run_as_undetermined(self):
        self.start()
        st = self.state()
        st["pins"]["digest"] = "0" * 64  # as if the prompts or script changed after start
        (self.run_dir / "state.json").write_text(json.dumps(st), encoding="utf-8")
        self.cli("next", "--run", str(self.run_dir), ok=(3,))
        code, rep = self.report()
        self.assertEqual((code, rep["result"]), (2, "undetermined"))
        self.assertIn("釘住", json.dumps(rep, ensure_ascii=False))

    def test_raw_submission_is_kept_exactly_and_hashed(self):
        self.start()
        self.cli("next", "--run", str(self.run_dir))
        f = Path(self.tmp.name) / "A1.json"
        raw = json.dumps({**B.done(A1), "context_declaration": "fresh"}, ensure_ascii=False, indent=3)
        f.write_text(raw, encoding="utf-8")
        self.cli("submit", "--run", str(self.run_dir), "A1", str(f), ok=(0, 2))
        kept = (self.run_dir / "submissions" / "A1.raw.json").read_bytes()
        self.assertEqual(kept, raw.encode())
        self.assertEqual(self.state()["records"]["A1"]["submission_sha256"], hashlib.sha256(kept).hexdigest())

    def test_report_names_the_pins(self):
        self.start()
        self.end_with_panic()
        _, rep = self.report()
        self.assertEqual(rep["pins"]["digest"], self.state()["pins"]["digest"])
        self.assertEqual(rep["session"], self.info["session"])


class ReceiptTests(SessionTest):
    def setUp(self):
        if WC is None:
            self.skipTest("找不到 Standards 的 workflow_contract.py；設 STANDARDS_SCRIPTS")
        super().setUp()

    def test_receipt_validates_with_standards_contract(self):
        ref, f = self.parent_ref()
        self.start(B.PAD, "--parent-ref", str(f))
        sess = self.run_dir.parent.parent
        self.assertEqual(json.loads((sess / "session.json").read_text())["parent_ref"]["bound_child_session"], sess.name)
        self.end_with_panic()
        self.report()
        receipt = json.loads((sess / "receipt.json").read_text())
        expected = {**{k: ref[k] for k in ("parent_session", "parent_stage", "parent_attempt", "input_sha256", "result_type")},
                    "child_session": sess.name, "producer": receipt["producer"],
                    "required_outputs": ref["required_outputs"]}
        got = WC.validate_receipt(receipt, expected, sess)
        self.assertEqual(got["verdict"], "unknown")
        self.assertEqual(receipt["resume"], ref["resume"])

    def test_tampered_report_breaks_the_receipt(self):
        ref, f = self.parent_ref()
        self.start(B.PAD, "--parent-ref", str(f))
        sess = self.run_dir.parent.parent
        self.end_with_panic()
        self.report()
        receipt = json.loads((sess / "receipt.json").read_text())
        (self.run_dir / "report.md").write_text("改過的報告", encoding="utf-8")
        expected = {**{k: ref[k] for k in ("parent_session", "parent_stage", "parent_attempt", "input_sha256", "result_type")},
                    "child_session": sess.name, "producer": receipt["producer"], "required_outputs": ref["required_outputs"]}
        with self.assertRaisesRegex(ValueError, "digest"):
            WC.validate_receipt(receipt, expected, sess)

    def test_receipt_for_another_call_is_rejected(self):
        ref, f = self.parent_ref()
        self.start(B.PAD, "--parent-ref", str(f))
        sess = self.run_dir.parent.parent
        self.end_with_panic()
        self.report()
        receipt = json.loads((sess / "receipt.json").read_text())
        expected = {**{k: ref[k] for k in ("parent_session", "parent_stage", "parent_attempt", "result_type")},
                    "input_sha256": "cd" * 32, "child_session": sess.name, "producer": receipt["producer"],
                    "required_outputs": ref["required_outputs"]}
        with self.assertRaisesRegex(ValueError, "input_sha256"):
            WC.validate_receipt(receipt, expected, sess)

    def test_bad_parent_ref_is_refused_before_any_session_work(self):
        _, f = self.parent_ref(result_type="something-else")
        self.cli_start("--spec", str(B.SPEC), "--target", str(B.PAD), "--parent-ref", str(f), ok=(3,))
        _, f = self.parent_ref(call_id="")
        self.cli_start("--spec", str(B.SPEC), "--target", str(B.PAD), "--parent-ref", str(f), ok=(3,))
        _, f = self.parent_ref(required_outputs=["verdict-file"])
        self.cli_start("--spec", str(B.SPEC), "--target", str(B.PAD), "--parent-ref", str(f), ok=(3,))

    def test_standalone_run_has_no_receipt(self):
        self.start()
        self.end_with_panic()
        self.report()
        self.assertFalse((self.run_dir.parent.parent / "receipt.json").exists())


if __name__ == "__main__":
    unittest.main()
