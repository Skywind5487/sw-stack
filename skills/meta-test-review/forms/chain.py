"""Shape checks for reasoning chains.

Code only checks the shape of a chain, never what a step means:
6 codes are unique and every code that is cited exists;
7 every proof step has a basis (a cited code or a cited line);
8 no basis leads back to its own step, directly or indirectly;
9 a route starts at the line that concludes, and stops at exactly one end,
  which is its last line, and never comes back to a line it already passed.

The same checks apply to the route in 實際 and to the 不變量與逐步證明 proof in 判斷.
Each check returns plain (kind, location, Chinese text) tuples; check.py turns them
into the same error objects as the format errors.
"""
from __future__ import annotations

from typing import Iterable

Issue = tuple[str, str, str]  # (kind, location, Chinese text)


def check_proof(steps: list[dict], where: str) -> list[Issue]:
    issues: list[Issue] = []
    codes: dict[str, int] = {}
    for i, step in enumerate(steps):
        code = step["code"]
        if code in codes:
            issues.append(("chain_duplicate_code", f"{where}[{i}].code",
                           f"代號重複：{code!r} 已在第 {codes[code] + 1} 步用過"))
        else:
            codes[code] = i

    graph: dict[str, list[str]] = {}
    for i, step in enumerate(steps):
        code = step["code"]
        for cited in step.get("basis_codes", []):
            if cited not in codes:
                issues.append(("chain_missing_code", f"{where}[{i}].basis_codes",
                               f"依據引用的代號不存在：{cited!r}"))
        graph.setdefault(code, []).extend(step.get("basis_codes", []))
        if not step.get("basis_codes") and not step.get("basis_refs"):
            issues.append(("chain_no_basis", f"{where}[{i}]",
                           f"推論步驟 {code!r} 沒有依據（沒有引用代號，也沒有引用行）"))

    for cycle in _cycles(graph):
        issues.append(("chain_cycle", where,
                       "依據構成循環：" + " → ".join(cycle)))
    return issues


def check_route(route: list[dict], conclusion: dict, where: str) -> list[Issue]:
    issues: list[Issue] = []
    first = route[0]
    if (first["file"], first["line"]) != (conclusion["file"], conclusion["line"]):
        issues.append(("route_not_from_conclusion", f"{where}[0]",
                       f"路線沒有從下結論的那一行出發：第一行是 {first['file']}:{first['line']}，"
                       f"結論在 {conclusion['file']}:{conclusion['line']}"))

    ends = [i for i, step in enumerate(route) if step.get("terminal")]
    if len(ends) != 1 or ends[0] != len(route) - 1:
        issues.append(("route_no_end", where,
                       "路線沒有停在一個盡頭：要有且只有一行標 terminal，而且是最後一行"))

    seen: set[tuple[str, int]] = set()
    for i, step in enumerate(route):
        key = (step["file"], step["line"])
        if key in seen:
            issues.append(("route_loop", f"{where}[{i}]",
                           f"路線繞回已經走過的行：{key[0]}:{key[1]}"))
        seen.add(key)
    return issues


def check_deliverable(name: str, data: dict) -> list[Issue]:
    """Run the chain checks that belong to one deliverable. Called after the form validates."""
    if name == "actual":
        return check_route(data["route"], data["conclusion"], "actual.route")
    if name == "judgment":
        return check_proof(data["invariant"]["steps"], "judgment.invariant.steps")
    return []


def _cycles(graph: dict[str, list[str]]) -> list[list[str]]:
    """Every cycle found by depth-first search, each reported once (by its set of codes)."""
    white, grey, black = 0, 1, 2
    color: dict[str, int] = {}
    stack: list[str] = []
    found: list[list[str]] = []
    seen: set[frozenset[str]] = set()

    def visit(node: str) -> None:
        color[node] = grey
        stack.append(node)
        for nxt in graph.get(node, []):
            if nxt not in graph:
                continue  # a missing code is reported by check_proof, not here
            state = color.get(nxt, white)
            if state == grey:
                cycle = stack[stack.index(nxt):] + [nxt]
                key = frozenset(cycle)
                if key not in seen:
                    seen.add(key)
                    found.append(cycle)
            elif state == white:
                visit(nxt)
        stack.pop()
        color[node] = black

    for node in graph:
        if color.get(node, white) == white:
            visit(node)
    return found
