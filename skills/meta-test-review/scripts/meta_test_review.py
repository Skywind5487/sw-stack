#!/usr/bin/env python3
"""Read-only Meta-test CLI (ADR-0031).

The CLI owns the order of Steps, what each Step may see, locks, the
mechanical checks and the final merge. The reviewing Agent only reads,
answers each Step in JSON, and may stop the run at any point (panic).

    start   --spec SPEC --target TARGET [--docstring FILE] --run RUN_DIR
    next    --run RUN_DIR [--item D?]   print the packet for the next Step
    check   --run RUN_DIR STEP FILE     validate an answer without recording it
    submit  --run RUN_DIR STEP FILE     record the answer for STEP
    panic   --run RUN_DIR --step S --kind target_defect|cannot_continue --reason R --evidence E [E ...]
    status  --run RUN_DIR
    report  --run RUN_DIR               merge; exit 0 pass, 1 fail, 2 undetermined
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import models as M  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parents[1]
PROMPTS = SKILL_DIR / "prompts"
STANDARDS = SKILL_DIR / "standards"
PRINCIPLES = SKILL_DIR / "principles"

ORDER_AB = ["A1", "A2", "B1", "B2", "B3", "B4", "B5"]
D_ITEMS = ["D1", "D3", "D4", "D6", "D7", "D8", "DW"]
QUESTION = {
    "A1": "2", "A2": "spec", "B1": "5", "B2": "1", "B3": "2", "B4": "7", "B5": "4",
    "D1": "1", "D3": "independence", "D4": "4", "D6": "6", "D7": "7", "D8": "8", "DW": "warrant",
}

# What each Step may see. Two answers that are later compared must not see
# each other (ADR-0031, independence of gold and observed).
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
    "D6": ["spec", "target", "B2", "C.extra_routes", "standard:6"],
    "D7": ["spec", "target", "A2.needed", "B4", "standard:7"],
    "D8": ["spec", "A1", "A2.merge", "B5", "standard:8"],
    "DW": ["target", "A1", "A2.cases", "B3", "B5", "standard:warrant"],
}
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
    print(msg, file=sys.stderr)
    sys.exit(code)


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


class Run:
    def __init__(self, run_dir: Path):
        self.dir = run_dir
        self.state_path = run_dir / "state.json"
        if not self.state_path.exists():
            die(f"找不到執行紀錄：{self.state_path}，請先 start")
        self.s = json.loads(self.state_path.read_text(encoding="utf-8"))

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
        if name == "C.extra_routes":
            return self.s["C"]["extra_routes"]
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
        for r in out["routes"]:
            if r["from_line"] not in b1:
                errs.append(f"B2.routes[{r['id']}]：from_line {r['from_line']} 不是 B1 的下結論行 {sorted(b1)}")
    elif step == "D1":
        same_ids([e["route_id"] for e in out["endpoints"]], [r["id"] for r in run.out("B2")["routes"]], "D1.endpoints", errs)
    elif step == "D4":
        same_ids([c["sub_item_id"] for c in out["comparisons"]], [s["id"] for s in run.out("A1")["sub_items"]], "D4.comparisons", errs)
    elif step == "D6":
        same_ids([e["route_id"] for e in out["extras"]], run.s["C"]["extra_routes"], "D6.extras", errs)
        for e in out["extras"]:
            check_quote(run, e.get("spec_quote"), f"D6.extras[{e['route_id']}]", errs)
    elif step == "D7":
        needed = [n["id"] for i in run.out("A2")["items"] for n in i["needed_data"]]
        same_ids([c["needed_id"] for c in out["checks"]], needed, "D7.checks", errs)
    elif step == "DW":
        cases = [c["id"] for i in run.out("A2")["items"] for c in i["cases"]]
        same_ids([a["case_id"] for a in out["applications"]], cases, "DW.applications", errs)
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


def cmd_start(a):
    run_dir = Path(a.run)
    if (run_dir / "state.json").exists():
        die(f"{run_dir} 已經有一次執行，請換一個資料夾")
    run_dir.mkdir(parents=True, exist_ok=True)
    spec, target = Path(a.spec).resolve(), Path(a.target).resolve()
    if a.docstring:
        doc = Path(a.docstring).read_text(encoding="utf-8").strip()
    elif target.suffix == ".py":
        doc = extract_docstring(target)
    else:
        die("Target Test 不是 Python 檔，請用 --docstring 指定它的說明文字")
    state = {
        "run_id": run_dir.name,
        "created_at": now(),
        "spec_path": str(spec),
        "target_path": str(target),
        "spec_sha": sha(spec.read_text(encoding="utf-8")),
        "target_sha": sha(target.read_text(encoding="utf-8")),
        "docstring": doc,
        "issued": {},
        "records": {},
        "panic": None,
        "ended": None,
    }
    (run_dir / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    run = Run(run_dir)
    if not doc:
        run.record("A1", "fail", "Target Test 沒有 docstring，無法知道它宣稱測哪段 Spec",
                   [f"{target.name} 找不到 module 或 test 的 docstring"], question="2")
        run.save()
        print("Target Test 沒有 docstring：A1 直接判 fail，流程結束。請執行 report。")
        return
    run.save()
    print(f"已建立 {run_dir}。下一步：next")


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


def cmd_next(a):
    run = Run(Path(a.run))
    if run.s.get("ended"):
        die(f"流程已結束：{run.s['ended']['why']}。請執行 report。", 0)
    why = run.check_fingerprints()
    if why:
        run.end("undetermined", why)
        run.save()
        die(f"{why}，流程結束（未判定）。請執行 report。")
    step = run.current_ab()
    if step is None:
        pending = run.pending_d()
        if not pending:
            die("全部步驟都交了，請執行 report。", 0)
        step = a.item or pending[0]
        if step not in pending:
            die(f"{step} 不是待辦項目；待辦：{pending}")
    elif a.item:
        die(f"還在 {step}，A、B 段要照順序做完才輪到 D 段")
    packet = build_packet(run, step)
    run.s["issued"][step] = {
        "at": now(),
        "shown": [{"name": n, "sha256": sha(v)} for n, v in packet["inputs"].items()],
    }
    (run.dir / "packets").mkdir(exist_ok=True)
    (run.dir / "packets" / f"{step}.json").write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding="utf-8")
    run.save()
    print(json.dumps(packet, ensure_ascii=False, indent=2))


def _ready(run: Run, step: str):
    if run.s.get("ended"):
        die(f"流程已結束：{run.s['ended']['why']}")
    if step not in M.STEP_MODELS:
        die(f"沒有 {step} 這一步")
    if step not in run.s["issued"]:
        die(f"{step} 還沒發出（先執行 next）")
    if step in run.s["records"]:
        die(f"{step} 已經交過了")


def cmd_check(a):
    run = Run(Path(a.run))
    _ready(run, a.step)
    env, errs = validate(run, a.step, Path(a.file).read_text(encoding="utf-8"))
    if errs:
        print("\n".join(errs))
        sys.exit(1)
    print("格式與行號都通過，可以 submit。（這只查格式，不判內容對錯）")


def cmd_submit(a):
    run = Run(Path(a.run))
    _ready(run, a.step)
    why = run.check_fingerprints()
    if why:
        run.record(a.step, "undetermined", why, ["輸入指紋不符"])
        run.end("undetermined", why)
        run.save()
        die(f"{why}，{a.step} 記為未判定，流程結束。")
    env, errs = validate(run, a.step, Path(a.file).read_text(encoding="utf-8"))
    if errs:
        run.record(a.step, "undetermined", "審查 Agent 的輸出不合格", errs)
        run.save()
        print("輸出不合格，這一步記為未判定：\n" + "\n".join(errs))
        sys.exit(2)
    if a.step in D_ITEMS and env.status == "done":
        run.record(a.step, "done", output=env.output)
    else:
        run.record(a.step, env.status, env.reason, env.evidence, env.output, env.question)
    if a.step == "A2" and env.status == "done":
        run.s["lock_A"] = sha([run.out("A1"), run.out("A2")])
    if a.step == "B5" and env.status == "done":
        compute_c(run)
        if not run.s["C"]["extra_routes"]:
            run.record("D6", "done", output={
                "verdict": "pass", "reason": "C 段沒有多出來的路線", "evidence": ["C.extra_routes 為空"],
                "findings": [], "extras": []})
    run.save()
    nxt = run.current_ab() or (run.pending_d() and f"D 段：{run.pending_d()}") or "report"
    print(f"{a.step} 已記錄（{env.status}）。下一步：{nxt}")


def cmd_panic(a):
    run = Run(Path(a.run))
    if run.s.get("ended"):
        die(f"流程已結束：{run.s['ended']['why']}")
    p = M.Panic(step=a.step, kind=a.kind, reason=a.reason, evidence=a.evidence)
    run.s["panic"] = {**p.model_dump(), "at": now()}
    status = "fail" if p.kind == "target_defect" else "undetermined"
    run.end(status, f"{p.step} 喊停（{p.kind}）：{p.reason}")
    run.save()
    print(f"已喊停，流程結束（{status}）。請執行 report。")


def cmd_status(a):
    run = Run(Path(a.run))
    rows = [f"{k}: {v['status']}" + (f"（{v['reason']}）" if v.get("reason") else "") for k, v in run.s["records"].items()]
    print("\n".join(rows) or "還沒有任何紀錄")
    if run.s.get("C"):
        print("C:", json.dumps({k: v for k, v in run.s["C"].items() if k != "computed_at"}, ensure_ascii=False))
    if run.s.get("ended"):
        print("已結束：", run.s["ended"]["why"])
    else:
        print("下一步：", run.current_ab() or run.pending_d() or "report")


def merge(statuses: list[str]) -> str:
    if "fail" in statuses:
        return "fail"
    if "undetermined" in statuses or not statuses:
        return "undetermined"
    return "pass"


def cmd_report(a):
    run = Run(Path(a.run))
    items, findings, open_items = [], [], []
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
        for o in c["obtained_not_used"]:
            items.append("fail")
            findings.append({"step": "C", "question": "5", "reason": f"資料 {o['needed_id']} 在第 {o['line']} 行拿到了，但沒有流進下結論",
                             "gold": f"A2 needed_data {o['needed_id']}", "observed": f"B3 第 {o['line']} 行；不在 B2 任何路線上",
                             "target_lines": [o["line"]], "links": ["A2", "B2", "B3"]})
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
              "target": run.s["target_path"], "spec": run.s["spec_path"], "generated_at": now()}
    (run.dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# Meta-test 結果：{ {'pass': '過', 'fail': '不過', 'undetermined': '未判定'}[result] }", "",
          f"- Target Test：`{run.s['target_path']}`", f"- Spec：`{run.s['spec_path']}`", ""]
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
    print("\n".join(md))
    sys.exit({"pass": 0, "fail": 1, "undetermined": 2}[result])


def main(argv=None):
    p = argparse.ArgumentParser(description="唯讀 Meta-test（ADR-0031）")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("--spec", required=True); s.add_argument("--target", required=True)
    s.add_argument("--docstring"); s.add_argument("--run", required=True); s.set_defaults(f=cmd_start)
    s = sub.add_parser("next"); s.add_argument("--run", required=True); s.add_argument("--item"); s.set_defaults(f=cmd_next)
    for name, fn in (("check", cmd_check), ("submit", cmd_submit)):
        s = sub.add_parser(name); s.add_argument("--run", required=True); s.add_argument("step"); s.add_argument("file")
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
