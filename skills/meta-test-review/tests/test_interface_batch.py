"""JSON interface , thin SKILL.md , batch runtime and Git provenance.

Scripted answers stand in for reviewing Agents (the same OCR pad example as the other
controller tests). They test the runtime: what is printed, how steps are grouped and
routed, and that no path around the single submit core can change a verdict. They do
not test whether an Agent reads correctly.
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_meta_test_review as B

SKILL = B.HERE.parent
AB = {"A1": B.A1, "A2": B.A2, "B1": B.B1, "B2": B.B2, "B3": B.B3, "B4": B.B4, "B5": B.B5}


def answer_for(step: str) -> dict:
    if step in AB:
        return {**AB[step], "context_declaration": "fresh"}
    return B.done(B.D[step])


class Base(unittest.TestCase):
    # Borrow only the shared helpers; subclassing B.CLITest would re-run all of its tests here.
    tearDown, cli = B.CLITest.tearDown, B.CLITest.cli

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "sessions"
        self.tmp_path = Path(self.tmp.name)

    def js(self, p) -> dict:
        return json.loads(p.stdout)  # fails unless stdout is exactly one JSON value

    def write(self, name: str, obj) -> Path:
        f = self.tmp_path / name
        f.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return f

    def start_session(self, *extra, target=B.PAD) -> dict:
        p = self.cli("start", "--sessions-root", str(self.root), "--spec", str(B.SPEC), "--target", str(target), *extra)
        return self.js(p)

    def state_of(self, run) -> dict:
        return json.loads((Path(run) / "state.json").read_text(encoding="utf-8"))

    # batch helpers
    def batch_next(self, starts=0, sessions=(), ok=(0,), **policy):
        req = {"version": 1, "select": {}, "policy": policy}
        if starts:
            req["select"]["start"] = [{"spec": str(B.SPEC), "target": str(B.PAD)} for _ in range(starts)]
        if sessions:
            req["select"]["sessions"] = [str(s) for s in sessions]
        if "packets" in policy:
            req["output"] = {"packets": req["policy"].pop("packets")}
        f = self.write("request.json", req)
        p = self.cli("batch", "next", "--sessions-root", str(self.root), "--request", str(f), ok=ok)
        return self.js(p) if p.stdout.strip() else None

    def respond(self, batch, only=None, **over):
        entries = []
        for g in batch["groups"]:
            for r in g["requests"]:
                if only is not None and r["request_id"] not in only:
                    continue
                entries.append({"request_id": r["request_id"], "reviewer": f"rev-{r['session']}-{r['step']}",
                                "answer": answer_for(r["step"])})
        return {"batch_id": batch["batch_id"], "responses": entries, **over}

    def batch_submit(self, resp, ok=(0,)):
        f = self.write("response.json", resp)
        p = self.cli("batch", "submit", "--sessions-root", str(self.root), "--response", str(f), ok=ok)
        return p, (json.loads(p.stdout) if p.stdout.strip() else None)

    def requests_of(self, batch):
        return [r for g in batch["groups"] for r in g["requests"]]


class JsonInterface(Base):
    def test_every_command_prints_one_json_object_with_next_action(self):
        info = self.start_session()
        run = info["run"]
        self.assertIn("next_action", info)
        pk = self.js(self.cli("next", "--run", run))
        self.assertEqual((pk["stage"], pk["session"]), ("A1", info["session"]))
        self.assertEqual(pk["next_action"]["argv"][-2:], ["A1", "A1-answer.json"])
        a1 = self.write("a1.json", answer_for("A1"))
        ck = self.js(self.cli("check", "--run", run, "A1", str(a1)))
        self.assertTrue(ck["ok"] and "next_action" in ck)
        sb = self.js(self.cli("submit", "--run", run, "A1", str(a1)))
        self.assertEqual((sb["outcome"], sb["stage"]), ("recorded", "A2"))
        self.assertEqual(sb["next_action"]["argv"][2], "next")
        st = self.js(self.cli("status", "--run", run))
        self.assertEqual(st["records"]["A1"]["status"], "done")
        pn = self.js(self.cli("panic", "--run", run, "--step", "A2", "--kind", "cannot_continue",
                              "--reason", "r", "--evidence", "e"))
        self.assertEqual(pn["next_action"]["argv"][2], "report")
        rp = self.js(self.cli("report", "--run", run, ok=(2,)))
        self.assertEqual((rp["result"], rp["exit_code"]), ("undetermined", 2))
        for k in ("session", "stage", "report_json", "report_md"):
            self.assertIn(k, rp)
        self.assertTrue(Path(rp["report_md"]).read_text(encoding="utf-8").startswith("# Meta-test"))
        rt = self.js(self.cli("retry", "--session", str(Path(run).parent.parent)))
        self.assertEqual(rt["round"], 2)

    def test_stage_is_report_once_the_run_has_ended(self):
        info = self.start_session()
        self.cli("next", "--run", info["run"])
        fail = self.write("fail.json", {"status": "fail", "reason": "docstring 沒說測什麼", "evidence": ["x"],
                                        "output": {}, "context_declaration": "fresh"})
        sb = self.js(self.cli("submit", "--run", info["run"], "A1", str(fail)))
        self.assertEqual((sb["outcome"], sb["stage"]), ("recorded", "report"))
        self.assertEqual(sb["next_action"]["argv"][2], "report")

    def test_next_action_argv_is_runnable(self):
        info = self.start_session()
        argv = info["next_action"]["argv"]
        p = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["stage"], "A1")

    def test_errors_go_to_stderr_as_json_and_stdout_stays_empty(self):
        p = self.cli("next", "--run", str(self.tmp_path / "nope"), ok=(3,))
        self.assertEqual(p.stdout.strip(), "")
        self.assertIn("error", json.loads(p.stderr))

    def test_progress_text_is_not_on_stdout(self):
        p = self.cli("start", "--sessions-root", str(self.root), "--spec", str(B.SPEC), "--target", str(B.PAD))
        json.loads(p.stdout)
        self.assertIn("round-1", p.stderr)


class ThinSkill(unittest.TestCase):
    def test_skill_md_has_no_stage_table_or_step_list(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 60)
        self.assertIsNone(re.search(r"^\|", text, re.M), "table rows mirror the runner")
        self.assertIsNone(re.search(r"\b(A1|A2|B[1-5]|D[1-8]|DW)\b", text), "step ids belong to the runner")
        for needed in ("start", "next_action", "sessions/<id>/rounds", "report"):
            self.assertIn(needed, text)

    def test_detector_flags_the_old_fat_skill(self):
        fat = (B.FIX / "fat_skill.md").read_text(encoding="utf-8")
        self.assertIsNotNone(re.search(r"^\| *(A1|B1|D1)|^\| *[1-8] ", fat, re.M))


class BatchGrouping(Base):
    def test_one_agent_judges_several_tests_in_one_group(self):
        b = self.batch_next(starts=2, batch_size=8, max_agents=1)
        self.assertEqual(len(b["groups"]), 1)
        reqs = self.requests_of(b)
        self.assertEqual({r["step"] for r in reqs}, {"A1"})
        self.assertEqual(len({r["session"] for r in reqs}), 2)
        self.assertTrue(all("packet" in r and r["packet"]["inputs"] for r in reqs))
        self.assertTrue(_batch_file(self.root, b).exists())

    def test_capacity_splits_groups_and_defers_the_rest_unissued(self):
        b = self.batch_next(starts=3, batch_size=1, max_agents=2)
        self.assertEqual([len(g["requests"]) for g in b["groups"]], [1, 1])
        self.assertEqual(len(b["deferred"]), 1)
        deferred = b["deferred"][0]["session"]
        st = json.loads(next(self.root.glob(f"{deferred}/rounds/round-1/state.json")).read_text(encoding="utf-8"))
        self.assertEqual(st["issued"], {})  # deferred means not issued

    def test_same_session_blind_steps_never_share_a_group(self):
        info = self.start_session()
        session_dir = Path(info["run"]).parent.parent
        b = self.batch_next(sessions=[session_dir, session_dir], ok=(4,))
        self.assertEqual(self.state_of(info["run"])["issued"], {})

    def test_independent_review_items_of_one_session_may_share_a_group(self):
        info = self.start_session()
        for step in ("A1", "A2", "B1", "B2", "B3", "B4", "B5"):
            self.cli("next", "--run", info["run"])
            self.cli("submit", "--run", info["run"], step, str(self.write(f"{step}.json", answer_for(step))),
                     "--reviewer", f"r-{step}")
        b = self.batch_next(sessions=[Path(info["run"]).parent.parent], batch_size=8)
        self.assertEqual([r["step"] for r in self.requests_of(b)], ["D1", "D3", "D4", "D5", "D6", "D7", "D8", "DW"])

    def test_packets_can_be_projected_to_a_path_but_identity_stays(self):
        b = self.batch_next(starts=1, packets="path")
        r = self.requests_of(b)[0]
        self.assertNotIn("packet", r)
        for k in ("request_id", "session", "round", "step", "input_sha256", "packet_path"):
            self.assertIn(k, r)
        self.assertTrue(Path(r["packet_path"]).is_file())

    def test_bad_request_is_refused(self):
        f = self.write("bad.json", json.loads((B.FIX / "batch_bad_request.json").read_text(encoding="utf-8")))
        self.cli("batch", "next", "--sessions-root", str(self.root), "--request", str(f), ok=(3,))
        self.batch_next(starts=1, batch_size=0, ok=(3,))


def _batch_file(root: Path, batch: dict) -> Path:
    return root / "_batches" / f"{batch['batch_id']}.json"


class BatchRouting(Base):
    def setUp(self):
        super().setUp()
        self.b = self.batch_next(starts=2, batch_size=8)
        self.reqs = self.requests_of(self.b)
        self.runs = {r["session"]: r["packet_path"].rsplit("/packets/", 1)[0] for r in self.reqs}

    def records(self, session):
        return self.state_of(self.runs[session])["records"]

    def test_complete_response_routes_each_answer_to_its_own_session(self):
        p, out = self.batch_submit(self.respond(self.b))
        self.assertEqual(out["status"], "complete")
        for session in self.runs:
            self.assertEqual(self.records(session)["A1"]["status"], "done")
            self.assertTrue((Path(self.runs[session]) / "records" / "A1.json").is_file())
        rec = json.loads(_batch_file(self.root, self.b).read_text(encoding="utf-8"))
        self.assertTrue(all(r["status"] == "consumed" for r in rec["requests"]))
        self.assertEqual({r["run"] for r in rec["requests"]}, set(self.runs.values()))

    def test_missing_answer_stays_unresolved_and_is_never_a_pass(self):
        first = self.reqs[0]
        p, out = self.batch_submit(self.respond(self.b, only={first["request_id"]}), ok=(2,))
        self.assertEqual(out["status"], "incomplete")
        self.assertEqual(out["unresolved"], [self.reqs[1]["request_id"]])
        self.assertIn("A1", self.records(first["session"]))
        self.assertNotIn("A1", self.records(self.reqs[1]["session"]))

    def test_duplicate_request_id_rejects_the_whole_response(self):
        resp = self.respond(self.b)
        resp["responses"].append(dict(resp["responses"][0]))
        self.batch_submit(resp, ok=(3,))
        for session in self.runs:
            self.assertEqual(self.records(session), {})

    def test_foreign_request_id_rejects_the_whole_response(self):
        resp = self.respond(self.b)
        resp["responses"][0]["request_id"] = "someone-elses:request"
        self.batch_submit(resp, ok=(3,))
        for session in self.runs:
            self.assertEqual(self.records(session), {})

    def test_answer_claiming_another_session_is_rejected(self):
        resp = self.respond(self.b)
        resp["responses"][0]["session"] = self.reqs[1]["session"]
        self.batch_submit(resp, ok=(3,))
        for session in self.runs:
            self.assertEqual(self.records(session), {})

    def test_unknown_batch_is_rejected(self):
        self.batch_submit({"batch_id": "no-such-batch", "responses": []}, ok=(3,))

    def test_second_delivery_is_stale_and_changes_nothing(self):
        resp = self.respond(self.b)
        self.batch_submit(resp)
        before = {s: json.dumps(self.records(s), sort_keys=True) for s in self.runs}
        p, out = self.batch_submit(resp, ok=(2,))
        self.assertEqual({x["outcome"] for x in out["results"]}, {"stale"})
        self.assertEqual({s: json.dumps(self.records(s), sort_keys=True) for s in self.runs}, before)

    def test_invalid_answer_is_undetermined_not_pass_and_other_sessions_still_route(self):
        resp = self.respond(self.b)
        resp["responses"][0]["answer"] = {"status": "done", "output": {"nonsense": 1}, "context_declaration": "fresh"}
        p, out = self.batch_submit(resp, ok=(2,))
        self.assertEqual(out["status"], "incomplete")
        s0, s1 = self.reqs[0]["session"], self.reqs[1]["session"]
        self.assertEqual(self.records(s0)["A1"]["status"], "undetermined")
        self.assertEqual(self.records(s1)["A1"]["status"], "done")

    def test_reviewer_exposure_rule_still_applies_through_batches(self):
        resp = self.respond(self.b)
        self.batch_submit(resp)
        b2 = self.batch_next(sessions=[Path(p).parent.parent for p in self.runs.values()])
        resp2 = self.respond(b2)
        for e in resp2["responses"]:
            e["reviewer"] = "one-context-for-everything"  # A-side reviewer reused for A2: allowed (same side)
        self.batch_submit(resp2)
        b3 = self.batch_next(sessions=[Path(p).parent.parent for p in self.runs.values()])
        resp3 = self.respond(b3)
        for e in resp3["responses"]:
            e["reviewer"] = "one-context-for-everything"  # B1 after A-side work by the same reviewer: refused
        p, out = self.batch_submit(resp3, ok=(2,))
        self.assertEqual({x["outcome"] for x in out["results"]}, {"rejected"})


class BatchEquivalence(Base):
    ORDER = ["A1", "A2", "B1", "B2", "B3", "B4", "B5", "D1", "D3", "D4", "D5", "D6", "D7", "D8", "DW"]

    def standalone(self):
        info = self.start_session()
        run = info["run"]
        for step in self.ORDER:
            self.cli("next", "--run", run, *(["--item", step] if step.startswith("D") else []))
            self.cli("submit", "--run", run, step, str(self.write(f"s-{step}.json", answer_for(step))),
                     "--reviewer", f"rev-{info['session']}-{step}")
        return [self.summary(run)]

    def summary(self, run):
        p = self.cli("report", "--run", run, ok=(0, 1, 2))
        out = json.loads(p.stdout)
        rep = json.loads(Path(out["report_json"]).read_text(encoding="utf-8"))
        return {"result": rep["result"], "exit": out["exit_code"],
                "findings": sorted((f["step"], str(f.get("question"))) for f in rep["findings"]),
                "steps": sorted(self.state_of(run)["records"])}

    def via_batch(self, sessions, **policy):
        runs, rounds = {}, 0
        b = self.batch_next(starts=sessions, **policy)
        while self.requests_of(b):
            rounds += 1
            self.assertLess(rounds, 60)
            for r in self.requests_of(b):
                runs[r["session"]] = r["packet_path"].rsplit("/packets/", 1)[0]
            self.batch_submit(self.respond(b))
            b = self.batch_next(sessions=[Path(p).parent.parent for p in runs.values()], **policy)
        return [self.summary(r) for r in runs.values()]

    def test_standalone_one_agent_batch_and_multi_agent_batch_agree(self):
        ref = self.standalone()[0]
        self.assertEqual(ref["result"], "fail")
        self.assertEqual(ref["steps"], sorted(self.ORDER))
        one_agent = self.via_batch(2, batch_size=8, max_agents=1)
        many_agents = self.via_batch(2, batch_size=1, max_agents=2)
        for got in one_agent + many_agents:
            self.assertEqual(got, ref)
        self.assertEqual(len(one_agent), 2)
        self.assertEqual(len(many_agents), 2)


class Provenance(Base):
    def git(self, cwd, *args):
        return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
                              cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()

    def repo_with_target(self):
        repo = self.tmp_path / "proj"
        repo.mkdir()
        self.git(repo, "init", "-q")
        t = repo / "test_pad.py"
        t.write_text(B.PAD.read_text(encoding="utf-8"), encoding="utf-8")
        self.git(repo, "add", "test_pad.py")
        self.git(repo, "commit", "-q", "-m", "init")
        return repo, t

    def prov(self, info):
        return self.state_of(info["run"])["provenance"]

    def test_auto_records_git_repo_commit_and_clean_state(self):
        repo, t = self.repo_with_target()
        pv = self.prov(self.start_session(target=t))
        self.assertEqual((pv["kind"], pv["target_state"]), ("git", "clean"))
        self.assertEqual(pv["commit"], self.git(repo, "rev-parse", "HEAD"))
        self.assertIn("sha256", pv)

    def test_modified_and_untracked_targets_are_labelled_and_nothing_is_committed(self):
        repo, t = self.repo_with_target()
        t.write_text(t.read_text(encoding="utf-8") + "\n# edit\n", encoding="utf-8")
        self.assertEqual(self.prov(self.start_session(target=t))["target_state"], "modified")
        u = repo / "other_test.py"
        u.write_text(B.PAD.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(self.prov(self.start_session(target=u))["target_state"], "untracked")
        self.assertEqual(self.git(repo, "rev-list", "--count", "HEAD"), "1")

    def test_non_git_target_still_runs_with_recoverable_digest(self):
        d = self.tmp_path / "plain"
        d.mkdir()
        t = d / "test_pad.py"
        t.write_text(B.PAD.read_text(encoding="utf-8"), encoding="utf-8")
        info = self.start_session(target=t)
        pv = self.prov(info)
        self.assertEqual((pv["kind"], pv["explicit"]), ("non-git", False))
        self.assertEqual((Path(info["run"]) / "inputs" / "target.py").read_bytes(), t.read_bytes())

    def test_off_is_explicit_even_inside_a_git_project(self):
        repo, t = self.repo_with_target()
        pv = self.prov(self.start_session("--git", "off", target=t))
        self.assertEqual((pv["kind"], pv["explicit"]), ("non-git", True))

    def test_report_carries_provenance_and_retry_keeps_the_mode(self):
        repo, t = self.repo_with_target()
        info = self.start_session("--git", "off", target=t)
        self.cli("panic", "--run", info["run"], "--step", "A1", "--kind", "cannot_continue", "--reason", "r", "--evidence", "e")
        out = self.js(self.cli("report", "--run", info["run"], ok=(2,)))
        self.assertEqual(json.loads(Path(out["report_json"]).read_text(encoding="utf-8"))["provenance"]["explicit"], True)
        rt = self.js(self.cli("retry", "--session", str(Path(info["run"]).parent.parent)))
        self.assertEqual(self.prov(rt)["explicit"], True)

    def test_unknown_git_mode_is_refused(self):
        self.cli("start", "--git", "bogus", "--spec", str(B.SPEC), "--target", str(B.PAD), ok=(2,))


if __name__ == "__main__":
    unittest.main()
