"""Merge of the nine checks, completeness list, and the small report rules.

Pure functions: no file access here. check.py reads the deliverables and the ledger,
then calls these functions. Everything in this module is decided by fixed rules, never
by reading what a finding means.

Three outcomes only:
  any 不過 (fail)                    -> 不過
  no fail, any 待確認 (pending)      -> 待確認
  all nine pass                      -> 通過
A pass that carries caps stays 通過 but is marked provisional (the caps are listed); it is
not a fourth outcome. Every 待確認 carries reasons and a next step per reason.

Caps (a pass is only provisional): one Agent runs (預想不獨立), the Spec is guessed,
the Spec contradicts itself, the locked 預想 was changed or is gone, or 實際 arrived before 預想.

Downgrades before the merge (pass becomes pending with a reason and a next step, never a fail):
a check whose needed deliverable is missing or changed after acceptance, the
independence check when 預想 is broken, and every check when no Spec exists.
Downgrades only move a result down, so adding a pending never makes it better.
"""
from __future__ import annotations

CRITERIA = [
    "take_right_thing", "data_complete", "data_useful", "no_irrelevant",
    "criterion_aligned", "doubt_not_pass", "merge_correct", "independent", "warrant",
]

# Which deliverables each check needs.
# merge_correct only reads the judgment itself, so it needs nothing else.
NEEDS = {
    "take_right_thing": ["actual"],
    "data_complete": ["expect", "actual"],
    "data_useful": ["actual"],
    "no_irrelevant": ["expect", "actual"],
    "criterion_aligned": ["locate", "expect", "actual"],
    "doubt_not_pass": ["actual"],
    "merge_correct": [],
    "independent": ["expect", "actual"],
    "warrant": ["actual", "expect"],
}

RANK = {"不過": 0, "待確認": 1, "通過": 2}

KINDS = ["明顯對", "明顯錯", "可能被冤枉", "可能被放過", "突變", "蛻變"]


def combine(values: list[str]) -> str:
    """The merge rule on bare verdicts. No meaning is read here."""
    if "fail" in values:
        return "不過"
    if all(v == "pass" for v in values):
        return "通過"
    return "待確認"


def merge(verdicts: dict[str, dict], unusable: dict[str, dict], caps: list[str]) -> dict:
    """verdicts: check name -> {"verdict", "reason", "pending_reasons", ...} as the Agent wrote them.
    unusable: check name -> {"reason", "code"}, for checks that must not count as pass.
    caps: reasons that stop a full pass; non-empty marks a passing result as provisional.
    Returns the result, each check's effective verdict and reason, the caps and whether it is provisional."""
    rows: dict[str, dict] = {}
    for name in CRITERIA:
        raw = verdicts[name]
        if name in unusable and raw["verdict"] != "fail":
            u = unusable[name]
            rows[name] = {"verdict": "pending", "reason": u["reason"],
                          "pending_reasons": [{"reason": u["code"], "next_step": u["next_step"]}]}
        else:
            rows[name] = {"verdict": raw["verdict"], "reason": raw["reason"],
                          "pending_reasons": list(raw.get("pending_reasons", []))}

    result = combine([rows[n]["verdict"] for n in CRITERIA])
    # 'fail' is kept as the Agent wrote it; the merge never turns a fail into anything else.
    return {"result": result, "checks": rows, "caps": list(caps),
            "provisional": result == "通過" and bool(caps)}


def completeness(expect: dict | None, actual: dict | None, judgment: dict | None) -> list[str]:
    """Items that are missing. Only lists them; never rejects."""
    issues: list[str] = []
    if expect is None or actual is None:
        missing = [n for n, d in (("expect", expect), ("actual", actual)) if d is None]
        return [f"完整性無法檢查：缺 {'、'.join(missing)} 交付項目"]

    actual_names = {n["name"] for n in actual.get("needs", [])}
    for item in expect.get("items", []):
        covered = {c["kind"] for c in item.get("cases", [])}
        for kind, why in item.get("not_applicable", {}).items():
            if why.strip():
                covered.add(kind)
            else:
                issues.append(f"小條 {item['id']}：案例「{kind}」的不適用理由是空的")
        for kind in KINDS:
            if kind not in covered:
                issues.append(f"小條 {item['id']}：缺「{kind}」的案例或不適用理由")
        for need in item.get("needs", []):
            if need not in actual_names:
                issues.append(f"小條 {item['id']}：預想需要的資料「{need}」在實際沒有回答")

    if judgment is not None:
        for name in CRITERIA:
            c = judgment[name]
            if c["verdict"] != "pass" and not c["reason"].strip():
                issues.append(f"判斷：{name} 不是 pass，卻沒有理由")
    return issues


def unusable_reasons(broken: dict[str, str], spec_status: str | None,
                     expect_broken: bool) -> dict[str, dict]:
    """Which checks cannot count as pass, each with a text, a pending reason code and a next step.
    broken maps deliverable -> reason (missing or changed after acceptance)."""
    out: dict[str, dict] = {}
    for name in CRITERIA:
        for dep in NEEDS[name]:
            if dep in broken:
                out[name] = {"reason": f"依賴的 {dep} 交付項目{broken[dep]}，這條判不出來",
                             "code": "data_unavailable",
                             "next_step": f"重新取得或重交 {dep} 交付項目後，重審這一條"}
                break
    if expect_broken:
        out["independent"] = {"reason": "預想鎖住後被改或不見了，獨立性判不出來",
                              "code": "data_unavailable",
                              "next_step": "重交預想（回到鎖住前的版本）後，重審這一條"}
    if spec_status == "none":
        for name in CRITERIA:
            out.setdefault(name, {"reason": "沒有 Spec，也推不出 Target Test 想驗什麼",
                                  "code": "spec_missing_or_conflict",
                                  "next_step": "請使用者指定這份 Target Test 對應的 Spec，再重審"})
    return out


def caps_for(run_mode: str, spec_status: str | None, expect_broken: bool,
             order_broken: bool, spec_conflicts: int = 0) -> list[str]:
    caps: list[str] = []
    if run_mode == "one_agent":
        caps.append("一個 Agent 全做：預想與實際不獨立")
    if spec_status == "guessed":
        caps.append("Spec 是猜的")
    if spec_conflicts:
        caps.append(f"Spec 自相矛盾（{spec_conflicts} 處），預想已選邊，就算全過也只是「通過（有保留）」")
    if expect_broken:
        caps.append("預想鎖住後被改或不見了")
    if order_broken:
        caps.append("實際比預想早被收到")
    return caps
