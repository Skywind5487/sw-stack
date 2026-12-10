"""The small report the program writes once 判斷 is accepted.

It reads the deliverables that are still intact, merges the nine checks with the fixed
rules in merge.py, lists what is incomplete, re-checks every cited reference against the
files as they are now, and collects the problems each deliverable recorded while the Agent
worked. It is a reference for the Agent writing 報告; it is not a verdict on meaning.
"""
from __future__ import annotations

import json
from pathlib import Path

import merge
import refs
import schema


def _read_intact(folder: Path, name: str, ledger: dict, broken: dict):
    """The parsed deliverable if it was accepted and has not changed or gone; else None."""
    if name not in ledger["accepted"] or name in broken:
        return None
    try:
        return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _judgment_refs(judgment: dict) -> list[dict]:
    out = []
    for step in judgment["invariant"]["steps"]:
        for r in step.get("basis_refs", []):
            out.append({"file": r["file"], "start": r["line"], "end": r["line"],
                        "text": r["text"], "loc": f"judgment.invariant.{step['code']}"})
    for i, h in enumerate(judgment.get("hardcoded_values", {}).get("items", [])):
        r = h["at"]
        out.append({"file": r["file"], "start": r["line"], "end": r["line"],
                    "text": r["text"], "loc": f"judgment.hardcoded_values.items.{i}.at"})
    return out


def build(folder: Path, ledger: dict, root: Path, broken: dict[str, str],
          order_broken: bool) -> dict:
    data = {name: _read_intact(folder, name, ledger, broken) for name in schema.ORDER}
    locate, expect, actual, judgment = (data[n] for n in ("locate", "expect", "actual", "judgment"))

    run_mode = (judgment or locate or {}).get("run_mode", "one_agent")
    spec_status = locate["spec_status"] if locate else None
    expect_broken = "expect" in broken

    if judgment is not None:
        verdicts = {c: judgment[c] for c in merge.CRITERIA}
    else:
        verdicts = {c: {"verdict": "pending", "reason": "判斷交出後被改或不見了",
                           "pending_reasons": [{"reason": "data_unavailable", "next_step": "重新交出判斷，再重審"}]}
                    for c in merge.CRITERIA}
    unusable = merge.unusable_reasons(broken, spec_status, expect_broken)
    conflicts = len((locate or {}).get("spec_conflicts", []))
    caps = merge.caps_for(run_mode, spec_status, expect_broken, order_broken, conflicts)
    merged = merge.merge(verdicts, unusable, caps)

    # Re-check every cited reference against the files as they are now (missing, changed, mismatched).
    bad_refs: list[dict] = []
    unverifiable: list[dict] = []
    for name, d in (("locate", locate), ("actual", actual)):
        if d is not None:
            errs, unv = refs.check_refs(name, refs.collect_refs(name, d), root, ledger)
            bad_refs += [{"loc": e["loc"], "zh": e["zh"], "at": e["msg"]} for e in errs]
            unverifiable += unv
    if judgment is not None:
        errs, unv = refs.check_refs("judgment", _judgment_refs(judgment), root, ledger)
        bad_refs += [{"loc": e["loc"], "zh": e["zh"], "at": e["msg"]} for e in errs]
        unverifiable += unv

    problems = [{"deliverable": "ledger", "text": p["text"]} for p in ledger["auto_problems"]]
    for name, d in data.items():
        if d is not None:
            problems += [{"deliverable": name, "text": p["text"], "where": p.get("where", "")}
                         for p in d.get("problems", [])]

    warnings: list[str] = []
    if run_mode == "one_agent":
        warnings.append("一個 Agent 全做：預想與實際不獨立，就算全過也只是「通過（有保留）」")
    if spec_status == "guessed":
        warnings.append("Spec 是猜的，從 Target Test 推出，就算全過也只是「通過（有保留）」")
    if conflicts:
        warnings.append(f"Spec 自相矛盾 {conflicts} 處，預想已寫明採用哪一邊，就算全過也只是「通過（有保留）」")
    if spec_status == "none":
        warnings.append("沒有 Spec，九條全部判不出來")
    if expect_broken:
        warnings.append("預想鎖住後被改或不見了，獨立性判不出來，就算全過也只是「通過（有保留）」")
    if order_broken:
        warnings.append("實際比預想早被收到，預想不算先交出，就算全過也只是「通過（有保留）」")
    for name in ledger["unverified"]:
        warnings.append(f"{name} 經過多次退件後才收下（驗收未過）")
    if broken:
        warnings.append("有已收下的交付項目在收下後被改或不見了：" +
                        "、".join(f"{k}（{v}）" for k, v in broken.items()))

    return {
        "schema_version": schema.SCHEMA_VERSION,
        "result": merged["result"],
        "run_mode": run_mode,
        "warnings": warnings,
        "caps": merged["caps"],
        "checks": merged["checks"],
        "provisional": merged["provisional"],
        "pending": [{"check": c, "reason": r["reason"], "pending_reasons": r["pending_reasons"]}
                    for c, r in merged["checks"].items() if r["verdict"] == "pending"],
        "incomplete": merge.completeness(expect, actual, judgment),
        "bad_refs": bad_refs,
        "unverifiable": unverifiable,
        "problems": problems,
    }
