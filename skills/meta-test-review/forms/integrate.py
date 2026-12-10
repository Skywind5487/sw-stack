"""The integrated report for one run: many Target Tests, one report.

Pure functions: no file access here. batch.py reads each Target Test's folder and passes
the parts in. Everything is decided by fixed rules on what the deliverables already say.
Nothing reads the meaning of a finding, and nothing suggests a fix.

Severity (the three agreed levels):
  嚴重 = a check said 不過: the Target Test would miss a bug.
  中   = a reference that does not match its source, a guessed or missing Spec, or a
         finding the report itself wrote: the Meta-test cannot tell whether the standard
         can be trusted.
  輕   = a problem an Agent recorded while working, a reference that could not be checked,
         or a completeness gap: it is written unclearly.
A Target Test's severity is the highest severity among its issues.

Issue kinds: 「Spec 缺口」 for issues caused by the Spec being missing or guessed;
「Target Test 的錯」 for all others. Code (代號) is file:line:check, so the same source
is grouped together and can be found again on a later review.
"""
from __future__ import annotations

from pathlib import Path

import schema

SEVERITY_RANK = {"嚴重": 3, "中": 2, "輕": 1}
KIND_SPEC = "Spec 缺口"
KIND_TARGET = "Target Test 的錯"
KIND_FLOW = "流程紀錄"  # the Agent's own process notes: listed, never counted as a Target Test error
KIND_NOTE = "Agent 記錄的問題"  # minor, counted, but not a Target Test error by kind


def _issue(code: str, severity: str, kind: str, text: str) -> dict:
    return {"code": code, "severity": severity, "kind": kind, "text": text}


def _split_at(at: str) -> tuple[str, str]:
    """'t.py:3' -> ('t.py', '3'); anything else -> ('-', '-')."""
    if ":" in at:
        file, _, line = at.rpartition(":")
        if line.isdigit():
            return file or "-", line
    return "-", "-"


def _evidence(judgment: dict | None, check: str) -> list[str]:
    if not judgment or check not in judgment:
        return []
    return list(judgment[check].get("evidence", []))


def issues_of(rec: dict) -> list[dict]:
    """Every issue of one Target Test, from its small report and deliverables."""
    small = rec.get("small") or {}
    judgment = rec.get("judgment")
    locate = rec.get("locate") or {}
    report = rec.get("report") or {}
    out: list[dict] = []

    spec_status = locate.get("spec_status")
    if spec_status == "none":
        out.append(_issue("spec:-:定位", "中", KIND_SPEC, "沒有 Spec，九條判不出來"))
    elif spec_status == "guessed":
        basis = locate.get("guess_basis", "").strip()
        out.append(_issue("spec:-:定位", "中", KIND_SPEC, f"Spec 是猜的（依據：{basis}）"))

    for c in locate.get("spec_conflicts") or []:
        out.append(_issue(f"spec:{c['id']}:矛盾", "中", KIND_SPEC, f"Spec 自相矛盾：{c['text']}"))

    for check, row in (small.get("checks") or {}).items():
        if row["verdict"] == "fail":
            evidence = _evidence(judgment, check) or ["-:-"]
            for ev in evidence:
                file, line = _split_at(ev)
                out.append(_issue(f"{file}:{line}:{check}", "嚴重", KIND_TARGET, row["reason"]))

    for p in small.get("problems") or []:
        # Bookkeeping written by the program (deliverable "ledger") is a process note; what an
        # Agent wrote while working is a minor problem of its own kind, never a Target Test error.
        if p["deliverable"] == "ledger":
            out.append(_issue(f"ledger:-:流程紀錄", "輕", KIND_FLOW, p["text"]))
        else:
            out.append(_issue(f"{p['deliverable']}:-:記錄的問題", "輕", KIND_NOTE, p["text"]))

    for b in small.get("bad_refs") or []:
        file, line = _split_at(b.get("at", ""))
        out.append(_issue(f"{file}:{line}:引用", "中", KIND_TARGET, b["zh"]))

    for u in small.get("unverifiable") or []:
        out.append(_issue(f"{u['file']}:-:無法驗證", "輕", KIND_TARGET, u["zh"]))

    for text in small.get("incomplete") or []:
        out.append(_issue("-:-:完整性", "輕", KIND_TARGET, text))

    for f in report.get("findings") or []:
        line = str(f["line"]) if f.get("line") else "-"
        kind = KIND_SPEC if f.get("kind") == "spec_gap" else KIND_TARGET
        out.append(_issue(f"-:{line}:報告", "中", kind, f"{f['source']}：{f['text']}"))
    return _dedupe(out)


def _dedupe(issues: list[dict]) -> list[dict]:
    """The same finding under the same code is listed once (the report had it three times)."""
    seen: set[tuple[str, str]] = set()
    out = []
    for i in issues:
        key = (i["code"], i["text"])
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out


def _pendings(rec: dict) -> list[dict]:
    small = rec.get("small") or {}
    return [{"target": rec["id"], "check": check, "reason": row["reason"],
             "pending_reasons": row.get("pending_reasons", [])}
            for check, row in (small.get("checks") or {}).items()
            if row["verdict"] == "pending"]


def _counted(issues: list[dict]) -> list[dict]:
    """Issues that count toward the severity and the count: everything except process notes."""
    return [i for i in issues if i["kind"] != KIND_FLOW]


def _top(issues: list[dict]) -> str:
    counted = _counted(issues)
    if not counted:
        return "無"
    return max((i["severity"] for i in counted), key=lambda s: SEVERITY_RANK[s])


def _target_row(rec: dict, issues: list[dict]) -> dict:
    small = rec.get("small") or {}
    return {
        "id": rec["id"], "path": rec["path"], "test": rec["test"],
        "status": "完成" if rec["complete"] else f"等待交 {rec['next']}",
        "result": small.get("result", "未完成") if rec["complete"] else "未完成",
        "severity": _top(issues),
        "issue_count": len(_counted(issues)),
        "process_notes": [i["text"] for i in issues if i["kind"] == KIND_FLOW],
        "pending": [u["check"] for u in _pendings(rec)],
        "provisional": bool(small.get("provisional")),
        "problems": [i["text"] for i in _counted(issues)],
        "codes": sorted({i["code"] for i in _counted(issues)}),
        "warnings": list(small.get("warnings", [])),
        "next": rec["next"],
        "run_mode": small.get("run_mode"),
        "small_report": str(rec["folder"] / "small-report.json") if rec.get("small") else None,
    }


def _groups(all_issues: list[tuple[str, dict]]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for target_id, issue in all_issues:
        g = grouped.setdefault(issue["code"], {"code": issue["code"], "severity": issue["severity"],
                                               "kind": issue["kind"], "texts": [], "targets": []})
        if SEVERITY_RANK[issue["severity"]] > SEVERITY_RANK[g["severity"]]:
            g["severity"] = issue["severity"]
        if issue["text"] not in g["texts"]:
            g["texts"].append(issue["text"])
        if target_id not in g["targets"]:
            g["targets"].append(target_id)
    for g in grouped.values():
        g["count"] = sum(1 for tid, i in all_issues if i["code"] == g["code"])
    return sorted(grouped.values(),
                  key=lambda g: (-SEVERITY_RANK[g["severity"]], -g["count"], g["code"]))


def _answers(recs: list[dict], rows: dict[str, dict]) -> dict:
    """The five answers, each as the list of Target Tests it names plus one Chinese sentence."""
    def ids(pred):
        return [r["id"] for r in recs if r["complete"] and pred(r)]

    def checks(r):
        return (r.get("small") or {}).get("checks") or {}

    def verdict(r, name):
        return checks(r).get(name, {}).get("verdict")

    problem = [i for i, row in rows.items() if row["issue_count"] and row["status"] == "完成"]
    standard = ids(lambda r: r["locate"].get("spec_status") != "found"
                   or verdict(r, "criterion_aligned") == "pending")
    proxy = ids(lambda r: verdict(r, "criterion_aligned") == "fail")
    misses = ids(lambda r: verdict(r, "data_complete") not in (None, "pass"))
    unfinished = [r["id"] for r in recs if not r["complete"]]
    lines = [
        f"有沒有問題：{'有' if problem else '沒有'}（{len(problem)} 份有問題）",
        f"在哪：{'、'.join(problem) if problem else '無'}",
        f"標準可信嗎：{'有 ' + str(len(standard)) + ' 份不可信或不明' if standard else '都可信'}",
        f"有沒有沒寫配套的代理指標：{'有 ' + str(len(proxy)) + ' 份' if proxy else '沒有'}",
        f"有沒有測到 Spec 要的東西：{'有 ' + str(len(misses)) + ' 份沒拿齊' if misses else '都測到'}",
    ]
    if unfinished:
        lines.append(f"注意：{len(unfinished)} 份還沒完成，上面的答案不含它們")
    return {"lines": lines, "problem": problem, "standard_untrusted": standard,
            "proxy_without_pair": proxy, "misses_spec": misses}


def build(run: dict, recs: list[dict]) -> dict:
    """run: run.json content (run_id, model, run_mode, agents, warnings). recs: one dict per
    Target Test in the run, in run order, with keys id, path, test, folder, complete, next,
    small, judgment, locate, report."""
    all_issues: list[tuple[str, dict]] = []
    rows: dict[str, dict] = {}
    pending: list[dict] = []
    for rec in recs:
        issues = issues_of(rec)
        all_issues += [(rec["id"], i) for i in issues]
        rows[rec["id"]] = _target_row(rec, issues)
        pending += _pendings(rec)

    ordered = sorted(rows.values(), key=lambda r: (-SEVERITY_RANK.get(r["severity"], 0),
                                                   -r["issue_count"], r["id"]))
    with_result = [r for r in recs if r["complete"]]
    missing = [{"id": r["id"], "next": r["next"]} for r in recs if not r["complete"]]
    coverage = {"selected": len(recs), "with_result": len(with_result),
                "ok": len(with_result) == len(recs), "missing": missing}

    return {
        "schema_version": schema.SCHEMA_VERSION,
        "run_id": run["run_id"],
        "meta": {"model": run["model"], "run_mode": run["run_mode"], "agents": run["agents"]},
        "warnings": list(run.get("warnings", [])),
        "coverage": coverage,
        "answers": _answers(recs, rows),
        "targets": ordered,
        "groups": _groups(all_issues),
        "pending": pending,
        "clean": [r["id"] for r in ordered if r["issue_count"] == 0 and r["status"] == "完成"],
    }


def render_markdown(integrated: dict) -> str:
    """The integrated report as a page to read. The first page holds only what needs attention:
    coverage (including every missing Target Test), the five answers, and the problems."""
    c = integrated["coverage"]
    m = integrated["meta"]
    out = [f"# 整合報告 {integrated['run_id']}", "",
           f"跑法：{m['run_mode']}；Agent 數：{m['agents']}；模型：{m['model']}", ""]
    if not c["ok"]:
        out.append(f"**覆蓋不全：選了 {c['selected']} 份，有結果 {c['with_result']} 份。缺：**")
        out += [f"- {x['id']}（做到 {x['next']}）" for x in c["missing"]]
        out.append("")
    else:
        out += [f"覆蓋：選了 {c['selected']} 份，每份都有結果。", ""]
    out += ["## 五件事"] + [f"- {line}" for line in integrated["answers"]["lines"]] + [""]
    out += ["## 有問題的 Target Test（依嚴重性排序）"]
    flagged = [t for t in integrated["targets"] if t["issue_count"]]
    out += [f"- {t['id']}：嚴重性 {t['severity']}，{t['issue_count']} 條問題，結果 {t['result']}"
            for t in flagged] or ["無"]
    out += ["", "## 問題（依源頭歸組，代號為 檔案:行:檢查名稱）"]
    for g in integrated["groups"]:
        out.append(f"### [{g['severity']}] {g['code']}（{g['kind']}，{g['count']} 條）")
        out += [f"- {t}" for t in g["texts"]]
        out.append(f"  影響：{'、'.join(g['targets'])}")
    if not integrated["groups"]:
        out.append("無")
    out += ["", "## 待確認",
            "每條判斷只有三種結果：pass（通過）、fail（不過）、pending（待確認）。整體結果「待確認」的意思是：沒有 fail，但至少有一條 pending。下面列出每條 pending 卡在哪、原因與下一步。"]
    for u in integrated["pending"]:
        out.append(f"- {u['target']}：{u['check']}，卡住：{u['reason']}")
        out += [f"  - 原因 {r['reason']}：{r['next_step']}" for r in u["pending_reasons"]]
    if not integrated["pending"]:
        out.append("無")
    out += ["", "## 流程紀錄（不算 Target Test 的錯）"]
    out += [f"- {t['id']}：{n}" for t in integrated["targets"] for n in t.get("process_notes", [])] or ["無"]
    out += ["", "## 沒有問題的 Target Test"]
    out += [f"- {i}" for i in integrated["clean"]] or ["無"]
    if integrated["warnings"]:
        out += ["", "## 警告"] + [f"- {w}" for w in integrated["warnings"]]
    return "\n".join(out) + "\n"
