"""Check entry point for the Meta-test deliverables.

Usage:  python3 check.py REVIEW_FOLDER [--root SOURCE_ROOT]

The folder holds one JSON file per deliverable (locate.json, expect.json, actual.json,
judgment.json, report.json) and a ledger.json that this script keeps. The script checks
the first deliverable not yet accepted, in order, and prints exactly one JSON object:
the result (通過, 退件, or 收下（驗收未過）), every error with a Chinese explanation and
the original pydantic error kind, location and message, and the name of the next deliverable.

Every run also does the bookkeeping of the ledger:
- each deliverable file that is present gets a receipt sequence number at its first sight;
- an accepted deliverable is locked by its fingerprint at acceptance; a later change or
  disappearance is recorded as a problem and never rejects anything. Its dependent checks
  become pending (待確認), and for 預想 the independence check becomes pending too;
- 實際 received before 預想 is recorded as a problem.
Once 判斷 is accepted, the run also writes small-report.json (see small_report.py).

A deliverable rejected three times is accepted anyway and marked 驗收未過, so the review
keeps going. Code only checks format; no meaning is decided here.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain  # noqa: E402
import provenance  # noqa: E402
import refs  # noqa: E402
import schema  # noqa: E402
import small_report  # noqa: E402

REJECT_CAP = 3
LEDGER = "ledger.json"
SMALL_REPORT = "small-report.json"

KNOWN_ZH = {
    "missing": "缺少必填欄位",
    "string_type": "型別錯：應為文字",
    "int_type": "型別錯：應為整數",
    "bool_type": "型別錯：應為是或否",
    "list_type": "型別錯：應為陣列",
    "dict_type": "型別錯：應為物件",
    "model_type": "型別錯：應為物件",
    "literal_error": "選項不合法",
    "extra_forbidden": "不認得的多餘欄位",
    "string_too_short": "文字不能是空的",
    "too_short": "陣列數量不足",
    "greater_than_equal": "數值太小",
}


def _err(kind, loc, zh, msg=""):
    return {"zh": zh, "type": kind, "loc": loc, "msg": msg}


def _wrap(e):
    """Wrap one pydantic error. Known kinds get a Chinese explanation; the original kind,
    location and message are always kept. Unexpected kinds pass through unchanged."""
    kind = e["type"]
    loc = ".".join(str(x) for x in e["loc"])
    msg = e["msg"]
    if kind == "value_error":
        prefix = "Value error, "
        text = msg[len(prefix):] if msg.startswith(prefix) else msg
        zh = "內容不合規定：" + text
    elif kind in KNOWN_ZH:
        zh = KNOWN_ZH[kind]
    else:
        zh = "未預見的錯誤種類，原樣交出"
    return _err(kind, loc, zh, msg)


def migration_note(got) -> str:
    """Old files are never converted by code: the reasons and next steps must be written by the Agent."""
    if got in ("meta-test-forms/1", "meta-test-forms/2"):
        return ("。第 3 版不相容（舊的第 1、2 版都不能用）：結果 unknown 廢除，改填 pending（待確認），並依表單寫 pending_reasons"
                "（原因與下一步）；報告的 unknowns 改名 pendings。請照新表單重填，不會自動轉換")
    return ""


def validate_file(path: Path, name: str) -> list[dict]:
    if not path.exists():
        return [_err("file_missing", "", f"找不到 {path.name}：這份交付項目還沒交")]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [_err("json_invalid", "", f"JSON 無法解析（第 {exc.lineno} 行第 {exc.colno} 字）", exc.msg)]
    if isinstance(data, dict) and data.get("schema_version") != schema.SCHEMA_VERSION:
        got = data.get("schema_version")
        return [_err("schema_version_mismatch", "schema_version",
                     f"版本不符：檔案是 {got!r}，這支驗證器只認得 {schema.SCHEMA_VERSION!r}"
                     + migration_note(got))]
    try:
        schema.model_for(name).model_validate(data)
    except ValidationError as exc:
        return [_wrap(e) for e in exc.errors()]
    return [_err(kind, loc, zh) for kind, loc, zh in chain.check_deliverable(name, data)]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_ledger(folder: Path) -> dict:
    p = folder / LEDGER
    ledger = {"rejects": {}, "accepted": [], "unverified": []}
    if p.exists():
        ledger.update(json.loads(p.read_text(encoding="utf-8")))
    ledger.setdefault("received", {})     # deliverable -> fingerprint, time, seq at first sight
    ledger.setdefault("locked", {})       # accepted deliverable -> fingerprint at acceptance
    ledger.setdefault("files", {})        # cited file -> fingerprint and time at first receipt
    ledger.setdefault("auto_problems", [])
    ledger.setdefault("seq", 0)
    return ledger


def _save_ledger(folder: Path, ledger: dict) -> None:
    (folder / LEDGER).write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")


def _next_pending(ledger: dict):
    for name in schema.ORDER:
        if name not in ledger["accepted"]:
            return name
    return None


def _add_problem(ledger: dict, deliverable: str, text: str) -> None:
    problem = {"deliverable": deliverable, "file": "", "loc": "", "text": text}
    if problem not in ledger["auto_problems"]:
        ledger["auto_problems"].append(problem)


def _observe(folder: Path, ledger: dict) -> None:
    """Give every deliverable file that is present its receipt sequence number, once."""
    for name in schema.ORDER:
        path = folder / f"{name}.json"
        if path.exists() and name not in ledger["received"]:
            ledger["seq"] += 1
            ledger["received"][name] = {"sha256": _sha(path), "at": refs.now_iso(),
                                        "seq": ledger["seq"]}


def _broken_locks(folder: Path, ledger: dict) -> dict[str, str]:
    """Accepted deliverables that were changed or are gone since acceptance. Recorded as
    problems; they never reject anything."""
    broken: dict[str, str] = {}
    for name, lock in ledger["locked"].items():
        path = folder / f"{name}.json"
        if not path.exists():
            broken[name] = "不見了"
        elif _sha(path) != lock["sha256"]:
            broken[name] = "在收下後被改"
        if name in broken:
            text = f"{name} 交出並收下後{broken[name]}"
            if name == "expect":
                text = "預想鎖住後被改或不見了，獨立性判不出來"
            _add_problem(ledger, name, text)
    return broken


def _order_broken(ledger: dict) -> bool:
    """實際 must not be received before 預想."""
    r = ledger["received"]
    if "expect" in r and "actual" in r and r["actual"]["seq"] < r["expect"]["seq"]:
        _add_problem(ledger, "actual", "實際比預想早被收到，預想不算先交出")
        return True
    return False


def _conflict_errors(folder: Path, expect_path: Path) -> list[dict]:
    """Every Spec conflict named in 定位 must be given an adopted side in 預想.
    Only the codes are compared; which side is right is never decided here."""
    locate = json.loads((folder / "locate.json").read_text(encoding="utf-8"))
    expect = json.loads(expect_path.read_text(encoding="utf-8"))
    named = {c["id"] for c in locate.get("spec_conflicts", [])}
    chosen = {c["conflict_id"] for c in expect.get("conflict_choices", [])}
    errors = [_err("spec_conflict_unresolved", "conflict_choices",
                   f"Spec 自相矛盾的 {cid} 沒有寫明採用哪一邊（預想的 conflict_choices）")
              for cid in sorted(named - chosen)]
    errors += [_err("spec_conflict_unknown", "conflict_choices.conflict_id",
                    f"預想寫了定位裡沒有的矛盾代號：{cid}")
               for cid in sorted(chosen - named)]
    return errors


def check_folder(folder: Path, root: Path | None = None) -> dict:
    folder = Path(folder)
    root = Path(root) if root is not None else Path.cwd()
    ledger = _load_ledger(folder)
    _observe(folder, ledger)
    broken = _broken_locks(folder, ledger)
    order_broken = _order_broken(ledger)

    name = _next_pending(ledger)
    if name is None:
        report = small_report.build(folder, ledger, root, broken, order_broken)
        _save_ledger(folder, ledger)
        (folder / SMALL_REPORT).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
        return {"deliverable": None, "result": "全部完成", "accepted": False,
                "unverified": False, "reject_count": 0, "errors": [], "unverifiable": [],
                "next": None, "small_report": report}

    path = folder / f"{name}.json"
    unverifiable: list[dict] = []
    if not path.exists():
        # Not handed in yet: waiting is not a rejection and never counts toward the cap.
        errors = [_err("file_missing", "", f"找不到 {path.name}：這份交付項目還沒交")]
        count, result, unverified = ledger["rejects"].get(name, 0), "尚未交件", False
    else:
        errors = validate_file(path, name)
        if not errors:
            data = json.loads(path.read_text(encoding="utf-8"))
            errors = refs.target_pointing_errors(name, data)
            ref_errors, unverifiable = refs.check_refs(
                name, refs.collect_refs(name, data), root, ledger)
            errors += ref_errors
        if not errors and name == "expect" and "locate" in ledger["accepted"]:
            errors += _conflict_errors(folder, path)
        if not errors and name == "locate":
            provenance.record_locate(ledger, json.loads(path.read_text(encoding="utf-8")), root)
        if not errors and name == "report" and "target" in ledger:
            changed = provenance.target_changed(ledger, root)
            if changed:
                ledger["auto_problems"].append({"deliverable": "report", "file": ledger["target"]["path"],
                                                "loc": "target", "text": changed})
        count = ledger["rejects"].get(name, 0)
        if not errors:
            ledger["accepted"].append(name)
            ledger["locked"][name] = {"sha256": _sha(path)}
            result, unverified = "通過", False
            if name == "report":
                provenance.write_receipt(folder, ledger, json.loads(path.read_text(encoding="utf-8")))
        else:
            count += 1
            ledger["rejects"][name] = count
            if count >= REJECT_CAP:
                ledger["accepted"].append(name)
                ledger["locked"][name] = {"sha256": _sha(path)}
                ledger["unverified"].append(name)
                result, unverified = "收下（驗收未過）", True
            else:
                result, unverified = "退件", False

    report = None
    if "judgment" in ledger["accepted"]:
        # Recomputed on every run after 判斷 is accepted, so it always reflects the folder as it is now.
        broken = _broken_locks(folder, ledger)
        report = small_report.build(folder, ledger, root, broken, order_broken)
        (folder / SMALL_REPORT).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                           encoding="utf-8")

    _save_ledger(folder, ledger)
    return {
        "deliverable": name,
        "result": result,
        "accepted": name in ledger["accepted"],
        "unverified": unverified,
        "reject_count": count,
        "errors": errors,
        "unverifiable": unverifiable,
        "next": _next_pending(ledger),
        "small_report": report,
    }


def main(argv: list[str]) -> int:
    args = argv[1:]
    root = None
    if len(args) == 3 and args[1] == "--root":
        root, args = Path(args[2]), [args[0]]
    if len(args) != 1:
        print("用法：python3 check.py REVIEW_FOLDER [--root SOURCE_ROOT]", file=sys.stderr)
        return 2
    print(json.dumps(check_folder(Path(args[0]), root=root), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
