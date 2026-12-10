"""Batch entry point: many Target Tests in one run.

Usage:
  python3 batch.py start REVIEWS_ROOT --targets TARGETS.json --model NAME [--root SOURCE_ROOT]
                    [--run-mode one_agent|two_subagents] [--agents N]
  python3 batch.py check REVIEWS_ROOT RUN [--root SOURCE_ROOT] [--only TARGET_ID]
  python3 batch.py report REVIEWS_ROOT RUN
  python3 batch.py query REVIEWS_ROOT RUN QUERY_JSON
  python3 batch.py rereview REVIEWS_ROOT RUN --root SOURCE_ROOT
  python3 batch.py compare REVIEWS_ROOT OLD_RUN NEW_RUN
  python3 batch.py mark REVIEWS_ROOT RUN TARGET CODE --reason REASON

RUN is a run id, or 上次 (the latest run) or 上上次 (the one before it).
TARGETS.json is a list of {"path": "...", "tests": ["test_a", ...]}; each test is one Target
Test, identified by file path plus test name.

Layout (fixed, so any earlier run, Target Test or round can be found again):
  REVIEWS_ROOT/runs/index.json                         run ids in order
  REVIEWS_ROOT/runs/RUN/run.json                       the run: model, run mode, agents, targets
  REVIEWS_ROOT/runs/RUN/targets/SLUG/round-1/          one review folder per Target Test (check.py)
  REVIEWS_ROOT/runs/RUN/integrated-report.json|.md     the one integrated report of the run

`check` runs check.py on each unfinished Target Test (finished ones are skipped, so a run that was
interrupted only fills what was not yet delivered). For each one it keeps going while the next
deliverable is already in the folder, so one check takes in everything handed in so far; it stops
at the first rejection or at the first deliverable not yet handed in. `--only` checks just one
Target Test. Then it writes the report. The root given at start is remembered in run.json, so check
needs --root only to override it. Paths in TARGETS.json are relative to that root.
`rereview` starts a new run (round N+1) for only the Target Tests whose file changed since they
were located, or that never finished; the rest are carried over and get no folder.
`compare` lists the issue codes that disappeared and appeared between two runs, for the Target
Tests the newer run reviewed. `mark` records a wrong finding with a required reason in
REVIEWS_ROOT/marks.json, for later use as a historical counterexample.
`query` returns only the fields named in QUERY_JSON: {"select": [ids or "*"], "fields": [...]};
with no fields it returns four: target, status, result, severity.
Code only does bookkeeping and reads; the meaning of any finding is never decided here.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check  # noqa: E402
import provenance  # noqa: E402
import integrate  # noqa: E402
import refs  # noqa: E402
import schema  # noqa: E402

RUN_MODES = ("one_agent", "two_subagents")
DEFAULT_FIELDS = ["target", "status", "result", "severity"]
FIELDS = ["target", "path", "test", "status", "result", "severity", "issue_count", "pending",
          "problems", "warnings", "next", "run_mode", "small_report"]
POINTERS = {"上次": -1, "上上次": -2}
MARKS = "marks.json"


class UsageError(Exception):
    pass


def _json_out(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False))


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _index_path(reviews: Path) -> Path:
    return reviews / "runs" / "index.json"


def _runs(reviews: Path) -> list[str]:
    p = _index_path(reviews)
    return _read_json(p)["runs"] if p.exists() else []


def resolve_run(reviews: Path, run: str) -> str:
    """A run id, or 上次 / 上上次. Raises UsageError when no such run exists."""
    runs = _runs(reviews)
    if run in POINTERS:
        try:
            return runs[POINTERS[run]]
        except IndexError:
            raise UsageError(f"找不到 {run}：這個審查根目錄還沒有那麼多次 run")
    if run not in runs:
        raise UsageError(f"找不到 run：{run}")
    return run


def _slug(path: str, test: str) -> str:
    digest = hashlib.sha256(f"{path}::{test}".encode("utf-8")).hexdigest()[:8]
    readable = re.sub(r"[^\w.-]+", "_", f"{path}__{test}").strip("_")[:80]
    return f"{readable}-{digest}"


def _new_run_id() -> str:
    stamp = refs.now_iso().replace("-", "").replace(":", "").replace("+0000", "").replace("+00:00", "")
    return f"{stamp}-{uuid.uuid4().hex[:6]}"


def start(reviews: Path, targets_file: Path, model: str, run_mode: str, agents: int,
          root: Path | None = None) -> dict:
    if run_mode not in RUN_MODES:
        raise UsageError(f"跑法不合法：{run_mode}（只認得 one_agent、two_subagents）")
    if agents < 1:
        raise UsageError("Agent 數至少要 1")
    spec = json.loads(targets_file.read_text(encoding="utf-8"))
    entries = []
    seen: set[str] = set()
    for item in spec:
        for test in item["tests"]:
            tid = f"{item['path']}::{test}"
            if tid in seen:
                raise UsageError(f"同一個 Target Test 列了兩次：{tid}")
            seen.add(tid)
            entries.append({"id": tid, "path": item["path"], "test": test, "slug": _slug(item["path"], test)})
    if not entries:
        raise UsageError("沒有要審的 Target Test")

    run_id = _new_run_id()
    run_dir = reviews / "runs" / run_id
    targets = []
    for e in entries:
        folder = run_dir / "targets" / e["slug"] / "round-1"
        folder.mkdir(parents=True)
        targets.append({**e, "round": 1, "folder": str(folder)})
    warnings = []
    if run_mode == "one_agent":
        warnings.append("一個 Agent 全做：預想與實際不獨立，就算全過也只是「通過（有保留）」")
    run = {"schema_version": schema.SCHEMA_VERSION, "run_id": run_id,
           "created_at": refs.now_iso(), "model": model, "run_mode": run_mode,
           "agents": agents, "warnings": warnings, "targets": targets,
           "root": str(root) if root is not None else None}
    _write_json(run_dir / "run.json", run)
    runs = _runs(reviews) + [run_id]
    _write_json(_index_path(reviews), {"schema_version": schema.SCHEMA_VERSION, "runs": runs})
    return {"schema_version": schema.SCHEMA_VERSION, "run_id": run_id,
            "targets": [{"id": t["id"], "folder": t["folder"]} for t in targets]}


def _save_run(reviews: Path, run: dict) -> None:
    run_dir = reviews / "runs" / run["run_id"]
    _write_json(run_dir / "run.json", run)
    _write_json(_index_path(reviews), {"schema_version": schema.SCHEMA_VERSION,
                                       "runs": _runs(reviews) + [run["run_id"]]})


def _complete(folder: Path) -> bool:
    ledger = folder / "ledger.json"
    if not ledger.exists():
        return False
    return set(schema.ORDER) <= set(_read_json(ledger).get("accepted", []))


def _record(run_dir: Path, run: dict, target: dict) -> dict:
    folder = Path(target["folder"])
    complete = _complete(folder)

    def load(name):
        p = folder / f"{name}.json"
        return _read_json(p) if p.exists() else None

    small = load("small-report")
    ledger = load("ledger")
    next_name = None
    if not complete:
        pending = [n for n in schema.ORDER if not ledger or n not in ledger.get("accepted", [])]
        next_name = pending[0] if pending else None
    return {"id": target["id"], "path": target["path"], "test": target["test"], "folder": folder,
            "complete": complete, "next": next_name, "small": small,
            "judgment": load("judgment") if complete or small else None,
            "locate": load("locate") or {}, "report": load("report") if complete else None}


def integrate_run(reviews: Path, run_id: str) -> dict:
    run_dir = reviews / "runs" / run_id
    run = _read_json(run_dir / "run.json")
    recs = [_record(run_dir, run, t) for t in run["targets"]]
    integrated = integrate.build(run, recs)
    _write_json(run_dir / "integrated-report.json", integrated)
    (run_dir / "integrated-report.md").write_text(integrate.render_markdown(integrated), encoding="utf-8")
    return integrated


ACCEPTED_RESULTS = ("通過", "收下（驗收未過）")


def _check_all_handed_in(folder: Path, root: Path) -> list[dict]:
    """check.py on one folder, once per deliverable that is already there, in order."""
    outs = []
    while True:
        out = check.check_folder(folder, root=root)
        outs.append(out)
        if out["result"] not in ACCEPTED_RESULTS or out["next"] is None:
            return outs
        if not (folder / f"{out['next']}.json").exists():
            return outs


def check_run(reviews: Path, run_id: str, root: Path | None = None, only: str | None = None) -> dict:
    run_dir = reviews / "runs" / run_id
    run = _read_json(run_dir / "run.json")
    if root is None:
        root = Path(run["root"]) if run.get("root") else Path.cwd()
    if only is not None and only not in {t["id"] for t in run["targets"]}:
        raise UsageError(f"這一次 run 沒有這個 Target Test：{only}")
    ran, skipped = [], []
    for t in run["targets"]:
        if only is not None and t["id"] != only:
            continue
        folder = Path(t["folder"])
        if _complete(folder):
            skipped.append(t["id"])
            continue
        outs = _check_all_handed_in(folder, root)
        last = outs[-1]
        ran.append({"id": t["id"], "steps": [[o["deliverable"], o["result"]] for o in outs],
                    "deliverable": last["deliverable"], "result": last["result"],
                    "errors": last["errors"], "next": last["next"]})
    integrated = integrate_run(reviews, run_id)
    return {"schema_version": schema.SCHEMA_VERSION, "run_id": run_id,
            "ran": ran, "skipped": skipped, "integrated": integrated}


def _fingerprint_of(folder: Path) -> str | None:
    """The fingerprint locked when the Target Test was located, or None if never located."""
    ledger = folder / "ledger.json"
    if not ledger.exists():
        return None
    target = _read_json(ledger).get("target")
    return target["provenance"]["sha256"] if target else None


def rereview(reviews: Path, prev_run_id: str, root: Path) -> dict:
    """A new run with round N+1 only for the Target Tests whose file changed (or that never
    finished). Unchanged and finished ones are carried over and get no folder."""
    prev = _read_json(reviews / "runs" / prev_run_id / "run.json")
    run_id = _new_run_id()
    run_dir = reviews / "runs" / run_id
    targets, carried = [], []
    for t in prev["targets"]:
        old_folder = Path(t["folder"])
        current = root / t["path"]
        unchanged = (current.is_file() and provenance.sha_file(current) == _fingerprint_of(old_folder)
                     and _complete(old_folder))
        if unchanged:
            carried.append(t["id"])
            continue
        rnd = t.get("round", 1) + 1
        folder = run_dir / "targets" / t["slug"] / f"round-{rnd}"
        folder.mkdir(parents=True)
        targets.append({"id": t["id"], "path": t["path"], "test": t["test"], "slug": t["slug"],
                        "round": rnd, "folder": str(folder)})
    warnings = list(prev.get("warnings", []))
    if not targets:
        warnings.append("沒有指紋變了的 Target Test，這一輪沒有重審任何東西")
    run = {"schema_version": schema.SCHEMA_VERSION, "run_id": run_id, "base_run": prev_run_id,
           "created_at": refs.now_iso(), "model": prev["model"], "run_mode": prev["run_mode"],
           "agents": prev["agents"], "warnings": warnings, "carried": carried, "targets": targets}
    _save_run(reviews, run)
    return {"schema_version": schema.SCHEMA_VERSION, "run_id": run_id, "base_run": prev_run_id,
            "reviewed": [t["id"] for t in targets], "carried": carried,
            "warnings": warnings, "targets": [{"id": t["id"], "folder": t["folder"]} for t in targets]}


def compare(reviews: Path, old_id: str, new_id: str) -> dict:
    """Before and after two rounds, by fixed issue codes. Only the Target Tests the newer run
    reviewed are compared; the others did not change and were not looked at again."""
    old = {r["id"]: r for r in integrate_run(reviews, old_id)["targets"]}
    new_report = integrate_run(reviews, new_id)
    new_run = _read_json(reviews / "runs" / new_id / "run.json")
    reviewed = [t["id"] for t in new_run["targets"]]
    new = {r["id"]: r for r in new_report["targets"]}
    disappeared, appeared = [], []
    for tid in reviewed:
        before = set(old.get(tid, {}).get("codes", []))
        after = set(new.get(tid, {}).get("codes", []))
        disappeared += [{"target": tid, "code": c} for c in sorted(before - after)]
        appeared += [{"target": tid, "code": c} for c in sorted(after - before)]
    return {"schema_version": schema.SCHEMA_VERSION, "base_run": old_id, "new_run": new_id,
            "reviewed": reviewed, "carried": new_run.get("carried", []),
            "disappeared": disappeared, "new": appeared, "coverage": new_report["coverage"]}


def mark(reviews: Path, run_id: str, target_id: str, code: str, reason: str) -> dict:
    """Record that one finding is a wrong judgment, with the user's reason. Kept in
    reviews/marks.json for later use as a historical counterexample."""
    if not reason.strip():
        raise UsageError("標記誤判要附理由（理由不能是空的）")
    report = integrate_run(reviews, run_id)
    row = next((r for r in report["targets"] if r["id"] == target_id), None)
    if row is None:
        raise UsageError(f"這一次 run 沒有這個 Target Test：{target_id}")
    if code not in row["codes"]:
        raise UsageError(f"這個 Target Test 沒有代號 {code} 的問題")
    texts = [t for g in report["groups"] if g["code"] == code and target_id in g["targets"]
             for t in g["texts"]]
    record = {"run_id": run_id, "target": target_id, "code": code, "text": "；".join(texts),
              "reason": reason.strip(), "marked_at": refs.now_iso()}
    path = reviews / MARKS
    data = _read_json(path) if path.exists() else {"schema_version": schema.SCHEMA_VERSION, "marks": []}
    data["marks"].append(record)
    _write_json(path, data)
    return {"schema_version": schema.SCHEMA_VERSION, **record}


def query(reviews: Path, run_id: str, q: dict) -> dict:
    fields = q.get("fields", DEFAULT_FIELDS)
    bad = [f for f in fields if f not in FIELDS]
    if bad:
        raise UsageError(f"不認得的欄位：{'、'.join(bad)}（可用：{'、'.join(FIELDS)}）")
    integrated = _read_json(reviews / "runs" / run_id / "integrated-report.json")
    rows = {r["id"]: r for r in integrated["targets"]}
    select = q.get("select", ["*"])
    ids = list(rows) if select == ["*"] else select
    missing = [i for i in ids if i not in rows]
    if missing:
        raise UsageError(f"找不到 Target Test：{'、'.join(missing)}")
    out_rows = []
    for tid in ids:
        r = rows[tid]
        values = {"target": tid, "path": r["path"], "test": r["test"], "status": r["status"],
                  "result": r["result"], "severity": r["severity"], "issue_count": r["issue_count"],
                  "pending": r["pending"], "problems": r["problems"], "warnings": r["warnings"],
                  "next": r["next"], "run_mode": r["run_mode"], "small_report": r["small_report"]}
        out_rows.append({f: values[f] for f in fields})
    return {"schema_version": schema.SCHEMA_VERSION, "run_id": run_id, "fields": fields, "rows": out_rows}


def _arg(args: list[str], flag: str, default=None):
    if flag in args:
        i = args.index(flag)
        if i + 1 >= len(args):
            raise UsageError(f"{flag} 後面要接值")
        return args[i + 1]
    return default


def main(argv: list[str]) -> int:
    args = argv[1:]
    if not args:
        print("用法：batch.py start|check|report|query|rereview|compare|mark ...", file=sys.stderr)
        return 2
    cmd, rest = args[0], args[1:]
    try:
        if cmd == "start":
            reviews = Path(rest[0])
            root = _arg(rest, "--root")
            out = start(reviews, Path(_arg(rest, "--targets")), _arg(rest, "--model", "unknown"),
                        _arg(rest, "--run-mode", "one_agent"), int(_arg(rest, "--agents", "1")),
                        Path(root) if root else None)
            _json_out(out)
            return 0
        reviews = Path(rest[0])
        if cmd == "compare":
            _json_out(compare(reviews, resolve_run(reviews, rest[1]), resolve_run(reviews, rest[2])))
            return 0
        run_id = resolve_run(reviews, rest[1])
        if cmd == "rereview":
            root = Path(_arg(rest, "--root", Path.cwd()))
            _json_out(rereview(reviews, run_id, root))
            return 0
        if cmd == "mark":
            if len(rest) < 4:
                raise UsageError("用法：batch.py mark REVIEWS RUN TARGET CODE --reason 理由")
            _json_out(mark(reviews, run_id, rest[2], rest[3], _arg(rest, "--reason", "")))
            return 0
        if cmd == "check":
            root = _arg(rest, "--root")
            _json_out(check_run(reviews, run_id, Path(root) if root else None,
                                _arg(rest, "--only")))
            return 0
        if cmd == "report":
            _json_out(integrate_run(reviews, run_id))
            return 0
        if cmd == "query":
            raw = rest[2]
            q = json.loads(Path(raw).read_text(encoding="utf-8")) if Path(raw).is_file() else json.loads(raw)
            result = query(reviews, run_id, q)
            _json_out(result)
            return 0
        raise UsageError(f"不認得的指令：{cmd}")
    except UsageError as exc:
        _json_out({"schema_version": schema.SCHEMA_VERSION, "error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
