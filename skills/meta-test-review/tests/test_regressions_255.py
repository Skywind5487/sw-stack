"""Regression tests (false-pass paths in the read-only Meta-test).

Mechanical defects are tested here with scripted answers. Whether a real
reviewing Agent judges semantics correctly is NOT tested here (see
acceptance gate: needs real isolated reviewer runs).
"""
import copy
import json
import unittest
from pathlib import Path

import test_meta_test_review as B
from test_meta_test_review import A1, A2, B1, B2, B3, B4, B5, D, done, finding, ln, step


def clone(x):
    return copy.deepcopy(x)


class Regress255(B.CLITest):
    def status_of(self, name):
        return self.state()["records"][name]["status"]

    # F01 ---------------------------------------------------------------
    def test_f01_shared_line_extra_route_is_judged_by_agent_not_auto_passed(self):
        self.start()
        shared = clone(B2)
        shared["output"]["routes"][1] = {
            "id": "R2", "from_line": ln("assert pad <= PAD_LIMIT")["line"],
            "steps": [step("多出來的資料與必要資料共用同一行", "pad = pad_of(box, image)")],
            "endpoint": {"kind": "other", "ref": ln("boxes = detect_boxes(image)"), "description": "x"}}
        for name, payload in [("A1", A1), ("A2", A2), ("B1", B1), ("B2", shared), ("B3", B3), ("B4", B4), ("B5", B5)]:
            self.answer(name, payload)
        self.assertEqual(self.state()["C"]["extra_routes"], [])  # line overlap hides the route
        self.assertNotIn("D6", self.state()["records"])  # old code auto-passed here
        bad = {"verdict": "fail", "reason": "R2 是不該看的資料", "evidence": ["B2 R2"],
               "findings": [finding("6", "R2 多出來")],
               "extras": [{"route_id": "R1", "classification": "needed_by_spec", "needed_id": "N1", "why": "x"},
                          {"route_id": "R2", "classification": "spec_silent", "why": "Spec 沒提"}]}
        self.answer("D6", done(bad))
        self.assertEqual(self.state()["records"]["D6"]["output"]["verdict"], "fail")

    def test_f01_d6_must_classify_every_route(self):
        self.through_b5()
        miss = clone(D["D6"])
        miss["extras"] = miss["extras"][:1]
        self.answer("D6", done(miss), ok=(2,))
        self.assertEqual(self.status_of("D6"), "undetermined")

    def test_f01_d6_unclear_cannot_pass(self):
        self.through_b5()
        d6 = clone(D["D6"])
        d6["extras"][1] = {"route_id": "R2", "classification": "unclear", "why": "不確定"}
        self.answer("D6", done(d6), ok=(2,))
        self.assertEqual(self.status_of("D6"), "undetermined")

    def test_f01_d5_covers_all_needed_and_used_needs_route(self):
        self.through_b5()
        bad = clone(D["D5"])
        bad["usages"][0]["route_ids"] = []
        self.answer("D5", done(bad), ok=(2,))
        self.assertEqual(self.status_of("D5"), "undetermined")

    def test_f01_line_overlap_alone_no_longer_fails_or_passes(self):
        # N4 has no line (B3 said so): that mechanical fail stays. But a datum whose
        # line is not on any route is only a hint now, no automatic finding.
        for st in ("A1", "A2", "B1", "B2", "B3", "B4", "B5"):
            pass
        self.through_b5()
        self.assertIn("obtained_not_used", self.state()["C"])
        for name in ["D1", "D3", "D4", "D5", "D6", "D7", "D8", "DW"]:
            self.answer(name, done(D[name]))
        _, rep = self.report()
        self.assertFalse([f for f in rep["findings"] if f["step"] == "C" and f["question"] == "5"])

    # F02 ---------------------------------------------------------------
    def test_f02_unclear_in_any_d_field_blocks_pass(self):
        cases = {
            "D1": lambda o: o["endpoints"][0].update(acceptable="unclear"),
            "D3": lambda o: o.update(gold_matches_expected="unclear"),
            "D4": lambda o: o["comparisons"][0].update(same_as_spec="unclear"),
            "D5": lambda o: o["usages"][0].update(used="unclear"),
            "D7": lambda o: o["checks"][0].update(acceptable="unclear"),
            "D8": lambda o: o["any_sub_fail_makes_fail"].update(answer="unclear"),
        }
        good = {
            "D1": {"endpoints": [{"route_id": "R1", "acceptable": "yes", "why": "w"},
                                 {"route_id": "R2", "acceptable": "yes", "why": "w"}]},
            "D3": {"gold_path": D["D3"]["gold_path"], "observed_path": D["D3"]["observed_path"],
                   "expected_vs_actual_gold": "同", "gold_matches_expected": "yes",
                   "expected_vs_actual_observed": "同", "observed_matches_expected": "yes",
                   "paths_influence_each_other": "no"},
            "D4": {"comparisons": [{"sub_item_id": "S1", "same_as_spec": "yes", "difference": ""},
                                   {"sub_item_id": "S2", "same_as_spec": "yes", "difference": ""}]},
            "D5": {"usages": [{"needed_id": n, "used": "yes", "route_ids": ["R1"], "why": "w"} for n in ("N1", "N2", "N3", "N4")]},
            "D7": {"checks": [{"needed_id": n, "acceptable": "yes", "why": "w"} for n in ("N1", "N2", "N3", "N4")]},
            "D8": {"same_as_spec_merge": "yes",
                   "any_sub_fail_makes_fail": {"answer": "yes", "why": "w"},
                   "skipped_or_undetermined_counted_as_pass": {"answer": "no", "why": "w"},
                   "zero_sub_conclusions_pass": {"answer": "no", "why": "w"},
                   "sub_item_left_out": {"answer": "no", "why": "w"}},
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                self.tearDown(); self.setUp()
                self.through_b5()
                o = {"verdict": "pass", "reason": "r", "evidence": ["e"], "findings": [], **clone(good[name])}
                # sanity: the all-supportive version is accepted
                self.answer(name, done(o))
                self.assertEqual(self.state()["records"][name]["output"]["verdict"], "pass")
                self.tearDown(); self.setUp()
                self.through_b5()
                mutate(o)
                self.answer(name, done(o), ok=(2,))
                self.assertEqual(self.status_of(name), "undetermined")

    def test_f02_dw_unclear_blocks_pass(self):
        self.through_b5()
        dw = clone(D["DW"])
        dw.update(verdict="pass", findings=[])
        dw["applications"][0]["x_holds"] = "unclear"
        self.answer("DW", done(dw), ok=(2,))
        self.assertEqual(self.status_of("DW"), "undetermined")

    # F03 ---------------------------------------------------------------
    def test_f03_dw_cannot_overwrite_locked_fail_case(self):
        self.through_b5()
        dw = clone(D["DW"])
        for a in dw["applications"]:  # make the answers internally consistent...
            if a["case_id"].endswith("-t2"):  # ...but S1-t2 is locked spec_expects=fail
                a["x_holds"], a["s_holds"] = "yes", "yes"
            else:
                a["x_holds"] = a["s_holds"]
        dw.update(verdict="pass", findings=[])
        self.answer("DW", done(dw), ok=(2,))
        self.assertEqual(self.status_of("DW"), "undetermined")
        self.assertIn("A2 鎖住", " ".join(self.state()["records"]["DW"]["evidence"]))

    def test_f03_metamorphic_needs_paired_values_and_detects_x_change(self):
        self.through_b5()
        dw = clone(D["DW"])
        for a in dw["applications"]:
            if a["case_id"] == "S1-me":
                del a["x_holds_after"]
        self.answer("DW", done(dw), ok=(2,))
        self.assertEqual(self.status_of("DW"), "undetermined")

    def test_f03_metamorphic_x_change_breaks_warrant(self):
        self.through_b5()
        dw = clone(D["DW"])
        for a in dw["applications"]:
            if a["case_id"] == "S1-me":
                a["x_holds_after"] = "no"  # X flips though Spec is unchanged
        dw.update(verdict="pass", findings=[])
        self.answer("DW", done(dw), ok=(2,))
        self.assertEqual(self.status_of("DW"), "undetermined")

    # F04 ---------------------------------------------------------------
    def test_f04_report_rejects_target_modified_after_last_submit(self):
        tmp_target = Path(self.tmp.name) / "t.py"
        tmp_target.write_text(B.PAD.read_text(encoding="utf-8"), encoding="utf-8")
        self.start(tmp_target)
        for name, payload in [("A1", A1), ("A2", A2), ("B1", B1), ("B2", B2), ("B3", B3), ("B4", B4), ("B5", B5)]:
            self.answer(name, payload)
        for name in ["D1", "D3", "D4", "D5", "D6", "D7", "D8", "DW"]:
            self.answer(name, done(D[name]))
        tmp_target.write_text(tmp_target.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
        code, rep = self.report()
        self.assertFalse(rep["current_matches_reviewed"])
        self.assertIn(rep["result"], ("fail", "undetermined"))
        self.assertTrue(any("被改" in o["reason"] for o in rep["undetermined"]))
        self.assertEqual(rep["reviewed"]["target_sha256"], self.state()["target_sha"])

    def test_f04_report_records_reviewed_hashes(self):
        self.through_b5()
        _, rep = self.report()
        self.assertTrue(rep["current_matches_reviewed"])
        self.assertEqual(rep["reviewed"]["spec_sha256"], self.state()["spec_sha"])

    # F05 ---------------------------------------------------------------
    def submit_as(self, name, payload, reviewer, ok=(0,)):
        self.cli("next", "--run", str(self.run_dir))
        f = Path(self.tmp.name) / f"{name}.json"
        payload = {**payload, "context_declaration": "fresh"}
        f.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return self.cli("submit", "--run", str(self.run_dir), name, str(f), "--reviewer", reviewer, ok=ok)

    def test_f05_reused_reviewer_across_gold_and_observed_is_rejected(self):
        self.start()
        self.submit_as("A1", A1, "ctx-1")
        self.submit_as("A2", A2, "ctx-1")
        self.submit_as("B1", B1, "ctx-1", ok=(2,))
        self.assertEqual(self.status_of("B1"), "undetermined")

    def test_f05_fresh_reviewers_are_recorded_and_report_states_limits(self):
        self.start()
        self.submit_as("A1", A1, "ctx-A")
        self.submit_as("A2", A2, "ctx-A")
        self.submit_as("B1", B1, "ctx-B")
        self.cli("panic", "--run", str(self.run_dir), "--step", "B2", "--kind", "cannot_continue",
                 "--reason", "stop", "--evidence", "x")
        _, rep = self.report()
        self.assertEqual(rep["isolation"]["reviewers"]["B1"], "ctx-B")
        self.assertIn("執行器", rep["isolation"]["guarantee"])

    def test_f05_no_reviewer_ids_is_stated_not_claimed(self):
        self.through_b5()
        _, rep = self.report()
        self.assertFalse(rep["isolation"]["declared_for_all_A_B_steps"])

    # F06 ---------------------------------------------------------------
    def test_f06_b1_conclusion_without_route_is_rejected(self):
        self.start()
        two = clone(B1)
        two["output"]["conclusion_lines"].append(ln("for box in boxes:"))
        for name, payload in [("A1", A1), ("A2", A2), ("B1", two)]:
            self.answer(name, payload)
        self.answer("B2", B2, ok=(2,))  # B2 only traces the assert line
        self.assertEqual(self.status_of("B2"), "undetermined")

    # F07 ---------------------------------------------------------------
    def test_f07_mutation_and_metamorphic_required_or_justified(self):
        self.start()
        self.answer("A1", A1)
        bad = clone(A2)
        bad["output"]["items"][1].pop("not_applicable")
        self.answer("A2", bad, ok=(2,))
        self.assertEqual(self.status_of("A2"), "undetermined")

    def test_f07_empty_justification_rejected(self):
        self.start()
        self.answer("A1", A1)
        bad = clone(A2)
        bad["output"]["items"][1]["not_applicable"] = {"mutation": " ", "metamorphic": "x"}
        self.answer("A2", bad, ok=(2,))
        self.assertEqual(self.status_of("A2"), "undetermined")

    # downgrade / pledge ------------------------------------------------
    def test_two_agent_mode_requires_context_declaration(self):
        self.start()
        self.cli("next", "--run", str(self.run_dir))
        f = Path(self.tmp.name) / "a1.json"
        f.write_text(json.dumps(A1), encoding="utf-8")  # no declaration
        self.cli("submit", "--run", str(self.run_dir), "A1", str(f), ok=(2,))
        self.assertEqual(self.status_of("A1"), "undetermined")

    def test_seen_other_side_ends_the_run_early(self):
        self.start()
        self.answer("A1", A1)
        self.answer("A2", A2)
        self.cli("next", "--run", str(self.run_dir))
        f = Path(self.tmp.name) / "b1.json"
        f.write_text(json.dumps({**B1, "context_declaration": "seen_other_side"}), encoding="utf-8")
        self.cli("submit", "--run", str(self.run_dir), "B1", str(f), ok=(2,))
        self.assertTrue(self.state()["ended"])
        code, rep = self.report()
        self.assertEqual(rep["result"], "undetermined")

    def test_single_agent_is_explicit_downgrade_and_flagged(self):
        self.start(B.PAD, "--mode", "single-agent")
        for name, payload in [("A1", A1), ("A2", A2), ("B1", B1)]:
            f = Path(self.tmp.name) / f"{name}.json"
            self.cli("next", "--run", str(self.run_dir))
            f.write_text(json.dumps(payload), encoding="utf-8")  # no declaration needed
            self.cli("submit", "--run", str(self.run_dir), name, str(f), "--reviewer", "same")
        self.cli("panic", "--run", str(self.run_dir), "--step", "B2", "--kind", "cannot_continue",
                 "--reason", "stop", "--evidence", "x")
        _, rep = self.report()
        self.assertTrue(rep["isolation"]["degraded"])
        self.assertIn("降級", (self.run_dir / "report.md").read_text(encoding="utf-8"))

    def test_reconstructed_spec_is_labelled_and_needs_author(self):
        self.cli_start("--spec", str(B.SPEC), "--target", str(B.PAD),
                       "--spec-origin", "reconstructed", ok=(3,))
        self.start(B.PAD, "--spec-origin", "reconstructed", "--reconstructed-by", "context-agent")
        self.cli("panic", "--run", str(self.run_dir), "--step", "A1", "--kind", "cannot_continue",
                 "--reason", "stop", "--evidence", "x")
        _, rep = self.report()
        self.assertEqual(rep["isolation"]["spec_origin"], "reconstructed")
        self.assertIn("事後整理", (self.run_dir / "report.md").read_text(encoding="utf-8"))

    def test_describe_shows_docstring_and_comments_but_never_code(self):
        p = self.cli("describe", "--target", str(B.PAD))
        out = json.loads(p.stdout)
        text = json.dumps(out, ensure_ascii=False)
        self.assertNotIn("detect_boxes(image)", text)  # code line from the fixture
        self.assertNotIn("PAD_LIMIT = 0", text)

    def test_insufficient_context_rolls_back_as_undetermined(self):
        self.cli_start("--target", str(B.PAD), "--spec-origin", "reconstructed",
                       "--reconstructed-by", "ctx-agent", "--insufficient-context", "註解只寫了 test pad")
        code, rep = self.report()
        self.assertEqual((code, rep["result"]), (2, "undetermined"))
        self.assertIn("沒有人知道", rep["undetermined"][0]["reason"])
        self.cli("next", "--run", str(self.run_dir), ok=(0,))  # ended: no step is issued


    # follow-up review (c4da35b) ----------------------------------------
    def test_warrant_counterexample_even_when_both_sides_invariant(self):
        # Metamorphic case: X=yes before and after, S=no before and after. The relation
        # (S unchanged) holds, but X and S disagree in both states: warrant counterexample.
        self.through_b5()
        dw = clone(D["DW"])
        dw.update(verdict="pass", findings=[])
        for a in dw["applications"]:
            if a["case_id"].endswith("-t2"):
                a["x_holds"] = "no"  # make everything else consistent
            if a["case_id"] == "S1-me":
                a.update(x_holds="yes", x_holds_after="yes", s_holds="no", s_holds_after="no")
        self.answer("DW", done(dw), ok=(2,))
        self.assertEqual(self.status_of("DW"), "undetermined")
        self.assertIn("你自己的回答指出了問題", " ".join(self.state()["records"]["DW"]["evidence"]))

    def test_dw_prediction_needs_evidence(self):
        self.through_b5()
        dw = clone(D["DW"])
        dw["applications"][0]["evidence"] = []
        self.answer("DW", done(dw), ok=(2,))
        self.assertEqual(self.status_of("DW"), "undetermined")

    def test_b5_reviewer_must_differ_from_b3_b4_reviewer(self):
        self.start()
        self.submit_as("A1", A1, "ctx-A")
        self.submit_as("A2", A2, "ctx-A")
        self.submit_as("B1", B1, "ctx-B")
        self.submit_as("B2", B2, "ctx-B")
        self.submit_as("B3", B3, "ctx-C")
        self.submit_as("B4", B4, "ctx-C")
        self.submit_as("B5", B5, "ctx-C", ok=(2,))  # reused B3/B4 context leaks A info into B5
        self.assertEqual(self.status_of("B5"), "undetermined")

    def test_b5_fresh_reviewer_ok_and_declarations_are_retained(self):
        self.start()
        self.submit_as("A1", A1, "ctx-A")
        self.submit_as("A2", A2, "ctx-A")
        self.submit_as("B1", B1, "ctx-B")
        rec = self.state()["records"]["B1"]
        self.assertEqual((rec["reviewer"], rec["context_declaration"]), ("ctx-B", "fresh"))
        on_disk = json.loads((self.run_dir / "records" / "B1.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["context_declaration"], "fresh")

    def test_d3_observed_comparison_required_and_alternative_allowed(self):
        self.through_b5()
        bad = clone(D["D3"]); bad.pop("expected_vs_actual_observed")
        self.answer("D3", done(bad), ok=(2,))
        self.assertEqual(self.status_of("D3"), "undetermined")

    def test_d3_different_observed_needs_alternative_answer(self):
        self.through_b5()
        d3 = clone(D["D3"]); d3.pop("alternative_observed_satisfies_spec")
        self.answer("D3", done(d3), ok=(2,))
        self.assertEqual(self.status_of("D3"), "undetermined")

    def test_d3_alternative_path_satisfying_spec_can_pass(self):
        self.through_b5()
        d3 = {"verdict": "pass", "reason": "r", "evidence": ["e"], "findings": [],
              "gold_path": D["D3"]["gold_path"], "observed_path": D["D3"]["observed_path"],
              "expected_vs_actual_gold": "同", "gold_matches_expected": "yes",
              "expected_vs_actual_observed": "路徑不同但仍照 Spec 量框外墨跡", "observed_matches_expected": "no",
              "alternative_observed_satisfies_spec": "yes", "paths_influence_each_other": "no"}
        self.answer("D3", done(d3))
        self.assertEqual(self.state()["records"]["D3"]["output"]["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
