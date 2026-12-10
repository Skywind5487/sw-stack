"""Reference checks for the deliverables.

Code checks only what needs no understanding: the cited file exists, its fingerprint
equals the one registered at first receipt, the line is inside the file, and the quoted
text equals the whole line (head and tail spaces and line endings ignored).

A reference that cannot be checked (file changed during the review, gone, unreadable,
too big, or not text) is marked 無法驗證 and a problem is recorded in the ledger. It
does not reject the deliverable.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _err(kind, loc, zh, msg=""):
    return {"zh": zh, "type": kind, "loc": loc, "msg": msg}


def _single(obj, loc):
    return {"file": obj["file"], "start": obj["line"], "end": obj["line"],
            "text": obj["text"], "loc": loc}


def collect_refs(name: str, data: dict) -> list[dict]:
    """Every cited reference in a format-valid deliverable, as one shape:
    file, start, end (inclusive), text (what was copied), loc (where it sits in the form)."""
    refs: list[dict] = []
    if name == "locate":
        for i, s in enumerate(data.get("spec_refs", [])):
            refs.append({"file": s["file"], "start": s["start_line"], "end": s["end_line"],
                         "text": s["quote"], "loc": f"spec_refs.{i}"})
        for c, conflict in enumerate(data.get("spec_conflicts", [])):
            for i, s in enumerate(conflict["refs"]):
                refs.append({"file": s["file"], "start": s["start_line"], "end": s["end_line"],
                             "text": s["quote"], "loc": f"spec_conflicts.{c}.refs.{i}"})
    elif name == "actual":
        refs.append(_single(data["conclusion"], "conclusion"))
        for i, r in enumerate(data["route"]):
            refs.append(_single(r, f"route.{i}"))
        for i, need in enumerate(data.get("needs", [])):
            found = need["found_at"]["value"]
            if found != "pending":
                refs.append(_single(found, f"needs.{i}.found_at.value"))
    return refs


def target_pointing_errors(name: str, data: dict) -> list[dict]:
    """Locate may only cite Spec files. Code can only tell Spec from Target Test by the
    target_path the Agent gave, so this catches a spec reference that points at the Target Test."""
    if name != "locate":
        return []
    target = os.path.normpath(data["target_path"])
    return [_err("spec_points_to_target", f"spec_refs.{i}.file",
                 "定位的引用指向 Target Test：定位只能引 Spec 檔", s["file"])
            for i, s in enumerate(data.get("spec_refs", []))
            if os.path.normpath(s["file"]) == target]


def _norm(text: str) -> str:
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def _load(file: str, root: Path, ledger: dict) -> dict:
    """Return {'status': 'ok', 'lines': [...]}, {'status': 'missing'} or
    {'status': 'unverifiable', 'reason': ...}. Registers the fingerprint on first receipt."""
    p = root / file
    if not p.is_file():
        if file in ledger["files"]:
            return {"status": "unverifiable", "reason": "審查途中檔案不見了"}
        return {"status": "missing"}
    try:
        if p.stat().st_size > MAX_BYTES:
            return {"status": "unverifiable", "reason": "檔案太大（超過 2 MiB）"}
        raw = p.read_bytes()
    except OSError:
        return {"status": "unverifiable", "reason": "讀不到檔案"}
    if b"\x00" in raw:
        return {"status": "unverifiable", "reason": "非文字檔"}
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {"status": "unverifiable", "reason": "非 UTF-8 文字檔"}
    digest = hashlib.sha256(raw).hexdigest()
    registered = ledger["files"].get(file)
    if registered is None:
        ledger["files"][file] = {"sha256": digest, "at": now_iso()}
    elif registered["sha256"] != digest:
        return {"status": "unverifiable", "reason": "審查途中檔案被改（指紋與第一次收到時不同）"}
    return {"status": "ok", "lines": text.splitlines()}


def check_refs(name: str, refs: list[dict], root: Path, ledger: dict):
    """Return (errors, unverifiable). Unverifiable items also go into ledger['auto_problems']."""
    errors: list[dict] = []
    unverifiable: list[dict] = []
    loaded: dict[str, dict] = {}
    for r in refs:
        f = r["file"]
        if f not in loaded:
            loaded[f] = _load(f, root, ledger)
        src = loaded[f]
        if src["status"] == "missing":
            errors.append(_err("ref_file_missing", r["loc"] + ".file", f"找不到引用的檔案：{f}", f))
            continue
        if src["status"] == "unverifiable":
            item = {"file": f, "loc": r["loc"], "zh": f"無法驗證：{src['reason']}"}
            unverifiable.append(item)
            problem = {"deliverable": name, "file": f, "loc": r["loc"], "text": item["zh"]}
            if problem not in ledger["auto_problems"]:
                ledger["auto_problems"].append(problem)
            continue
        lines = src["lines"]
        if r["end"] < r["start"]:
            errors.append(_err("ref_range_reversed", r["loc"], "行號範圍倒置：結束行在起始行之前"))
        elif r["end"] > len(lines):
            errors.append(_err("ref_line_out_of_range", r["loc"],
                               f"行號超出範圍：{f} 只有 {len(lines)} 行，引用到第 {r['end']} 行"))
        else:
            original = "\n".join(lines[r["start"] - 1:r["end"]])
            if _norm(r["text"]) != _norm(original):
                errors.append(_err("ref_text_mismatch", r["loc"],
                                   "抄的字不等於原檔的整行（只忽略頭尾空白與換行）",
                                   f"{f}:{r['start']}：原檔整行是「{original}」"))
    return errors, unverifiable
