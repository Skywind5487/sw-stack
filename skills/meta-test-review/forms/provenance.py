"""Fingerprints, Git record and receipt for one review.

Code records facts only: the byte hash of the Target Test, where it lives in Git, and
whether it changed. Git state never proves an input unchanged; the sha256 does that.
The receipt is written by this script from the ledger, never by an Agent.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

RECEIPT = "receipt.json"


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def target_provenance(target: Path, mode: str = "auto") -> dict:
    """mode: auto (default) | git | non-git. Records; never commits."""
    base = {"sha256": sha_file(target),
            "note": "Git 狀態不證明輸入沒變；以 sha256 為準"}
    if mode == "non-git":
        return {"kind": "non-git", "explicit": True, **base}

    def git(*args):
        return subprocess.run(["git", "-C", str(target.parent), *args],
                              capture_output=True, text=True, timeout=10)

    try:
        top = git("rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return {"kind": "non-git", "explicit": mode == "non-git", **base}
        head = git("rev-parse", "HEAD")
        tracked = git("ls-files", "--error-unmatch", "--", str(target)).returncode == 0
        dirty = git("status", "--porcelain", "--", str(target)).stdout.strip()
        return {"kind": "git", "repo": top.stdout.strip(),
                "commit": head.stdout.strip() if head.returncode == 0 else None,
                "tracked": tracked, "dirty": bool(dirty), **base}
    except (OSError, subprocess.SubprocessError):
        return {"kind": "non-git", "explicit": False, "git_unavailable": True, **base}


def record_locate(ledger: dict, data: dict, root: Path) -> None:
    """On the locate deliverable: remember the Target Test's fingerprint and Git record."""
    target = root / data["target_path"]
    if not target.is_file():
        return  # reported as a missing reference elsewhere if it is cited; here we just skip
    ledger["target"] = {"path": data["target_path"], "provenance": target_provenance(target)}


def target_changed(ledger: dict, root: Path) -> str | None:
    """Return a Chinese reason if the Target Test changed since the locate deliverable."""
    t = ledger.get("target")
    if not t:
        return None
    p = root / t["path"]
    if not p.is_file():
        return "審查途中 Target Test 不見了"
    if sha_file(p) != t["provenance"]["sha256"]:
        return "審查途中 Target Test 被改（指紋與定位時不同）"
    return None


def write_receipt(folder: Path, ledger: dict, report: dict) -> Path:
    """Write receipt.json: which deliverables were accepted, their fingerprints, and the verdict
    the report gave. Called once the report is accepted."""
    receipt = {
        "accepted": list(ledger["accepted"]),
        "unverified": list(ledger["unverified"]),
        "received": ledger.get("received", {}),
        "cited_files": ledger.get("files", {}),
        "target": ledger.get("target"),
        "auto_problems": ledger.get("auto_problems", []),
        "answer": report.get("answer", ""),
    }
    path = folder / RECEIPT
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
