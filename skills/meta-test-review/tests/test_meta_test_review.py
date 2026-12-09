"""Controller tests for the read-only Meta-test CLI.

The scripted answers stand in for a reviewing Agent on the OCR pad example
. They test the CLI's order, visibility, mechanical
checks and merge; they do not test whether an Agent reads correctly.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "scripts" / "meta_test_review.py"
FIX = HERE / "fixtures"
SPEC = FIX / "ocr_spec.md"
PAD = FIX / "target_pad.py"

sys.path.insert(0, str(HERE.parent / "scripts"))
import meta_test_review as T  # noqa: E402

PAD_LINES = PAD.read_text(encoding="utf-8").splitlines()


def ln(fragment: str) -> dict:
    for i, line in enumerate(PAD_LINES, 1):
        if fragment in line:
            return {"line": i, "text": fragment}
    raise AssertionError(fragment)


def step(desc, fragment):
    return {"kind": "line", "ref": ln(fragment), "description": desc}


def done(output):
    return {"status": "done", "output": output}


A1 = done({
    "spec_quote": "文字框的四個邊都要貼著文字的墨跡，每一邊與墨跡的距離不超過 3 像素。",
    "sub_items": [
        {"id": "S1", "text": "每一邊與墨跡距離不超過 3 像素", "spec_quote": "每一邊與墨跡的距離不超過 3 像素"},
        {"id": "S2", "text": "文字框不可縮進字裡，墨跡不可露在框外", "spec_quote": "墨跡不可以露在文字框外"},
    ],
})


def cases(prefix):
    return [
        {"id": f"{prefix}-ht", "kind": "happy_true", "description": "框完全貼著字", "spec_expects": "pass"},
        {"id": f"{prefix}-he", "kind": "happy_error", "description": "框整個偏到旁邊", "spec_expects": "fail"},
        {"id": f"{prefix}-t1", "kind": "type1", "description": "斜字的框照斜度貼緊", "spec_expects": "pass"},
        {"id": f"{prefix}-t2", "kind": "type2", "description": "文字框縮進字裡面", "spec_expects": "fail"},
    ]


A2 = done({
    "items": [
        {
            "sub_item_id": "S1",
            "needed_data": [{"id": "N1", "description": "每個文字框四邊座標"}, {"id": "N2", "description": "框內墨跡的範圍"}],
            "pass_criterion": {"text": "每邊距離 ≤ 3 像素", "spec_quote": "不超過 3 像素"},
            "expected_gold": {"kind": "spec", "description": "3 像素來自 Spec 第 2 節"},
            "expected_observed": {"how_obtained": "跑真的 OCR 拿框，從圖片量墨跡", "how_tested": "逐框逐邊比距離"},
            "cases": cases("S1") + [
                {"id": "S1-mu", "kind": "mutation", "description": "把門檻改成 9", "spec_expects": "fail"},
                {"id": "S1-me", "kind": "metamorphic", "description": "整張圖平移", "spec_expects": "unchanged"},
            ],
        },
        {
            "sub_item_id": "S2",
            "needed_data": [{"id": "N3", "description": "每個文字框四邊座標"}, {"id": "N4", "description": "框外是否還有同一段字的墨跡"}],
            "pass_criterion": {"text": "框外沒有墨跡", "spec_quote": "墨跡不可以露在文字框外"},
            "expected_gold": {"kind": "spec", "description": "Spec 第 2 節：墨跡不可露在框外"},
            "expected_observed": {"how_obtained": "量整段字的墨跡，不只框內", "how_tested": "檢查框外墨跡像素數為 0"},
            "cases": cases("S2"),
            "not_applicable": {"mutation": "Spec 沒有門檻可改", "metamorphic": "Spec 沒有不變性要求"},
        },
    ],
    "merge_rule": {"text": "兩條都過才過", "uses_default": True},
})

B1 = done({"conclusion_lines": [ln("assert pad <= PAD_LIMIT")]})

B2 = done({"routes": [
    {"id": "R1", "from_line": ln("assert pad <= PAD_LIMIT")["line"],
     "steps": [step("pad 來自 pad_of", "pad = pad_of(box, image)"),
               step("pad_of 用框和框內墨跡算", "return max(0, min("),
               step("框內墨跡", "ink = ink_bbox(image, box)"),
               step("框來自 OCR", "boxes = detect_boxes(image)")],
     "endpoint": {"kind": "real_object", "ref": ln("boxes = detect_boxes(image)"), "description": "真的叫 OCR"}},
    {"id": "R2", "from_line": ln("assert pad <= PAD_LIMIT")["line"],
     "steps": [],
     "endpoint": {"kind": "hard_coded", "ref": ln("PAD_LIMIT = 0"), "description": "寫死的門檻 0"}},
]})

B3 = done({"obtained": [
    {"needed_id": "N1", "ref": ln("boxes = detect_boxes(image)"), "note": "框"},
    {"needed_id": "N2", "ref": ln("ink = ink_bbox(image, box)"), "note": "只量框內墨跡"},
    {"needed_id": "N3", "ref": ln("boxes = detect_boxes(image)"), "note": "框"},
    {"needed_id": "N4", "note": "沒有：只量了框內墨跡，框外沒量"},
]})

B4 = done({"handling": [
    {"needed_id": "N1", "refs": [ln("for box in boxes:")], "result": "pass", "description": "沒有框時迴圈不跑，直接過"},
    {"needed_id": "N2", "result": "unhandled", "description": "沒寫"},
    {"needed_id": "N3", "refs": [ln("for box in boxes:")], "result": "pass", "description": "同 N1"},
    {"needed_id": "N4", "result": "unhandled", "description": "根本沒拿"},
]})

B5 = done({
    "criterion": {"text": "每個框的 pad ≤ 0 就過", "refs": [ln("assert pad <= PAD_LIMIT"), ln("PAD_LIMIT = 0")]},
    "merge": {"text": "迴圈逐框 assert；沒有框時直接過", "refs": [ln("for box in boxes:")]},
    "gold_actual": {"source_description": "寫死 0，沒有註明出處", "steps": [step("門檻", "PAD_LIMIT = 0")]},
})


def finding(q, reason, lines=()):
    return {"question": q, "reason": reason, "gold": "見 A2", "observed": "見 B 段", "target_lines": list(lines), "links": ["A2"]}


D = {
    "D1": {"verdict": "fail", "reason": "門檻寫死且無出處", "evidence": ["B2 R2"],
           "findings": [finding("1", "PAD_LIMIT 寫死無出處", [ln("PAD_LIMIT = 0")["line"]])],
           "endpoints": [{"route_id": "R1", "acceptable": "yes", "why": "真的 OCR"},
                         {"route_id": "R2", "acceptable": "no", "why": "寫死且無出處"}]},
    "D3": {"verdict": "fail", "reason": "gold 跟預想不符", "evidence": ["A2 expected_gold", "B5 gold_actual"],
           "findings": [finding("independence", "gold 應來自 Spec 的 3 像素，實際寫死 0")],
           "gold_path": [step("門檻", "PAD_LIMIT = 0")],
           "observed_path": [step("框", "boxes = detect_boxes(image)")],
           "expected_vs_actual_gold": "預想 3（Spec），實際 0（寫死）",
           "gold_matches_expected": "no",
           "expected_vs_actual_observed": "預想真的 OCR 加量框外墨跡，實際只量框內",
           "observed_matches_expected": "no", "alternative_observed_satisfies_spec": "no",
           "paths_influence_each_other": "no"},
    "D4": {"verdict": "fail", "reason": "代理指標沒配套", "evidence": ["A2 S1", "B5 criterion"],
           "findings": [finding("4", "pad 被截在 0 以上，縮進字裡也是 0")],
           "comparisons": [{"sub_item_id": "S1", "same_as_spec": "no", "difference": "pad≤0 而非每邊≤3"},
                           {"sub_item_id": "S2", "same_as_spec": "no", "difference": "沒檢查框外墨跡"}]},
    "D5": {"verdict": "fail", "reason": "N4 沒被用到", "evidence": ["B3 N4"],
           "findings": [finding("5", "框外墨跡沒流進結論")],
           "usages": [{"needed_id": "N1", "used": "yes", "route_ids": ["R1"], "why": "框"},
                      {"needed_id": "N2", "used": "yes", "route_ids": ["R1"], "why": "墨跡"},
                      {"needed_id": "N3", "used": "yes", "route_ids": ["R1"], "why": "框"},
                      {"needed_id": "N4", "used": "no", "why": "沒拿"}]},
    "D6": {"verdict": "pass", "reason": "R2 是門檻，Spec 有提", "evidence": ["B2 R2"],
           "extras": [{"route_id": "R1", "classification": "needed_by_spec", "needed_id": "N1", "why": "框與墨跡"},
                      {"route_id": "R2", "classification": "spec_mentions", "spec_quote": "不超過 3 像素", "why": "門檻"}]},
    "D7": {"verdict": "fail", "reason": "沒拿到框時判過", "evidence": ["B4 N1"],
           "findings": [finding("7", "OCR 回傳空清單時直接過", [ln("for box in boxes:")["line"]])],
           "checks": [{"needed_id": n, "acceptable": "no" if n in ("N1", "N3") else "unclear", "why": "見 B4"} for n in ("N1", "N2", "N3", "N4")]},
    "D8": {"verdict": "fail", "reason": "零個小結論也過", "evidence": ["B5 merge"],
           "findings": [finding("8", "沒有框時判過")],
           "same_as_spec_merge": "no",
           "any_sub_fail_makes_fail": {"answer": "yes", "why": "assert"},
           "skipped_or_undetermined_counted_as_pass": {"answer": "no", "why": "無跳過"},
           "zero_sub_conclusions_pass": {"answer": "yes", "why": "空迴圈"},
           "sub_item_left_out": {"answer": "yes", "why": "S2 沒檢查"}},
    "DW": {"verdict": "fail", "reason": "warrant 被 S1-t2 推翻", "evidence": ["A2 S1-t2"],
           "findings": [finding("warrant", "文字框縮進字裡 pad 也是 0")],
           "warrant": "因為每個框 pad ≤ 0，所以文字框貼緊文字",
           "applications": [
               {"case_id": c["id"], "x_holds": x, "s_holds": s_, "why": "見例子", "evidence": ["B3", "B5"],
                **({"x_holds_after": x, "s_holds_after": s_} if c["spec_expects"] == "unchanged" else {})}
               for item in A2["output"]["items"] for c in item["cases"]
               for x, s_ in [{"ht": ("yes", "yes"), "he": ("no", "no"), "t1": ("yes", "yes"), "t2": ("yes", "no"),
                              "mu": ("no", "no"), "me": ("yes", "yes")}[c["id"].split("-")[1]]]
           ]},
}


class CLITest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "sessions"
        self.run_dir = Path(self.tmp.name) / "unstarted"

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, ok=(0,)):
        p = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True)
        if p.returncode not in ok:
            self.fail(f"{args} → {p.returncode}\n{p.stdout}\n{p.stderr}")
        return p

    def cli_start(self, *args, ok=(0,)):
        """start prints JSON; the round directory comes from it (the caller never picks one)."""
        p = self.cli("start", "--sessions-root", str(self.root), *args, ok=ok)
        try:
            info = json.loads(p.stdout)
        except ValueError:
            return p
        self.info = info
        self.run_dir = Path(info["run"])
        return p

    def start(self, target=PAD, *extra):
        self.cli_start("--spec", str(SPEC), "--target", str(target), *extra)

    def answer(self, name, payload, ok=(0,)):
        self.cli("next", "--run", str(self.run_dir), *(["--item", name] if name.startswith("D") else []))
        f = Path(self.tmp.name) / f"{name}.json"
        if not name.startswith("D") and "context_declaration" not in payload and payload.get("status") == "done":
            payload = {**payload, "context_declaration": "fresh"}
        f.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return self.cli("submit", "--run", str(self.run_dir), name, str(f), ok=ok)

    def through_b5(self):
        self.start()
        for name, payload in [("A1", A1), ("A2", A2), ("B1", B1), ("B2", B2), ("B3", B3), ("B4", B4), ("B5", B5)]:
            self.answer(name, payload)

    def state(self):
        return json.loads((self.run_dir / "state.json").read_text(encoding="utf-8"))

    def report(self):
        p = self.cli("report", "--run", str(self.run_dir), ok=(0, 1, 2))
        return p.returncode, json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))

    # ---------------------------------------------------------------

    def test_pad_example_fails_with_reasons(self):
        self.through_b5()
        c = self.state()["C"]
        self.assertEqual(c["needed_not_obtained"], ["N4"])
        self.assertEqual(c["extra_routes"], ["R2"])
        for name in ["D1", "D3", "D4", "D5", "D6", "D7", "D8", "DW"]:
            self.answer(name, done(D[name]))
        code, rep = self.report()
        self.assertEqual((code, rep["result"]), (1, "fail"))
        qs = {f["question"] for f in rep["findings"]}
        self.assertTrue({"1", "2", "4", "5", "7", "8", "warrant", "independence"} <= qs, qs)
        self.assertTrue(all(f["reason"] for f in rep["findings"]))

    def test_observed_steps_cannot_see_stage_a(self):
        for st in T.BLIND_TO_A:
            self.assertFalse([n for n in T.INPUTS[st] if n.startswith("A")], st)
        self.assertEqual([n for n in T.INPUTS["B3"] if n.startswith("A")], ["A2.needed"])

    def test_b3_packet_has_only_needed_data(self):
        self.start()
        for name, payload in [("A1", A1), ("A2", A2), ("B1", B1), ("B2", B2)]:
            self.answer(name, payload)
        p = self.cli("next", "--run", str(self.run_dir))
        packet = json.loads(p.stdout)
        text = json.dumps(packet["inputs"], ensure_ascii=False)
        self.assertIn("N4", text)
        for leak in ("pass_criterion", "cases", "expected_gold", "不超過 3 像素"):
            self.assertNotIn(leak, text)
        shown = self.state()["issued"]["B3"]["shown"]
        self.assertEqual([s["name"] for s in shown], ["target", "A2.needed"])

    def test_wrong_line_text_makes_step_undetermined_and_ends(self):
        self.start()
        self.answer("A1", A1)
        self.answer("A2", A2)
        bad = done({"conclusion_lines": [{"line": ln("assert pad <= PAD_LIMIT")["line"], "text": "assert ok"}]})
        self.answer("B1", bad, ok=(2,))
        st = self.state()
        self.assertEqual(st["records"]["B1"]["status"], "undetermined")
        self.assertTrue(st["ended"])
        code, rep = self.report()
        self.assertEqual(rep["result"], "undetermined")

    def test_spec_quote_must_exist(self):
        self.start()
        bad = json.loads(json.dumps(A1))
        bad["output"]["sub_items"][0]["spec_quote"] = "Spec 裡沒有這句"
        self.answer("A1", bad, ok=(2,))
        self.assertEqual(self.state()["records"]["A1"]["status"], "undetermined")

    def test_verdict_contradicting_own_answers_is_rejected(self):
        self.through_b5()
        lying = json.loads(json.dumps(D["DW"]))
        lying["verdict"], lying["findings"] = "pass", []
        self.answer("DW", done(lying), ok=(2,))
        self.assertEqual(self.state()["records"]["DW"]["status"], "undetermined")

    def test_missing_docstring_fails_at_start(self):
        self.start(FIX / "target_no_doc.py")
        code, rep = self.report()
        self.assertEqual((code, rep["result"]), (1, "fail"))

    def test_exit_needs_reason_and_evidence(self):
        self.start()
        self.answer("A1", {"status": "fail"}, ok=(2,))
        self.assertEqual(self.state()["records"]["A1"]["reason"], "審查 Agent 的輸出不合格")

    def test_panic_cannot_continue_is_undetermined(self):
        self.start()
        self.cli("panic", "--run", str(self.run_dir), "--step", "A1", "--kind", "cannot_continue",
                 "--reason", "Spec 第 2 節自相矛盾", "--evidence", "第 2 節")
        code, rep = self.report()
        self.assertEqual((code, rep["result"]), (2, "undetermined"))

    def test_panic_target_defect_is_fail(self):
        self.start()
        self.answer("A1", A1)
        self.cli("panic", "--run", str(self.run_dir), "--step", "B1", "--kind", "target_defect",
                 "--reason", "Target Test 根本沒叫 OCR", "--evidence", "全檔沒有 detect_boxes")
        code, rep = self.report()
        self.assertEqual((code, rep["result"]), (1, "fail"))

    def test_target_changed_mid_run(self):
        tmp_target = Path(self.tmp.name) / "t.py"
        tmp_target.write_text(PAD.read_text(encoding="utf-8"), encoding="utf-8")
        self.start(tmp_target)
        self.answer("A1", A1)
        tmp_target.write_text(PAD.read_text(encoding="utf-8").replace("PAD_LIMIT = 0", "PAD_LIMIT = 9"), encoding="utf-8")
        self.cli("next", "--run", str(self.run_dir), ok=(3,))
        self.assertEqual(self.state()["ended"]["status"], "undetermined")

    def test_missing_judgments_never_pass(self):
        self.assertEqual(T.merge([]), "undetermined")
        self.assertEqual(T.merge(["pass", "undetermined"]), "undetermined")
        self.assertEqual(T.merge(["pass", "fail", "undetermined"]), "fail")
        self.assertEqual(T.merge(["pass", "pass"]), "pass")

    def test_order_is_enforced(self):
        self.start()
        self.cli("next", "--run", str(self.run_dir), "--item", "D1", ok=(3,))
        f = Path(self.tmp.name) / "b1.json"
        f.write_text(json.dumps(B1), encoding="utf-8")
        self.cli("submit", "--run", str(self.run_dir), "B1", str(f), ok=(3,))


if __name__ == "__main__":
    unittest.main()
