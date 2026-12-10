"""Merge of the nine checks, completeness list, and the small report rules.
Pure functions: no file access here. check.py reads the deliverables and the ledger,
then calls these functions. Everything in this module is decided by fixed rules, never
by reading what a finding means.
Merge rule:
  any 不過 (fail)                              -> 不過
  nine checks all pass, no cap                 -> 通過
  nine checks all pass, but a cap applies      -> 暫時通過
  every check unknown                          -> 沒有結論
  otherwise (some pass or unknown, none fail)  -> 未判定
Caps (a pass cannot be a full pass): one Agent runs (預想不獨立), the Spec is guessed,
the locked 預想 was changed or is gone, or 實際 arrived before 預想.
Downgrades before the merge (pass or unknown become unknown with a reason, never a fail):
a check whose needed deliverable is missing or changed after acceptance, the
independence check when 預想 is broken, and every check when no Spec exists.
Downgrades only move a result down, so adding an unknown never makes it better.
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
RANK = {"不過": 0, "沒有結論": 1, "未判定": 2, "暫時通過": 3, "通過": 4}
KINDS = ["明顯對", "明顯錯", "可能被冤枉", "可能被放過", "突變", "蛻變"]
def merge(verdicts: dict[str, dict], unusable: dict[str, str], caps: list[str]) -> dict:
    """verdicts: check name -> {"verdict", "reason", "evidence"} as the Agent wrote them.
    unusable: check name -> reason, for checks that must not count as pass.
    caps: reasons that stop a full pass; non-empty means the best result is 暫時通過.
    Returns the result, each check's effective verdict and reason, and the caps."""
    rows: dict[str, dict] = {}
    for name in CRITERIA:
        raw = verdicts[name]
        if name in unusable and raw["verdict"] != "fail":
            rows[name] = {"verdict": "unknown", "reason": unusable[name]}
        else:
            rows[name] = {"verdict": raw["verdict"], "reason": raw["reason"]}
    values = [rows[n]["verdict"] for n in CRITERIA]
    if "fail" in values:
        result = "不過"
    elif all(v == "pass" for v in values):
        result = "暫時通過" if caps else "通過"
    elif all(v == "unknown" for v in values):
        result = "沒有結論"
    else:
        result = "未判定"
    # 'fail' is kept as the Agent wrote it; the merge never turns a fail into anything else.
    return {"result": result, "checks": rows, "caps": list(caps)}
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
                     expect_broken: bool) -> dict[str, str]:
    """Which checks cannot count as pass. broken maps deliverable -> reason
    (missing or changed after acceptance)."""
    out: dict[str, str] = {}
    for name in CRITERIA:
        for dep in NEEDS[name]:
            if dep in broken:
                out[name] = f"依賴的 {dep} 交付項目{broken[dep]}，這條判不出來"
                break
    if expect_broken:
        out["independent"] = "預想鎖住後被改或不見了，獨立性判不出來"
    if spec_status == "none":
        for name in CRITERIA:
            out.setdefault(name, "沒有 Spec，也推不出 Target Test 想驗什麼")
    return out
def caps_for(run_mode: str, spec_status: str | None, expect_broken: bool,
             order_broken: bool, spec_conflicts: int = 0) -> list[str]:
    caps: list[str] = []
    if run_mode == "one_agent":
        caps.append("一個 Agent 全做：預想與實際不獨立")
    if spec_status == "guessed":
        caps.append("Spec 是猜的")
    if spec_conflicts:
        caps.append(f"Spec 自相矛盾（{spec_conflicts} 處），預想已選邊，結果最多是暫時通過")
    if expect_broken:
        caps.append("預想鎖住後被改或不見了")
    if order_broken:
        caps.append("實際比預想早被收到")
    return caps
