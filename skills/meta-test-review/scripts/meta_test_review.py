#!/usr/bin/env python3
"""Read-only Meta-test CLI.

The CLI owns the order of Steps, what each Step may see, locks, the
mechanical checks and the final merge. The reviewing Agent only reads,
answers each Step in JSON, and may stop the run at any point (panic).

    start   --spec SPEC --target TARGET [--docstring FILE] [--sessions-root DIR] [--parent-ref FILE]
            [--mode two-agent|single-agent] [--spec-origin spec|reconstructed --reconstructed-by WHO]
            creates sessions/<id>/rounds/round-1 and prints JSON {session, round, run, ...}
    retry   --session DIR               open the next round of the same session (same Spec and Target Test)
    next    --run RUN_DIR [--item D?]   print the packet for the next Step
    check   --run RUN_DIR STEP FILE     validate an answer without recording it
    submit  --run RUN_DIR STEP FILE     record the answer for STEP
    panic   --run RUN_DIR --step S --kind target_defect|cannot_continue --reason R --evidence E [E ...]
    status  --run RUN_DIR
    report  --run RUN_DIR               merge; exit 0 pass, 1 fail, 2 undetermined;
                                        with --parent-ref also writes receipt.json for the caller
    --run takes a round directory, or a session directory (its latest round).
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import shutil
import sys
import uuid
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import models as M  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parents[1]
PROMPTS = SKILL_DIR / "prompts"
STANDARDS = SKILL_DIR / "standards"
PRINCIPLES = SKILL_DIR / "principles"

ORDER_AB = ["A1", "A2", "B1", "B2", "B3", "B4", "B5"]
D_ITEMS = ["D1", "D3", "D4", "D5", "D6", "D7", "D8", "DW"]
QUESTION = {
    "A1": "2", "A2": "spec", "B1": "5", "B2": "1", "B3": "2", "B4": "7", "B5": "4",
    "D1": "1", "D3": "independence", "D4": "4", "D5": "5", "D6": "6", "D7": "7", "D8": "8", "DW": "warrant",
}

# What each Step may see. Two answers that are later compared must not see
# each other.
INPUTS: dict[str, list[str]] = {
    "A1": ["docstring", "spec"],
    "A2": ["spec", "A1"],
    "B1": ["target"],
    "B2": ["target", "B1"],
    "B3": ["target", "A2.needed"],
    "B4": ["target", "B3"],
    "B5": ["target", "B1"],
    "D1": ["target", "B2", "standard:1"],
    "D3": ["target", "A2.expected_paths", "B2", "B5", "standard:independence"],
    "D4": ["spec", "target", "A2.criteria", "B3", "B5", "standard:4"],
    "D5": ["target", "A2.needed", "B2", "B3", "C.hints", "standard:5"],
    "D6": ["spec", "target", "A2.needed", "B2", "C.hints", "standard:6"],
    "D7": ["spec", "target", "A2.needed", "B4", "standard:7"],
    "D8": ["spec", "A1", "A2.merge", "B5", "standard:8"],
    "DW": ["target", "A1", "A2.cases", "B3", "B5", "standard:warrant"],
}
# Steps that have been shown A-derived information (A1/A2 themselves, and B3/B4
# which are given A2.needed) versus steps that must not have seen it.
A_EXPOSED = {"A1", "A2", "B3", "B4"}
GOLD_SIDE = {"A1", "A2"}
OBSERVED_SIDE = {"B1", "B2", "B3", "B4", "B5"}
# Steps that produce the observed side and must not see stage A at all.
BLIND_TO_A = {"B1", "B2", "B4", "B5"}


# ---------------------------------------------------------------- helpers


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sha(data) -> str:
    if not isinstance(data, (bytes, str)):
        data = json.dumps(data, ensure_ascii=False, sort_keys=True)
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def norm(s: str) -> str:
    return " ".join(s.split())


def die(msg: str, code: int = 3):
    """Errors go to stderr as one JSON object; stdout stays reserved for the result object."""
    print(json.dumps({"error": msg}, ensure_ascii=False), file=sys.stderr)
    sys.exit(code)


def emit(obj: dict) -> None:
    """The only thing a command writes to stdout: one JSON object (Standards: stdout is JSON)."""
    print(json.dumps(obj, ensure_ascii=False))


def info(msg: str) -> None:
    print(msg, file=sys.stderr)


def cmd_line(*args) -> list[str]:
    return [sys.executable, str(Path(__file__).resolve()), *map(str, args)]


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def controller_pins() -> dict:
    """pin the exact bytes of everything that decides a verdict.

    Script, prompts, principles, standards and SKILL.md are hashed by content
    (not by filename mtime). The Git revision is a best-effort extra; the
    byte hashes are what `check_fingerprints` compares during the run."""
    files: dict[str, str] = {}
    for rel in ["SKILL.md", "scripts/meta_test_review.py", "scripts/models.py"]:
        files[rel] = sha_file(SKILL_DIR / rel)
    for d in ("prompts", "standards", "principles"):
        for f in sorted((SKILL_DIR / d).glob("*.md")):
            files[f"{d}/{f.name}"] = sha_file(f)
    pins = {"files": files, "digest": sha(files)}
    try:
        import subprocess
        def git(*args):
            return subprocess.run(["git", "-C", str(SKILL_DIR), *args], capture_output=True, text=True, timeout=10)
        rev = git("rev-parse", "HEAD")
        if rev.returncode == 0:
            dirty = git("status", "--porcelain", "--", str(SKILL_DIR)).stdout.strip()
            pins["git"] = {"commit": rev.stdout.strip(), "dirty": bool(dirty)}
    except Exception:  # git is optional evidence, never a reason to fail
        pass
    return pins


PARENT_KEYS = ["version", "parent_session", "parent_stage", "parent_attempt", "call_id",
               "input_sha256", "required_outputs", "result_type", "resume"]
RECEIPT_ROLES = {"report": "report.json", "report-md": "report.md"}
RESULT_TYPE = "meta-test-review-verdict"


def load_parent_ref(path: str) -> tuple[dict, str]:
    raw = Path(path).read_bytes()
    try:
        ref = json.loads(raw)
    except ValueError as e:
        die(f"--parent-ref 不是 JSON：{e}")
    missing = [k for k in PARENT_KEYS if not ref.get(k) and ref.get(k) != 0]
    if missing:
        die(f"--parent-ref 缺欄位：{missing}")
    if ref["version"] != 1:
        die("--parent-ref 版本不認得（只認 version 1）")
    if ref["result_type"] != RESULT_TYPE:
        die(f"--parent-ref 的 result_type 要是 {RESULT_TYPE}，你給的是 {ref['result_type']}")
    if not isinstance(ref["required_outputs"], list) or not set(ref["required_outputs"]) <= set(RECEIPT_ROLES):
        die(f"--parent-ref 要的輸出角色 {ref['required_outputs']} 超出我能交的 {sorted(RECEIPT_ROLES)}")
    return ref, hashlib.sha256(raw).hexdigest()


def target_provenance(target: Path, mode: str) -> dict:
    """Git provenance defaults to auto. Records, never commits, and never claims
    that Git proves the inputs unchanged (the sha256 and the copy under inputs/ do that)."""
    base = {"sha256": sha_file(target), "note": "Git 狀態不證明輸入沒變；以 sha256 與 inputs/ 的原樣複本為準"}
    if mode == "off":
        return {"kind": "non-git", "explicit": True, **base}
    import subprocess

    def git(*args):
        return subprocess.run(["git", "-C", str(target.parent), *args], capture_output=True, text=True, timeout=10)
    try:
        top = git("rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return {"kind": "non-git", "explicit": False, **base}
        head = git("rev-parse", "HEAD")
        tracked = git("ls-files", "--error-unmatch", "--", str(target)).returncode == 0
        dirty = git("status", "--porcelain", "--", str(target)).stdout.strip()
        state = "untracked" if not tracked else ("modified" if dirty else "clean")
        return {"kind": "git", "repo": top.stdout.strip(), "commit": head.stdout.strip() if head.returncode == 0 else None,
                "target_state": state, **base}
    except Exception:
        return {"kind": "non-git", "explicit": False, "git_unavailable": True, **base}


def extract_docstring(target: Path) -> str:
    """Module docstring plus docstrings of test functions and Test classes."""
    tree = ast.parse(target.read_text(encoding="utf-8"))
    parts = []
    doc = ast.get_docstring(tree)
    if doc:
        parts.append(f"[module]\n{doc}")
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name.startswith(("test", "Test")):
                d = ast.get_docstring(node)
                if d:
                    parts.append(f"[{node.name}]\n{d}")
    return "\n\n".join(parts)


def extract_comments(target: Path) -> list[str]:
    """Comment lines only (with line numbers). Never the code."""
    import io
    import tokenize
    out = []
    for tok in tokenize.generate_tokens(io.StringIO(target.read_text(encoding="utf-8")).readline):
        if tok.type == tokenize.COMMENT:
            out.append(f"{tok.start[0]:>4}| {tok.string}")
    return out


def cmd_describe(a):
    """What a Spec-reconstructor may see: docstrings and comments, never the implementation."""
    target = Path(a.target)
    if target.suffix != ".py":
        die("describe 只支援 Python 檔；其他格式請由人提供說明文字")
    doc = extract_docstring(target)
    comments = extract_comments(target)
    print(json.dumps({
        "may_see": "只有 Target Test 的 docstring 與註解；絕對不可以看實作",
        "docstrings": doc,
        "comments": comments,
        "if_unclear": "看不出這個測試想驗什麼：不要猜，用 start --insufficient-context 回報，流程退回",
    }, ensure_ascii=False, indent=2))


class Run:
    def __init__(self, run_dir: Path):
        if not (run_dir / "state.json").exists() and (run_dir / "session.json").exists():
            rounds = sorted((run_dir / "rounds").glob("round-*"), key=lambda p: int(p.name.split("-")[1]))
            if rounds:
                run_dir = rounds[-1]  # a session directory means its latest round
        self.dir = run_dir
        self.state_path = run_dir / "state.json"
        if not self.state_path.exists():
            die(f"找不到執行紀錄：{self.state_path}，請先 start")
        self.s = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.session_dir = run_dir.parent.parent if run_dir.parent.name == "rounds" else None
        self.session = (json.loads((self.session_dir / "session.json").read_text(encoding="utf-8"))
                        if self.session_dir and (self.session_dir / "session.json").exists() else None)

    def save(self):
        self.state_path.write_text(json.dumps(self.s, ensure_ascii=False, indent=2), encoding="utf-8")

    # inputs ----------------------------------------------------------
    @property
    def spec_text(self) -> str:
        return Path(self.s["spec_path"]).read_text(encoding="utf-8")

    @property
    def target_text(self) -> str:
        return Path(self.s["target_path"]).read_text(encoding="utf-8")

    @property
    def target_lines(self) -> list[str]:
        return self.target_text.splitlines()

    def out(self, step: str):
        rec = self.s["records"].get(step)
        return rec["output"] if rec and rec["status"] == "done" else None

    def input_value(self, name: str):
        if name == "docstring":
            return self.s["docstring"]
        if name == "spec":
            return self.spec_text
        if name == "target":
            return "\n".join(f"{i:>4}| {l}" for i, l in enumerate(self.target_lines, 1))
        if name.startswith("standard:"):
            return (STANDARDS / f"{name.split(':', 1)[1]}.md").read_text(encoding="utf-8")
        if name == "C.hints":
            # Line-number overlap is only a hint for the Agent, never a verdict.
            return {k: self.s["C"][k] for k in ("needed_not_obtained", "obtained_not_used", "extra_routes")}
        if name.startswith("A2."):
            a2 = self.out("A2")
            part = name.split(".", 1)[1]
            if part == "merge":
                return a2["merge_rule"]
            keys = {
                "needed": ["needed_data"],
                "criteria": ["pass_criterion"],
                "expected_paths": ["expected_gold", "expected_observed"],
                "cases": ["cases"],
            }[part]
            return [{"sub_item_id": i["sub_item_id"], **{k: i[k] for k in keys}} for i in a2["items"]]
        return self.out(name)

    def check_fingerprints(self) -> str | None:
        pins = self.s.get("pins")
        if pins and controller_pins()["digest"] != pins["digest"]:
            return "審查程式、提示或標準在執行途中被改了（與 start 時釘住的位元組不同）"
        if sha(self.spec_text) != self.s["spec_sha"]:
            return "Spec 檔案在執行途中被改了"
        if sha(self.target_text) != self.s["target_sha"]:
            return "Target Test 檔案在執行途中被改了"
        lock = self.s.get("lock_A")
        if lock and sha([self.out("A1"), self.out("A2")]) != lock:
            return "A 段鎖住的輸出被改了"
        return None

    # bookkeeping -----------------------------------------------------
    def current_ab(self) -> str | None:
        for st in ORDER_AB:
            if st not in self.s["records"]:
                return st
        return None

    def pending_d(self) -> list[str]:
        return [d for d in D_ITEMS if d not in self.s["records"]]

    def record(self, step, status, reason=None, evidence=None, output=None, question=None):
        issued = self.s["issued"].get(step, {})
        rec = {
            "step": step,
            "question": question or QUESTION.get(step),
            "issued_at": issued.get("at"),
            "submitted_at": now(),
            "shown": issued.get("shown", []),
            "status": status,
            "reason": reason,
            "evidence": evidence or [],
            "output": output,
        }
        self.s["records"][step] = rec
        (self.dir / "records").mkdir(exist_ok=True)
        (self.dir / "records" / f"{step}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if step in ORDER_AB and status != "done":
            self.end(status, f"{step} 回報 {status}：{reason}")

    def end(self, status: str, why: str):
        if not self.s.get("ended"):
            self.s["ended"] = {"status": status, "why": why, "at": now()}


# ------------------------------------------------------- context checks


def check_line(run: Run, ref: dict, where: str, errs: list[str]):
    lines = run.target_lines
    n = ref["line"]
    if n > len(lines):
        errs.append(f"{where}：第 {n} 行不存在（檔案只有 {len(lines)} 行）")
    elif not lines[n - 1].strip():
        errs.append(f"{where}：第 {n} 行是空行")
    elif ref["text"].strip() not in lines[n - 1]:
        errs.append(f"{where}：第 {n} 行裡找不到你抄的文字「{ref['text']}」")


def walk_refs(obj, where, found):
    if isinstance(obj, dict):
        if set(obj) == {"line", "text"}:
            found.append((where, obj))
        for k, v in obj.items():
            walk_refs(v, f"{where}.{k}", found)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            walk_refs(v, f"{where}[{i}]", found)


def check_quote(run: Run, quote: str | None, where: str, errs: list[str]):
    if quote and norm(quote) not in norm(run.spec_text):
        errs.append(f"{where}：Spec 裡找不到這段原文「{quote[:60]}」")


def same_ids(got: list[str], want: list[str], where: str, errs: list[str]):
    if sorted(got) != sorted(want):
        errs.append(f"{where}：要剛好涵蓋 {sorted(want)}，你給的是 {sorted(got)}")


def context_errors(run: Run, step: str, out: dict) -> list[str]:
    errs: list[str] = []
    refs: list = []
    walk_refs(out, step, refs)
    for where, ref in refs:
        check_line(run, ref, where, errs)

    if step == "A1":
        check_quote(run, out["spec_quote"], "A1.spec_quote", errs)
        for s in out["sub_items"]:
            check_quote(run, s["spec_quote"], f"A1.sub_items[{s['id']}]", errs)
    elif step == "A2":
        same_ids([i["sub_item_id"] for i in out["items"]], [s["id"] for s in run.out("A1")["sub_items"]], "A2.items", errs)
        for i in out["items"]:
            check_quote(run, i["pass_criterion"]["spec_quote"], f"A2[{i['sub_item_id']}].pass_criterion", errs)
        check_quote(run, out["merge_rule"].get("spec_quote"), "A2.merge_rule", errs)
    elif step in ("B3", "B4"):
        needed = [n["id"] for i in run.out("A2")["items"] for n in i["needed_data"]]
        key = "obtained" if step == "B3" else "handling"
        same_ids([o["needed_id"] for o in out[key]], needed, f"{step}.{key}", errs)
    elif step == "B2":
        b1 = {r["line"] for r in run.out("B1")["conclusion_lines"]}
        covered = {r["from_line"] for r in out["routes"]}
        for missing in sorted(b1 - covered):
            errs.append(f"B2：B1 的下結論行 {missing} 沒有任何路線；追不下去請回報 undetermined，不可漏掉")
        for r in out["routes"]:
            if r["from_line"] not in b1:
                errs.append(f"B2.routes[{r['id']}]：from_line {r['from_line']} 不是 B1 的下結論行 {sorted(b1)}")
    elif step == "D1":
        same_ids([e["route_id"] for e in out["endpoints"]], [r["id"] for r in run.out("B2")["routes"]], "D1.endpoints", errs)
    elif step == "D4":
        same_ids([c["sub_item_id"] for c in out["comparisons"]], [s["id"] for s in run.out("A1")["sub_items"]], "D4.comparisons", errs)
    elif step == "D5":
        needed = [n["id"] for i in run.out("A2")["items"] for n in i["needed_data"]]
        same_ids([u["needed_id"] for u in out["usages"]], needed, "D5.usages", errs)
        rids = {r["id"] for r in run.out("B2")["routes"]}
        for u in out["usages"]:
            for r in u["route_ids"]:
                if r not in rids:
                    errs.append(f"D5.usages[{u['needed_id']}]：路線 {r} 不在 B2")
    elif step == "D6":
        same_ids([e["route_id"] for e in out["extras"]], [r["id"] for r in run.out("B2")["routes"]], "D6.extras", errs)
        needed = {n["id"] for i in run.out("A2")["items"] for n in i["needed_data"]}
        for e in out["extras"]:
            check_quote(run, e.get("spec_quote"), f"D6.extras[{e['route_id']}]", errs)
            if e.get("needed_id") and e["needed_id"] not in needed:
                errs.append(f"D6.extras[{e['route_id']}]：needed_id {e['needed_id']} 不在 A2")
    elif step == "D7":
        needed = [n["id"] for i in run.out("A2")["items"] for n in i["needed_data"]]
        same_ids([c["needed_id"] for c in out["checks"]], needed, "D7.checks", errs)
    elif step == "DW":
        cases = [c["id"] for i in run.out("A2")["items"] for c in i["cases"]]
        same_ids([a["case_id"] for a in out["applications"]], cases, "DW.applications", errs)
        # A2 is locked: DW may not contradict a case's locked expectation.
        locked = {c["id"]: c for i in run.out("A2")["items"] for c in i["cases"]}
        for a in out["applications"]:
            c = locked.get(a["case_id"])
            if not c:
                continue
            w = f"DW.applications[{a['case_id']}]"
            if c["spec_expects"] == "unchanged":
                if a.get("x_holds_after") is None or a.get("s_holds_after") is None:
                    errs.append(f"{w}：這是 unchanged 案例，要同時給 x_holds_after 與 s_holds_after（變形前後各一組）")
                elif a["s_holds"] != "unclear" and a["s_holds_after"] != "unclear" and a["s_holds"] != a["s_holds_after"]:
                    errs.append(f"{w}：A2 鎖住「Spec 結果不變」，但你寫 Spec 在變形前後不同")
            else:
                if a.get("x_holds_after") is not None or a.get("s_holds_after") is not None:
                    errs.append(f"{w}：只有 unchanged 案例才填 *_after")
                want = "yes" if c["spec_expects"] == "pass" else "no"
                if a["s_holds"] != "unclear" and a["s_holds"] != want:
                    errs.append(f"{w}：A2 鎖住 spec_expects={c['spec_expects']}，所以 s_holds 要是 {want}，你寫 {a['s_holds']}；"
                                "不可改寫 A2，認為鎖錯請 panic")
    return errs


def validate(run: Run, step: str, raw: str):
    """Return (envelope, errors). No meaning is judged here."""
    try:
        env = M.Envelope.model_validate_json(raw)
    except ValidationError as e:
        return None, [f"格式不符：{e}"]
    if env.status != "done":
        return env, []
    try:
        model = M.STEP_MODELS[step].model_validate(env.output)
    except ValidationError as e:
        return env, [f"{step} 輸出格式不符：{e}"]
    out = model.model_dump(mode="json")
    env.output = out
    return env, context_errors(run, step, out)


# ------------------------------------------------------------- stage C


def compute_c(run: Run):
    routes = run.out("B2")["routes"]
    obtained = run.out("B3")["obtained"]

    def route_lines(r):
        ls = {r["from_line"]}
        ls |= {s["ref"]["line"] for s in r["steps"] if s.get("ref")}
        if r["endpoint"].get("ref"):
            ls.add(r["endpoint"]["ref"]["line"])
        return ls

    all_route_lines = set().union(*(route_lines(r) for r in routes))
    got_lines = {o["ref"]["line"] for o in obtained if o.get("ref")}
    run.s["C"] = {
        "needed_not_obtained": [o["needed_id"] for o in obtained if not o.get("ref")],
        "obtained_not_used": [
            {"needed_id": o["needed_id"], "line": o["ref"]["line"]}
            for o in obtained
            if o.get("ref") and o["ref"]["line"] not in all_route_lines
        ],
        "extra_routes": [r["id"] for r in routes if not (route_lines(r) & got_lines)],
        "computed_at": now(),
    }


# ------------------------------------------------------------ commands


def _round_state(a, round_dir: Path, session_id: str, round_no: int, spec_path, target_path, pins, doc) -> dict:
    """Common state for a new round, with the raw inputs copied beside it ."""
    inputs = round_dir / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    spec_sha = ""
    if spec_path:
        shutil.copyfile(spec_path, inputs / "spec.md")
        spec_sha = sha_file(spec_path)
    shutil.copyfile(target_path, inputs / ("target" + target_path.suffix))
    return {
        "run_id": f"{session_id}/round-{round_no}",
        "session_id": session_id,
        "round": round_no,
        "created_at": now(),
        "spec_path": str(spec_path) if spec_path else "",
        "target_path": str(target_path),
        "spec_sha": sha(spec_path.read_text(encoding="utf-8")) if spec_path else "",
        "target_sha": sha(target_path.read_text(encoding="utf-8")),
        "spec_bytes_sha256": spec_sha,
        "target_bytes_sha256": sha_file(target_path),
        "pins": pins,
        "git_mode": getattr(a, "git", "auto"),
        "provenance": target_provenance(target_path, getattr(a, "git", "auto")),
        "docstring": doc,
        "mode": a.mode,
        "spec_origin": a.spec_origin,
        "reconstructed_by": a.reconstructed_by,
        "issued": {},
        "records": {},
        "panic": None,
        "ended": None,
    }


def _open_round(run_dir: Path, state: dict, extra: dict) -> None:
    (run_dir / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "pins.json").write_text(json.dumps(state["pins"], ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"session": state["session_id"], "round": state["round"], "run": str(run_dir),
                      "stage": "A1", "run_id": state["run_id"],
                      "next_action": {"argv": cmd_line("next", "--run", run_dir), "description": "取得第一步（A1）的封包"},
                      **extra},
                     ensure_ascii=False))


def _docstring_for(a, target: Path) -> str:
    if a.docstring:
        return Path(a.docstring).read_text(encoding="utf-8").strip()
    if target.suffix == ".py":
        return extract_docstring(target)
    die("Target Test 不是 Python 檔，請用 --docstring 指定它的說明文字")


def _no_doc_end(run_dir: Path, target: Path):
    run = Run(run_dir)
    run.record("A1", "fail", "Target Test 沒有 docstring，無法知道它宣稱測哪段 Spec",
               [f"{target.name} 找不到 module 或 test 的 docstring"], question="2")
    run.save()
    print("Target Test 沒有 docstring：A1 直接判 fail，流程結束。請執行 report。", file=sys.stderr)


def cmd_start(a):
    if a.spec_origin == "reconstructed" and not a.reconstructed_by:
        die("--spec-origin reconstructed 要用 --reconstructed-by 寫明是誰整理出來的")
    parent = parent_sha = None
    if a.parent_ref:
        parent, parent_sha = load_parent_ref(a.parent_ref)
    root = Path(a.sessions_root) if a.sessions_root else SKILL_DIR / "sessions"
    session_id = f"{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    session_dir = root / session_id
    run_dir = session_dir / "rounds" / "round-1"
    run_dir.mkdir(parents=True)
    pins = controller_pins()
    sess = {"session_id": session_id, "created_at": now(), "skill": "meta-test-review",
            "pins": pins, "rounds": ["round-1"], "parent_ref": None}
    if parent:
        (session_dir / "parent-ref.json").write_bytes(Path(a.parent_ref).read_bytes())
        # The child binds its own identity on entry; the parent's request is kept verbatim.
        sess["parent_ref"] = {"file": "parent-ref.json", "sha256": parent_sha, "bound_child_session": session_id,
                              "bound_at": now()}
    (session_dir / "session.json").write_text(json.dumps(sess, ensure_ascii=False, indent=2), encoding="utf-8")
    target = Path(a.target).resolve()
    extra = {"session_dir": str(session_dir)}
    if a.insufficient_context:
        # Reconstructor could not tell what the test is for: roll back, no steps run.
        state = _round_state(a, run_dir, session_id, 1, Path(a.spec).resolve() if a.spec else None, target, pins, "")
        state["insufficient_context"] = a.insufficient_context
        state["ended"] = {"status": "undetermined", "at": now(),
                          "why": f"context 不足，沒有人知道這個測試想驗什麼：{a.insufficient_context}。請 Target Test 的作者補寫說明後重跑"}
        _open_round(run_dir, state, extra)
        print(state["ended"]["why"] + "。請執行 report。", file=sys.stderr)
        return
    if not a.spec:
        die("需要 --spec（沒有 Spec 時，由整理者寫出來的檔案，並加 --spec-origin reconstructed）")
    spec = Path(a.spec).resolve()
    doc = _docstring_for(a, target)
    state = _round_state(a, run_dir, session_id, 1, spec, target, pins, doc)
    _open_round(run_dir, state, extra)
    if not doc:
        _no_doc_end(run_dir, target)
    else:
        print(f"已建立 session {session_id}（round-1）。", file=sys.stderr)


def cmd_retry(a):
    """Next round of the same session: same Spec and Target Test paths, fresh fingerprints and pins.
    Allowed only once the latest round has ended or reported; the earlier round stays on disk."""
    session_dir = Path(a.session)
    sf = session_dir / "session.json"
    if not sf.exists():
        die(f"{session_dir} 不是 session 目錄（找不到 session.json）")
    sess = json.loads(sf.read_text(encoding="utf-8"))
    prev = Run(session_dir)
    if not (prev.s.get("ended") or (prev.dir / "report.json").exists()):
        die(f"{prev.dir.name} 還沒結束也沒有報告，不能開下一輪")
    n = len(sess["rounds"]) + 1
    run_dir = session_dir / "rounds" / f"round-{n}"
    run_dir.mkdir(parents=True)
    target = Path(prev.s["target_path"])
    spec = Path(prev.s["spec_path"]) if prev.s["spec_path"] else None
    a.mode, a.spec_origin, a.reconstructed_by, a.docstring = (
        prev.s["mode"], prev.s["spec_origin"], prev.s["reconstructed_by"], None)
    a.git = prev.s.get("git_mode", "auto")
    doc = prev.s["docstring"] if target.suffix != ".py" else extract_docstring(target)
    pins = controller_pins()
    state = _round_state(a, run_dir, sess["session_id"], n, spec, target, pins, doc)
    state["previous_round"] = prev.dir.name
    sess["rounds"].append(f"round-{n}")
    sess.setdefault("round_pins", {})[f"round-{n}"] = pins["digest"]
    sf.write_text(json.dumps(sess, ensure_ascii=False, indent=2), encoding="utf-8")
    _open_round(run_dir, state, {"session_dir": str(session_dir), "previous_round": prev.dir.name})
    if not doc:
        _no_doc_end(run_dir, target)


def build_packet(run: Run, step: str) -> dict:
    inputs = {name: run.input_value(name) for name in INPUTS[step]}
    schema = M.STEP_MODELS[step].model_json_schema()
    return {
        "step": step,
        "question": QUESTION[step],
        "instructions": (PROMPTS / f"{step}.md").read_text(encoding="utf-8"),
        "principles": (PRINCIPLES / "reviewing-agent.md").read_text(encoding="utf-8"),
        "inputs": inputs,
        "answer_format": {
            "envelope": "{status: done|fail|undetermined, reason, evidence[], output}",
            "output_schema": schema,
        },
        "how_to_answer": f"把答案存成 JSON，先 check 再 submit：meta_test_review.py submit --run {run.dir} {step} ANSWER.json；"
        "發現重大問題隨時可以 panic。",
    }


def next_action(run: Run) -> dict:
    """What a caller should run next, derived from persisted state (never from the agent's memory)."""
    if run.s.get("ended") or (run.current_ab() is None and not run.pending_d()):
        return {"argv": cmd_line("report", "--run", run.dir), "description": "全部結束或已提前結束，產生報告"}
    return {"argv": cmd_line("next", "--run", run.dir), "description": "取得下一步的封包"}


def base_result(run: Run, stage: str | None = None) -> dict:
    return {"session": run.s.get("session_id"), "round": run.s.get("round"), "run": str(run.dir),
            "stage": stage or ("report" if run.s.get("ended") else run.current_ab() or (run.pending_d() or ["report"])[0])}


def issue_step(run: Run, item: str | None = None):
    """Issue the next Step's packet. Returns (packet, None) or (None, reason_it_cannot_be_issued)."""
    if run.s.get("ended"):
        return None, f"流程已結束：{run.s['ended']['why']}"
    why = run.check_fingerprints()
    if why:
        run.end("undetermined", why)
        run.save()
        run.drift = True  # a changed input is an error exit for `next`, unlike an ordinary finished run
        return None, f"{why}，流程結束（未判定）"
    step = run.current_ab()
    if step is None:
        pending = run.pending_d()
        if not pending:
            return None, "全部步驟都交了"
        step = item or pending[0]
        if step not in pending:
            return None, f"{step} 不是待辦項目；待辦：{pending}"
    elif item:
        return None, f"還在 {step}，A、B 段要照順序做完才輪到 D 段"
    packet = build_packet(run, step)
    run.s["issued"][step] = {
        "at": now(),
        "shown": [{"name": n, "sha256": sha(v)} for n, v in packet["inputs"].items()],
    }
    (run.dir / "packets").mkdir(exist_ok=True)
    (run.dir / "packets" / f"{step}.json").write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding="utf-8")
    run.save()
    return packet, None


def cmd_next(a):
    run = Run(Path(a.run))
    packet, why = issue_step(run, a.item)
    if packet is None:
        ended = bool(run.s.get("ended")) or why == "全部步驟都交了"
        if not ended:
            die(why)
        info(why)
        emit({**base_result(run, "report"), "ended": why, "next_action": next_action(run)})
        sys.exit(3 if getattr(run, "drift", False) else 0)
    step = packet["step"]
    emit({**packet, "session": run.s.get("session_id"), "round": run.s.get("round"), "run": str(run.dir),
          "stage": step,
          "next_action": {"argv": cmd_line("submit", "--run", run.dir, step, f"{step}-answer.json"),
                          "description": "把答案存成 JSON 後先 check 再 submit；發現重大問題用 panic"}})


def not_ready(run: Run, step: str) -> str | None:
    if run.s.get("ended"):
        return f"流程已結束：{run.s['ended']['why']}"
    if step not in M.STEP_MODELS:
        return f"沒有 {step} 這一步"
    if step not in run.s["issued"]:
        return f"{step} 還沒發出（先執行 next）"
    if step in run.s["records"]:
        return f"{step} 已經交過了"
    return None


def _ready(run: Run, step: str):
    why = not_ready(run, step)
    if why:
        die(why)


def reviewer_errors(run: Run, step: str, reviewer: str | None) -> list[str]:
    """If reviewer ids are declared, the gold side (A) and the observed side (B)
    must not share one. The CLI only compares the ids it is told.

    NOT THE CLI'S RESPONSIBILITY: making sure each reviewer is a genuinely
    fresh context. That belongs to whatever launches the reviewing Agents
    (the runner); the CLI cannot see a context. The CLI's backstops are the
    declared ids, the self-declaration (`context_declaration`) and the report
    stating exactly which guarantees were and were not available ("Known limits"). Single-agent runs are a deliberate downgrade chosen at
    `start --mode single-agent`, never by the reviewing Agent."""
    if not reviewer or run.s.get("mode", "two-agent") == "single-agent":
        return []
    # Exposure-aware: a reviewer who did an A-exposed step (A1, A2, B3, B4) must not
    # also do a blind step (B1, B2, B5), in either order. Reusing one B context
    # across B3/B4 and then B5 would leak A-derived information into B5.
    other = BLIND_TO_A if step in A_EXPOSED else A_EXPOSED if step in BLIND_TO_A else set()
    errs = []
    for st in other:
        rec = run.s["records"].get(st)
        if rec and rec.get("reviewer") == reviewer:
            errs.append(f"獨立性：審查者 {reviewer} 已經做過 {st}；{step} 與 {st} 一個看過 A 側資訊、一個不能看，要換一個全新的審查者")
    return errs


def cmd_check(a):
    run = Run(Path(a.run))
    _ready(run, a.step)
    env, errs = validate(run, a.step, Path(a.file).read_text(encoding="utf-8"))
    emit({**base_result(run, a.step), "ok": not errs, "errors": errs,
          "note": "只查格式與行號，不判內容對錯", "next_action": next_action(run)})
    sys.exit(1 if errs else 0)


def submit_core(run: Run, step: str, raw_bytes: bytes, reviewer: str | None) -> dict:
    """Record one answer. The single path used by `submit` and by `batch submit`.

    Returns {outcome: recorded|rejected|ended, code, message, errors}; never exits."""
    why = not_ready(run, step)
    if why:
        return {"outcome": "rejected", "code": 3, "message": why, "errors": [why]}
    why = run.check_fingerprints()
    if why:
        run.record(step, "undetermined", why, ["輸入指紋不符"])
        run.end("undetermined", why)
        run.save()
        return {"outcome": "ended", "code": 3, "message": f"{why}，{step} 記為未判定，流程結束。", "errors": [why]}
    (run.dir / "submissions").mkdir(exist_ok=True)
    (run.dir / "submissions" / f"{step}.raw.json").write_bytes(raw_bytes)  # as submitted, before any parsing
    env, errs = validate(run, step, raw_bytes.decode("utf-8"))
    errs = list(errs) + reviewer_errors(run, step, reviewer)
    if env is not None and run.s.get("mode", "two-agent") == "two-agent" and step in GOLD_SIDE | OBSERVED_SIDE:
        if env.context_declaration == "seen_other_side":
            why = f"{step} 的審查者自己宣告看過另一側的內容，獨立性已失去，提早結束"
            run.record(step, "undetermined", why, ["context_declaration=seen_other_side"])
            run.end("undetermined", why)
            run.save()
            return {"outcome": "ended", "code": 2, "message": why, "errors": [why]}
        if env.context_declaration != "fresh" and not errs:
            errs.append("two-agent 模式下 A/B 步驟要在 envelope 填 context_declaration：fresh（我是全新 context）或 seen_other_side（我看過另一側）")
    digest = hashlib.sha256(raw_bytes).hexdigest()
    if errs:
        run.record(step, "undetermined", "審查 Agent 的輸出不合格", errs)
        run.s["records"][step]["submission_sha256"] = digest
        (run.dir / "records" / f"{step}.json").write_text(
            json.dumps(run.s["records"][step], ensure_ascii=False, indent=2), encoding="utf-8")
        run.save()
        return {"outcome": "rejected", "code": 2, "message": "輸出不合格，這一步記為未判定", "errors": errs}
    if step in D_ITEMS and env.status == "done":
        run.record(step, "done", output=env.output)
    else:
        run.record(step, env.status, env.reason, env.evidence, env.output, env.question)
    run.s["records"][step]["submission_sha256"] = digest
    run.s["records"][step]["context_declaration"] = env.context_declaration
    if reviewer:
        run.s["records"][step]["reviewer"] = reviewer
    (run.dir / "records" / f"{step}.json").write_text(
        json.dumps(run.s["records"][step], ensure_ascii=False, indent=2), encoding="utf-8")
    if step == "A2" and env.status == "done":
        run.s["lock_A"] = sha([run.out("A1"), run.out("A2")])
    if step == "B5" and env.status == "done":
        compute_c(run)  # C only produces hints; D5 / D6 are always judged by an Agent
    run.save()
    return {"outcome": "recorded", "code": 0, "message": f"{step} 已記錄（{env.status}）", "errors": [],
            "status": env.status}


def cmd_submit(a):
    run = Run(Path(a.run))
    why = not_ready(run, a.step)
    if why:
        die(why)
    r = submit_core(run, a.step, Path(a.file).read_bytes(), a.reviewer)
    info(r["message"])
    emit({**base_result(run), "step": a.step, **r, "next_action": next_action(run)})
    sys.exit(r["code"])


def cmd_panic(a):
    run = Run(Path(a.run))
    if run.s.get("ended"):
        die(f"流程已結束：{run.s['ended']['why']}")
    p = M.Panic(step=a.step, kind=a.kind, reason=a.reason, evidence=a.evidence)
    run.s["panic"] = {**p.model_dump(), "at": now()}
    status = "fail" if p.kind == "target_defect" else "undetermined"
    run.end(status, f"{p.step} 喊停（{p.kind}）：{p.reason}")
    run.save()
    info(f"已喊停，流程結束（{status}）。")
    emit({**base_result(run, "report"), "ended": run.s["ended"], "next_action": next_action(run)})


def cmd_status(a):
    run = Run(Path(a.run))
    emit({**base_result(run),
          "records": {k: {"status": v["status"], "reason": v.get("reason")} for k, v in run.s["records"].items()},
          "C": {k: v for k, v in (run.s.get("C") or {}).items() if k != "computed_at"} or None,
          "ended": run.s.get("ended"), "next_action": next_action(run)})


def merge(statuses: list[str]) -> str:
    if "fail" in statuses:
        return "fail"
    if "undetermined" in statuses or not statuses:
        return "undetermined"
    return "pass"


def isolation_note(run: Run) -> dict:
    ids = {st: r.get("reviewer") for st, r in run.s["records"].items() if st in GOLD_SIDE | OBSERVED_SIDE}
    declared = all(ids.get(st) for st in ids) and bool(ids)
    mode = run.s.get("mode", "two-agent")
    return {
        "mode": mode,
        "degraded": mode == "single-agent",
        "spec_origin": run.s.get("spec_origin", "spec"),
        "spec_reconstructed_by": run.s.get("reconstructed_by"),
        "reviewers": ids,
        "declared_for_all_A_B_steps": declared,
        "guarantee": "CLI 只保證：每步封包內容受限、封包雜湊已記錄、已宣告的審查者 id 在 A 側與 B 側不重複。"
                     "審查者是否真的是全新 context，是執行器的保證，CLI 無法證明。",
    }


def write_receipt(run: Run, code: int) -> None:
    """if a caller started this session with --parent-ref, hand back a receipt it can verify.

    The receipt is issued by this controller from its own persisted state (never by an
    agent flag): it binds the caller's call to this session, the verdict and the sha256 of
    the report files. It proves this run finished, not that anyone understood the report."""
    if not run.session or not run.session.get("parent_ref"):
        return
    ref = json.loads((run.session_dir / "parent-ref.json").read_text(encoding="utf-8"))
    outputs = []
    for role in ref["required_outputs"]:
        path = run.dir / RECEIPT_ROLES[role]
        outputs.append({"role": role, "path": path.relative_to(run.session_dir).as_posix(), "sha256": sha_file(path)})
    receipt = {
        "version": 1,
        "parent_session": ref["parent_session"], "parent_stage": ref["parent_stage"],
        "parent_attempt": ref["parent_attempt"], "call_id": ref["call_id"],
        "child_session": run.s["session_id"], "round": run.s["round"],
        "producer": f"meta-test-review@{run.s['pins']['digest']}",
        "input_sha256": ref["input_sha256"], "result_type": ref["result_type"],
        "verdict": {0: "pass", 1: "revise", 2: "unknown"}[code],
        "outputs": outputs,
        "reviewed": {"spec_sha256": run.s["spec_sha"], "target_sha256": run.s["target_sha"]},
        "resume": ref["resume"],  # the caller's own action, echoed; never executed here
        "issued_at": now(),
    }
    (run.session_dir / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"收據：{run.session_dir / 'receipt.json'}（verdict={receipt['verdict']}）", file=sys.stderr)


def cmd_report(a):
    run = Run(Path(a.run))
    code = _report(run)
    write_receipt(run, code)
    rep = json.loads((run.dir / "report.json").read_text(encoding="utf-8"))
    out = {**base_result(run, "report"), "result": rep["result"], "exit_code": code,
           "findings": len(rep["findings"]), "undetermined": len(rep["undetermined"]),
           "report_json": str(run.dir / "report.json"), "report_md": str(run.dir / "report.md"),
           "next_action": None}
    if run.session_dir and (run.session_dir / "receipt.json").exists():
        out["receipt"] = str(run.session_dir / "receipt.json")
        out["resume"] = json.loads((run.session_dir / "receipt.json").read_text(encoding="utf-8"))["resume"]
    emit(out)
    sys.exit(code)


def _report(run: Run) -> int:
    if run.s.get("insufficient_context"):
        why = run.s["ended"]["why"]
        rep = {"run_id": run.s["run_id"], "result": "undetermined", "findings": [],
               "undetermined": [{"step": "-", "reason": why}], "target": run.s["target_path"],
               "generated_at": now(), "isolation": isolation_note(run)}
        (run.dir / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
        md = f"# Meta-test 結果：未判定\n\n- {why}\n"
        (run.dir / "report.md").write_text(md, encoding="utf-8")
        return 2
    items, findings, open_items = [], [], []
    stale = run.check_fingerprints()
    if stale:
        # Never let a stored verdict describe content that has since changed.
        items.append("undetermined")
        open_items.append({"step": "-", "reason": f"{stale}；已存的判斷對應的是舊版本，不能當成現在這份的結果"})
    for st in ORDER_AB:
        rec = run.s["records"].get(st)
        if rec is None:
            if run.s.get("ended"):
                continue
            items.append("undetermined")
            open_items.append({"step": st, "reason": "未執行"})
        elif rec["status"] != "done":
            items.append(rec["status"])
            entry = {"step": st, "question": rec["question"], "reason": rec["reason"], "evidence": rec["evidence"]}
            (findings if rec["status"] == "fail" else open_items).append(entry)
    c = run.s.get("C")
    if c:
        for nid in c["needed_not_obtained"]:
            items.append("fail")
            findings.append({"step": "C", "question": "2", "reason": f"Spec 需要的資料 {nid} 沒有被拿到",
                             "gold": f"A2 needed_data {nid}", "observed": "B3 寫「沒有」", "links": ["A2", "B3"]})
    if not run.s.get("ended") or run.current_ab() is None:
        for d in D_ITEMS:
            rec = run.s["records"].get(d)
            if rec is None:
                items.append("undetermined")
                open_items.append({"step": d, "reason": "未執行"})
            elif rec["status"] == "fail":
                items.append("fail")
                findings.append({"step": d, "question": rec["question"], "reason": rec["reason"], "evidence": rec["evidence"]})
            elif rec["status"] == "undetermined":
                items.append("undetermined")
                open_items.append({"step": d, "reason": rec["reason"], "evidence": rec["evidence"]})
            else:
                out = rec["output"]
                items.append(out["verdict"])
                for f in out["findings"]:
                    findings.append({"step": d, **f})
                if out["verdict"] == "undetermined":
                    open_items.append({"step": d, "reason": out["reason"], "evidence": out["evidence"]})
    if run.s.get("panic"):
        p = run.s["panic"]
        if p["kind"] == "target_defect":
            items.append("fail")
            findings.append({"step": p["step"], "question": "panic", "reason": p["reason"], "evidence": p["evidence"]})
        else:
            items.append("undetermined")
            open_items.append({"step": p["step"], "reason": f"喊停：{p['reason']}", "evidence": p["evidence"]})
    elif run.s.get("ended") and run.s["ended"]["status"] == "undetermined" and "undetermined" not in items:
        items.append("undetermined")
        open_items.append({"step": "-", "reason": run.s["ended"]["why"]})
    result = merge(items)
    report = {"run_id": run.s["run_id"], "result": result, "findings": findings, "undetermined": open_items,
              "target": run.s["target_path"], "spec": run.s["spec_path"], "generated_at": now(),
              "reviewed": {"spec_sha256": run.s["spec_sha"], "target_sha256": run.s["target_sha"],
                           "locked_A_sha256": run.s.get("lock_A")},
              "session": run.s.get("session_id"), "round": run.s.get("round"),
              "pins": run.s.get("pins"), "provenance": run.s.get("provenance"),
              "current_matches_reviewed": stale is None,
              "isolation": isolation_note(run)}
    (run.dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# Meta-test 結果：{ {'pass': '過', 'fail': '不過', 'undetermined': '未判定'}[result] }", "",
          f"- Target Test：`{run.s['target_path']}`（審查時 sha256 {run.s['target_sha'][:12]}）",
          f"- Spec：`{run.s['spec_path']}`（審查時 sha256 {run.s['spec_sha'][:12]}）",
          f"- 審查程式、提示、標準的釘住指紋：{(run.s.get('pins') or {}).get('digest', '未釘住')[:12]}"
          f"（Git：{((run.s.get('pins') or {}).get('git') or {}).get('commit', '無')[:10]}"
          f"{'，有未提交修改' if ((run.s.get('pins') or {}).get('git') or {}).get('dirty') else ''}）",
          *([f"- ⚠ 降級執行：單一 Agent 跑完全程，gold 與 observed 的獨立性無法靠分開審查者取得，結果可信度較低。"]
            if report["isolation"]["degraded"] else []),
          *([f"- ⚠ 沒有現成 Spec：Spec 是 {run.s.get('reconstructed_by')} 事後整理出來的（user story／這個測試真正想驗什麼），不是原始需求。"]
            if report["isolation"]["spec_origin"] == "reconstructed" else []),
          f"- 隔離：{'已宣告全部 A/B 審查者 id' if report['isolation']['declared_for_all_A_B_steps'] else '未宣告審查者 id，獨立性只靠執行器保證'}；{report['isolation']['guarantee']}", ""]
    if findings:
        md += ["## 問題（交給修的人）", ""]
        for f in findings:
            q = str(f.get("question"))
            label = {"independence": "獨立性", "warrant": "warrant 檢查", "panic": "喊停", "spec": "Spec"}.get(q, f"第 {q} 條")
            md.append(f"- **{label}**（{f['step']}）：{f['reason']}")
            for k, label in (("gold", "應該怎樣"), ("observed", "實際怎樣")):
                if f.get(k):
                    md.append(f"  - {label}：{f[k]}")
            if f.get("target_lines"):
                md.append(f"  - 位置：第 {f['target_lines']} 行")
            if f.get("evidence"):
                md.append(f"  - 證據：{f['evidence']}")
    if open_items:
        md += ["", "## 未判定", ""] + [f"- {o['step']}：{o['reason']}" for o in open_items]
    (run.dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"pass": 0, "fail": 1, "undetermined": 2}[result]


# ------------------------------------------------------------- batch
#
# The runtime only gathers ready Steps from many sessions, groups them for Agent
# interactions, and routes validated answers back. Every session keeps its own
# record; a batch record links to them and never replaces them. One shared
# submit_core serves `submit` and `batch submit`, so the Test's steps, gates and
# verdict do not depend on how the answer arrived.

BATCH_VERSION = 1


def _sessions_root(a, req=None) -> Path:
    root = getattr(a, "sessions_root", None) or (req or {}).get("sessions_root")
    return Path(root) if root else SKILL_DIR / "sessions"


def _batch_path(root: Path, batch_id: str) -> Path:
    return root / "_batches" / f"{batch_id}.json"


def _pos_int(policy: dict, key: str, default: int) -> int:
    v = policy.get(key, default)
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        die(f"policy.{key} 要是 1 以上的整數")
    return v


def _ready_steps(run: Run) -> list[str]:
    if run.s.get("ended"):
        return []
    step = run.current_ab()
    return [step] if step else list(run.pending_d())


def _group_conflicts(group: list[tuple[Run, str]]) -> list[str]:
    """Steps that must never share one Agent context: two A/B Steps of one session
    (they are blind to each other or lock one another). D items of one session are independent."""
    seen: dict[str, str] = {}
    out = []
    for run, step in group:
        if step in ORDER_AB:
            sid = run.s["session_id"]
            if sid in seen:
                out.append(f"{sid} 的 {seen[sid]} 與 {step} 不可放進同一個上下文")
            seen[sid] = step
    return out


def cmd_batch_next(a):
    req = json.loads(Path(a.request).read_text(encoding="utf-8"))
    if req.get("version") != BATCH_VERSION:
        die(f"請求的 version 要是 {BATCH_VERSION}")
    select = req.get("select")
    if not isinstance(select, dict) or not (select.get("sessions") or select.get("start")):
        die("請求要有 select.sessions（既有的 session 目錄）或 select.start（要新開的 Spec／Target）")
    policy = req.get("policy") or {}
    batch_size, max_agents = _pos_int(policy, "batch_size", 8), _pos_int(policy, "max_agents", 1)
    git_mode = policy.get("git", "auto")
    if git_mode not in ("auto", "off"):
        die("policy.git 只能是 auto 或 off")
    proj = (req.get("output") or {}).get("packets", "inline")
    if proj not in ("inline", "path"):
        die("output.packets 只能是 inline 或 path")
    root = _sessions_root(a, req)
    runs: list[Run] = [Run(Path(p)) for p in select.get("sessions", [])]
    import contextlib
    import io
    import types
    for st in select.get("start", []):
        ns = types.SimpleNamespace(spec=st.get("spec"), target=st["target"], docstring=st.get("docstring"),
                                   sessions_root=str(root), parent_ref=st.get("parent_ref"), mode=st.get("mode", "two-agent"),
                                   spec_origin=st.get("spec_origin", "spec"), reconstructed_by=st.get("reconstructed_by"),
                                   insufficient_context=None, git=git_mode)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmd_start(ns)
        runs.append(Run(Path(json.loads(buf.getvalue())["run"])))
    ready = [(r, st) for r in runs for st in _ready_steps(r)]
    finished = [r.s["session_id"] for r in runs if not _ready_steps(r)]
    capacity = batch_size * max_agents
    chosen, deferred = ready[:capacity], ready[capacity:]
    groups_raw = [chosen[i:i + batch_size] for i in range(0, len(chosen), batch_size)]
    for g in groups_raw:
        bad = _group_conflicts(g)
        if bad:
            die("; ".join(bad), 4)
    batch_id = f"{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    records, groups, not_issued = [], [], []
    for gi, g in enumerate(groups_raw, 1):
        reqs = []
        for run, step in g:
            packet, why = issue_step(run, step if step in D_ITEMS else None)
            if packet is None:
                not_issued.append({"session": run.s["session_id"], "step": step, "reason": why})
                continue
            rid = f"{batch_id}:{run.s['session_id']}:{run.s['round']}:{step}"
            rec = {"request_id": rid, "group_id": f"g{gi}", "run": str(run.dir), "session": run.s["session_id"],
                   "round": run.s["round"], "step": step,
                   "input_sha256": sha(run.s["issued"][step]["shown"]),
                   "packet_path": str(run.dir / "packets" / f"{step}.json"), "status": "issued"}
            records.append(rec)
            view = {k: rec[k] for k in ("request_id", "session", "round", "step", "input_sha256", "packet_path")}
            if proj == "inline":
                view["packet"] = packet
            reqs.append(view)
        groups.append({"group_id": f"g{gi}", "requests": reqs})
    bp = _batch_path(root, batch_id)
    bp.parent.mkdir(parents=True, exist_ok=True)
    bp.write_text(json.dumps({"version": BATCH_VERSION, "batch_id": batch_id, "created_at": now(),
                              "policy": {"batch_size": batch_size, "max_agents": max_agents, "git": git_mode},
                              "requests": records}, ensure_ascii=False, indent=2), encoding="utf-8")
    emit({"batch_id": batch_id, "stage": "batch-issued", "batch_record": str(bp),
          "policy": {"batch_size": batch_size, "max_agents": max_agents, "git": git_mode},
          "groups": groups,
          "deferred": [{"session": r.s["session_id"], "step": st, "reason": "超出 batch_size × max_agents，之後再發"} for r, st in deferred],
          "not_issued": not_issued, "finished": finished,
          "next_action": {"argv": cmd_line("batch", "submit", "--sessions-root", root, "--response", f"{batch_id}-response.json"),
                          "description": "回應格式：{batch_id, responses:[{request_id, reviewer, answer}]}；每個 request_id 一項"}})


def cmd_batch_submit(a):
    root = _sessions_root(a)
    resp = json.loads(Path(a.response).read_text(encoding="utf-8"))
    batch_id = resp.get("batch_id")
    bp = _batch_path(root, batch_id) if batch_id else None
    if not bp or not bp.exists():
        die(f"找不到批次 {batch_id}（外來或不存在的批次不能收）")
    rec = json.loads(bp.read_text(encoding="utf-8"))
    by_id = {r["request_id"]: r for r in rec["requests"]}
    entries = resp.get("responses")
    if not isinstance(entries, list):
        die("回應要有 responses 陣列")
    ids = [e.get("request_id") for e in entries]
    dups = sorted({i for i in ids if ids.count(i) > 1})
    if dups:
        die(f"回應裡有重複的 request_id {dups}；整批拒收，沒有送進任何 session")
    foreign = [i for i in ids if i not in by_id]
    if foreign:
        die(f"回應裡有不屬於這個批次的 request_id {foreign}；整批拒收，沒有送進任何 session")
    for e in entries:
        if e.get("session") not in (None, by_id[e["request_id"]]["session"]):
            die(f"{e['request_id']} 宣稱屬於別的 session（{e['session']}）；整批拒收，沒有送進任何 session")
    (bp.parent / f"{batch_id}.responses.json").write_text(json.dumps(resp, ensure_ascii=False, indent=2), encoding="utf-8")
    results = []
    answered = {e["request_id"]: e for e in entries}
    for r in rec["requests"]:
        e = answered.get(r["request_id"])
        if e is None:
            continue
        if r["status"] != "issued":
            results.append({"request_id": r["request_id"], "session": r["session"], "step": r["step"],
                            "outcome": "stale", "code": 3, "message": f"這個請求已經是 {r['status']}，不再收第二次"})
            continue
        run = Run(Path(r["run"]))
        raw = json.dumps(e.get("answer"), ensure_ascii=False).encode("utf-8")
        out = submit_core(run, r["step"], raw, e.get("reviewer"))
        r["status"] = "stale" if out["outcome"] == "rejected" and out["code"] == 3 else "consumed"
        results.append({"request_id": r["request_id"], "session": r["session"], "step": r["step"],
                        "outcome": "stale" if r["status"] == "stale" else out["outcome"], "code": out["code"],
                        "message": out["message"], "errors": out["errors"]})
    unresolved = [r["request_id"] for r in rec["requests"] if r["status"] == "issued"]
    bp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = not unresolved and all(x["outcome"] == "recorded" for x in results)
    emit({"batch_id": batch_id, "stage": "batch-routed", "status": "complete" if ok else "incomplete",
          "results": results, "unresolved": unresolved,
          "note": "缺漏的回應維持未決，不算通過；批次紀錄只連結各 session 的紀錄",
          "next_action": {"argv": cmd_line("batch", "next", "--sessions-root", root, "--request", "REQUEST.json"),
                          "description": "用同一份請求再收集下一批就緒的步驟"}})
    sys.exit(0 if ok else 2)


def main(argv=None):
    p = argparse.ArgumentParser(description="唯讀 Meta-test")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("describe"); s.add_argument("--target", required=True); s.set_defaults(f=cmd_describe)
    s = sub.add_parser("start"); s.add_argument("--spec"); s.add_argument("--target", required=True)
    s.add_argument("--insufficient-context", metavar="REASON",
                   help="Spec 整理者看不出測試想驗什麼：流程退回，結果未判定")
    s.add_argument("--mode", choices=["two-agent", "single-agent"], default="two-agent",
                   help="預設 two-agent（A 側與 B 側不同審查者）；single-agent 是刻意的降級，只能由跑它的人指定")
    s.add_argument("--spec-origin", choices=["spec", "reconstructed"], default="spec")
    s.add_argument("--reconstructed-by")
    s.add_argument("--docstring")
    s.add_argument("--sessions-root", help="放 sessions/<id>/ 的根目錄；預設是這個 skill 底下的 sessions/")
    s.add_argument("--git", choices=["auto", "off"], default="auto",
                   help="Target 的 Git 來源紀錄：auto（預設，偵測有就記）或 off（明確不用 Git，只記雜湊與複本）")
    s.add_argument("--parent-ref", help="呼叫者（父流程）的 JSON 呼叫參考；有的話結束時會寫收據")
    s.set_defaults(f=cmd_start)
    s = sub.add_parser("docs", help="預設的 docs 模式：檢查並渲染 Agent 自己寫的單份審查報告")
    dsub = s.add_subparsers(dest="dcmd", required=True)
    d = dsub.add_parser("check"); d.add_argument("--report", required=True); d.add_argument("--target")
    d.add_argument("--out", help="報告 Markdown 的輸出位置；預設與 JSON 同名 .md")
    d.set_defaults(f=lambda a: __import__("docs_mode").cmd_docs_check(a, die, emit))
    s = sub.add_parser("batch")
    bsub = s.add_subparsers(dest="bcmd", required=True)
    b = bsub.add_parser("next"); b.add_argument("--request", required=True); b.add_argument("--sessions-root"); b.set_defaults(f=cmd_batch_next)
    b = bsub.add_parser("submit"); b.add_argument("--response", required=True); b.add_argument("--sessions-root"); b.set_defaults(f=cmd_batch_submit)
    s = sub.add_parser("retry"); s.add_argument("--session", required=True); s.set_defaults(f=cmd_retry)
    s = sub.add_parser("next"); s.add_argument("--run", required=True); s.add_argument("--item"); s.set_defaults(f=cmd_next)
    for name, fn in (("check", cmd_check), ("submit", cmd_submit)):
        s = sub.add_parser(name); s.add_argument("--run", required=True); s.add_argument("step"); s.add_argument("file")
        s.add_argument("--reviewer", help="審查者的識別（由執行器決定，每個全新 context 一個）；A 側與 B 側不可相同")
        s.set_defaults(f=fn)
    s = sub.add_parser("panic"); s.add_argument("--run", required=True); s.add_argument("--step", required=True)
    s.add_argument("--kind", required=True, choices=["target_defect", "cannot_continue"])
    s.add_argument("--reason", required=True); s.add_argument("--evidence", nargs="+", required=True); s.set_defaults(f=cmd_panic)
    for name, fn in (("status", cmd_status), ("report", cmd_report)):
        s = sub.add_parser(name); s.add_argument("--run", required=True); s.set_defaults(f=fn)
    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
