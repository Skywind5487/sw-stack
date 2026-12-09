"""Docs mode: validate and render a single review report.

The light way to use the Meta-test (the text playbook is the entry). The reviewing Agent is told what to
produce (playbook.md); this module only does what needs no meaning:
fields present, cited line numbers exist, merging statuses. It never stops a
review early: unknown or missing answers are listed, not fatal.
"""
import json
from pathlib import Path

QUESTIONS = ["1", "2", "4", "5", "6", "7", "8", "independence", "warrant"]
STATUSES = {"pass", "fail", "unknown"}
EXIT = {"pass": 0, "fail": 1, "undetermined": 2, "provisional_pass": 2}


def check_report(report: dict, target_lines: list[str] | None) -> dict:
    warnings: list[str] = []
    spec = report.get("spec") if isinstance(report.get("spec"), dict) else {}
    origin = spec.get("origin")
    if origin not in ("spec", "guessed"):
        warnings.append("spec.origin 必須是 spec 或 guessed；視為 guessed（保守）")
        origin = "guessed"
    if origin == "guessed" and not spec.get("guessed_from"):
        warnings.append("猜的 Spec 沒寫 guessed_from（是從哪裡推出來的）")

    answers = report.get("questions") if isinstance(report.get("questions"), dict) else {}
    rows, unknowns = [], []
    for qid in QUESTIONS:
        a = answers.get(qid)
        if not isinstance(a, dict):
            rows.append({"id": qid, "status": "unknown", "reason": "報告沒有回答這一條"})
            unknowns.append(f"{qid}: 報告沒有回答這一條")
            continue
        status = a.get("status")
        reason = a.get("reason") or ""
        if status not in STATUSES:
            warnings.append(f"{qid}: status 不合法（{status!r}），視為 unknown")
            status = "unknown"
        if status != "pass" and not reason:
            warnings.append(f"{qid}: {status} 但沒寫理由")
        for ev in a.get("evidence") or []:
            line = ev.get("line") if isinstance(ev, dict) else None
            if target_lines is not None and (not isinstance(line, int) or not 1 <= line <= len(target_lines)):
                warnings.append(f"{qid}: 引用的行號 {line!r} 不存在於 Target Test")
            elif target_lines is not None and ev.get("text") and ev["text"].strip() not in target_lines[line - 1]:
                warnings.append(f"{qid}: 第 {line} 行的內容與引用的文字不符")
        if status == "unknown":
            unknowns.append(f"{qid}: {reason or '未說明'}")
        rows.append({"id": qid, "status": status, "reason": reason, "evidence": a.get("evidence") or []})
    for u in report.get("unknowns") or []:
        unknowns.append(str(u))

    statuses = [r["status"] for r in rows]
    if "fail" in statuses:
        verdict = "fail"
    elif "unknown" in statuses:
        verdict = "undetermined"
    elif origin == "guessed":
        verdict = "provisional_pass"
    else:
        verdict = "pass"
    return {
        "verdict": verdict, "exit_code": EXIT[verdict], "spec_origin": origin,
        "guessed_from": spec.get("guessed_from") or [], "questions": rows,
        "findings": report.get("findings") or [], "unknowns": unknowns, "warnings": warnings,
    }


def render_md(res: dict) -> str:
    out = [f"# Meta-test 審查報告：{res['verdict']}", ""]
    if res["spec_origin"] == "guessed":
        out += ["> ⚠️ **警告：這份報告的 Spec 是猜的，不是人給的。**",
                f"> 推測依據：{'；'.join(map(str, res['guessed_from'])) or '（未寫）'}",
                "> 下面每一條結論都建立在這份猜的 Spec 上；請人確認 Spec 後再當真。", ""]
    out += ["## 各條結果", ""]
    for r in res["questions"]:
        mark = " （建立在猜的 Spec 上）" if res["spec_origin"] == "guessed" and r["status"] != "unknown" else ""
        out.append(f"- 第 {r['id']} 條：**{r['status']}**{mark}　{r['reason']}")
    out += ["", "## 找到的問題", ""]
    out += [f"- {f.get('title', f) if isinstance(f, dict) else f}" for f in res["findings"]] or ["（無）"]
    out += ["", "## 未判定（unknown）", ""] + ([f"- {u}" for u in res["unknowns"]] or ["（無）"])
    if res["warnings"]:
        out += ["", "## 報告格式警告", ""] + [f"- {w}" for w in res["warnings"]]
    return "\n".join(out) + "\n"


def cmd_docs_check(a, die, emit):
    path = Path(a.report)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        die(f"讀不到報告 JSON：{e}")
    if not isinstance(report, dict):
        die("報告必須是 JSON 物件")
    lines = None
    if a.target:
        lines = Path(a.target).read_text(encoding="utf-8").splitlines()
    res = check_report(report, lines)
    md = path.with_suffix(".md") if not a.out else Path(a.out)
    md.write_text(render_md(res), encoding="utf-8")
    res["report_md"] = str(md)
    emit(res)
    raise SystemExit(res["exit_code"])
