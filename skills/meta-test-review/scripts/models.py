"""Pydantic records for the read-only Meta-test.

Code checks only what needs no meaning: fields present, enumerations,
ids that must match, and verdicts that contradict their own answers.
Whether a reading is right is never decided here.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

Status = Literal["done", "fail", "undetermined"]
Verdict3 = Literal["pass", "fail", "undetermined"]
YesNo = Literal["yes", "no", "unclear"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LineRef(Strict):
    """A cited line of the Target Test. `text` is copied from that line."""

    line: int = Field(ge=1)
    text: str = Field(min_length=1)


class PathStep(Strict):
    """One step of an acquisition path: a cited line, or a semantic step
    such as the prompt handed to a scoring Agent and its answer."""

    kind: Literal["line", "semantic"]
    ref: Optional[LineRef] = None
    description: str = Field(min_length=1)

    @model_validator(mode="after")
    def _line_needs_ref(self):
        if self.kind == "line" and self.ref is None:
            raise ValueError("kind=line 需要 ref（行號與該行文字）")
        return self


class Envelope(Strict):
    """What the reviewing Agent submits for every Step."""

    status: Status
    reason: Optional[str] = None
    evidence: list[str] = []
    question: Optional[str] = None
    output: Optional[dict] = None
    # Self-declaration required on A/B steps in two-agent mode (the default).
    # It is a pledge, not proof: the CLI cannot see the reviewer's context.
    context_declaration: Optional[Literal["fresh", "seen_other_side"]] = None

    @model_validator(mode="after")
    def _exit_needs_reason(self):
        if self.status == "done":
            if self.output is None:
                raise ValueError("status=done 需要 output")
        else:
            if not (self.reason and self.reason.strip()):
                raise ValueError("status 不是 done 時一定要寫 reason")
            if not self.evidence:
                raise ValueError("status 不是 done 時一定要附 evidence")
        return self


# ---------- stage A: Spec only ----------


class SubItem(Strict):
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    spec_quote: str = Field(min_length=1)


class A1Out(Strict):
    spec_quote: str = Field(min_length=1)
    sub_items: list[SubItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self):
        ids = [s.id for s in self.sub_items]
        if len(ids) != len(set(ids)):
            raise ValueError("sub_items 的 id 不可重複")
        return self


class Needed(Strict):
    id: str = Field(min_length=1)
    description: str = Field(min_length=1)


class Criterion(Strict):
    text: str = Field(min_length=1)
    spec_quote: str = Field(min_length=1)


class GoldSource(Strict):
    kind: Literal["spec", "person", "agent_code_loop", "other"]
    description: str = Field(min_length=1)


class ExpectedObserved(Strict):
    how_obtained: str = Field(min_length=1)
    how_tested: str = Field(min_length=1)


class Case(Strict):
    id: str = Field(min_length=1)
    kind: Literal["happy_true", "happy_error", "type1", "type2", "mutation", "metamorphic"]
    description: str = Field(min_length=1)
    spec_expects: Literal["pass", "fail", "unchanged"]


REQUIRED_CASE_KINDS = {"happy_true", "happy_error", "type1", "type2"}
# planned mutations and metamorphic relations are part of the lock.
# Each is either planned (at least one case) or explicitly justified as not applicable.
PLANNED_KINDS = ("mutation", "metamorphic")


class A2Item(Strict):
    sub_item_id: str
    needed_data: list[Needed] = Field(min_length=1)
    pass_criterion: Criterion
    expected_gold: GoldSource
    expected_observed: ExpectedObserved
    cases: list[Case] = Field(min_length=4)
    not_applicable: dict[str, str] = {}

    @model_validator(mode="after")
    def _case_kinds(self):
        kinds = {c.kind for c in self.cases}
        missing = REQUIRED_CASE_KINDS - kinds
        if missing:
            raise ValueError(f"cases 缺少種類：{sorted(missing)}")
        for k, why in self.not_applicable.items():
            if k not in PLANNED_KINDS:
                raise ValueError(f"not_applicable 只能填 {PLANNED_KINDS}，不能填 {k}")
            if not why.strip():
                raise ValueError(f"not_applicable[{k}] 要寫理由")
            if k in kinds:
                raise ValueError(f"{k} 已經有 case，不可又標不適用")
        for k in PLANNED_KINDS:
            if k not in kinds and k not in self.not_applicable:
                raise ValueError(f"{k} 要嘛至少預想一個 case，要嘛在 not_applicable 寫理由")
        return self


class MergeRule(Strict):
    text: str = Field(min_length=1)
    spec_quote: Optional[str] = None
    uses_default: bool


class A2Out(Strict):
    items: list[A2Item] = Field(min_length=1)
    merge_rule: MergeRule

    @model_validator(mode="after")
    def _unique(self):
        need = [n.id for i in self.items for n in i.needed_data]
        if len(need) != len(set(need)):
            raise ValueError("needed_data 的 id 在整份 A2 裡不可重複")
        cases = [c.id for i in self.items for c in i.cases]
        if len(cases) != len(set(cases)):
            raise ValueError("cases 的 id 在整份 A2 裡不可重複")
        if not self.merge_rule.uses_default and not self.merge_rule.spec_quote:
            raise ValueError("不用預設合併表時，merge_rule 要附 spec_quote")
        return self


# ---------- stage B: Target Test code ----------


class B1Out(Strict):
    conclusion_lines: list[LineRef] = Field(min_length=1)


class Endpoint(Strict):
    kind: Literal["real_object", "fake_object", "hard_coded", "file", "other"]
    ref: Optional[LineRef] = None
    description: str = Field(min_length=1)


class Route(Strict):
    id: str = Field(min_length=1)
    from_line: int = Field(ge=1)
    steps: list[PathStep] = []
    endpoint: Endpoint


class B2Out(Strict):
    routes: list[Route] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self):
        ids = [r.id for r in self.routes]
        if len(ids) != len(set(ids)):
            raise ValueError("routes 的 id 不可重複")
        return self


class Obtained(Strict):
    needed_id: str
    ref: Optional[LineRef] = None
    note: str = Field(min_length=1)


class B3Out(Strict):
    obtained: list[Obtained] = Field(min_length=1)


class Handling(Strict):
    needed_id: str
    refs: list[LineRef] = []
    result: Literal["fail", "undetermined", "pass", "unhandled"]
    description: str = Field(min_length=1)

    @model_validator(mode="after")
    def _refs(self):
        if self.result != "unhandled" and not self.refs:
            raise ValueError("有處理時要附行號；沒寫處理就填 result=unhandled")
        return self


class B4Out(Strict):
    handling: list[Handling] = Field(min_length=1)


class Plain(Strict):
    text: str = Field(min_length=1)
    refs: list[LineRef] = []


class GoldActual(Strict):
    source_description: str = Field(min_length=1)
    steps: list[PathStep] = Field(min_length=1)


class B5Out(Strict):
    criterion: Plain
    merge: Plain
    gold_actual: GoldActual

    @model_validator(mode="after")
    def _crit_refs(self):
        if not self.criterion.refs:
            raise ValueError("criterion 要附行號")
        return self


# ---------- stage D: judgments ----------


class Finding(Strict):
    question: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    gold: str = Field(min_length=1)
    observed: str = Field(min_length=1)
    target_lines: list[int] = []
    links: list[str] = []


class Judgment(Strict):
    verdict: Verdict3
    reason: str = Field(min_length=1)
    evidence: list[str] = Field(min_length=1)
    findings: list[Finding] = []

    # `_problem` is True when any answer the Agent itself gave is "no" or
    # "unclear" in the unsupportive direction: pass is then rejected
    # (uncertainty never becomes pass). Code does not decide
    # which answer is true, only that the verdict agrees with the answers.
    def _problem(self) -> bool:  # overridden per item
        return False

    @model_validator(mode="after")
    def _consistent(self):
        if self.verdict == "fail" and not self.findings:
            raise ValueError("verdict=fail 要至少一份 finding")
        if self.verdict == "pass" and self.findings:
            raise ValueError("verdict=pass 不可附 finding")
        if self._problem() and self.verdict == "pass":
            raise ValueError("你自己的回答指出了問題，verdict 不可是 pass")
        return self


class EndpointJudgment(Strict):
    route_id: str
    acceptable: YesNo
    why: str = Field(min_length=1)


class D1Out(Judgment):
    endpoints: list[EndpointJudgment] = Field(min_length=1)

    def _problem(self):
        return any(e.acceptable != "yes" for e in self.endpoints)


class D3Out(Judgment):
    gold_path: list[PathStep] = Field(min_length=1)
    observed_path: list[PathStep] = Field(min_length=1)
    expected_vs_actual_gold: str = Field(min_length=1)
    gold_matches_expected: YesNo
    expected_vs_actual_observed: str = Field(min_length=1)
    observed_matches_expected: YesNo
    # Literal path identity is not required: a different observed path is fine
    # if the Agent judges it still satisfies the Spec (with a reason).
    alternative_observed_satisfies_spec: Optional[YesNo] = None
    paths_influence_each_other: YesNo

    @model_validator(mode="after")
    def _alt(self):
        if self.observed_matches_expected != "yes" and self.alternative_observed_satisfies_spec is None:
            raise ValueError("observed 跟預想不同（或不確定）時，要回答 alternative_observed_satisfies_spec")
        return self

    def _problem(self):
        observed_ok = self.observed_matches_expected == "yes" or self.alternative_observed_satisfies_spec == "yes"
        return self.paths_influence_each_other != "no" or self.gold_matches_expected != "yes" or not observed_ok


class Comparison(Strict):
    sub_item_id: str
    same_as_spec: YesNo
    difference: str = ""
    accompanying_measures: Optional[str] = None


class D4Out(Judgment):
    comparisons: list[Comparison] = Field(min_length=1)

    def _problem(self):
        return any(
            c.same_as_spec == "unclear" or (c.same_as_spec == "no" and not c.accompanying_measures)
            for c in self.comparisons
        )


class Extra(Strict):
    """Agent's classification of one B2 route (every route, not only those C hints at)."""

    route_id: str
    classification: Literal["needed_by_spec", "spec_mentions", "spec_silent", "plumbing", "unclear"]
    needed_id: Optional[str] = None
    spec_quote: Optional[str] = None
    why: str = Field(min_length=1)

    @model_validator(mode="after")
    def _quote(self):
        if self.classification == "spec_mentions" and not self.spec_quote:
            raise ValueError("spec_mentions 要附 spec_quote")
        if self.classification == "needed_by_spec" and not self.needed_id:
            raise ValueError("needed_by_spec 要填 needed_id")
        return self


class D6Out(Judgment):
    extras: list[Extra] = Field(min_length=1)

    def _problem(self):
        return any(e.classification in ("spec_silent", "unclear") for e in self.extras)


class Usage(Strict):
    needed_id: str
    used: YesNo
    route_ids: list[str] = []
    why: str = Field(min_length=1)


class D5Out(Judgment):
    """Q5: is each datum the Spec needs actually used by a route into the conclusion?"""

    usages: list[Usage] = Field(min_length=1)

    @model_validator(mode="after")
    def _used_needs_route(self):
        for u in self.usages:
            if u.used == "yes" and not u.route_ids:
                raise ValueError(f"{u.needed_id} 填 used=yes 要列出 route_ids")
        return self

    def _problem(self):
        return any(u.used != "yes" for u in self.usages)


class HandlingCheck(Strict):
    needed_id: str
    acceptable: YesNo
    why: str = Field(min_length=1)


class D7Out(Judgment):
    checks: list[HandlingCheck] = Field(min_length=1)

    def _problem(self):
        return any(c.acceptable != "yes" for c in self.checks)


class Answer(Strict):
    answer: YesNo
    why: str = Field(min_length=1)


class D8Out(Judgment):
    same_as_spec_merge: YesNo
    any_sub_fail_makes_fail: Answer
    skipped_or_undetermined_counted_as_pass: Answer
    zero_sub_conclusions_pass: Answer
    sub_item_left_out: Answer

    def _problem(self):
        return (
            self.same_as_spec_merge != "yes"
            or self.any_sub_fail_makes_fail.answer != "yes"
            or self.skipped_or_undetermined_counted_as_pass.answer != "no"
            or self.zero_sub_conclusions_pass.answer != "no"
            or self.sub_item_left_out.answer != "no"
        )


class CaseApplication(Strict):
    """One locked case applied to the warrant.

    For spec_expects=pass/fail cases: x_holds / s_holds only (after-values absent).
    For spec_expects=unchanged (metamorphic) cases: x_holds / s_holds are the
    baseline values and x_holds_after / s_holds_after the transformed values.
    Whether they match the lock is checked by the CLI (context_errors).
    """

    case_id: str
    # All four values are PREDICTIONS made by reading the Target Test code
    # statically; nothing is executed (the Meta-test is read-only).
    x_holds: YesNo
    s_holds: YesNo
    x_holds_after: Optional[YesNo] = None
    s_holds_after: Optional[YesNo] = None
    why: str = Field(min_length=1)
    evidence: list[str] = Field(min_length=1, description="static evidence for the prediction, e.g. line numbers")

    @property
    def uncertain(self) -> bool:
        return "unclear" in (self.x_holds, self.s_holds, self.x_holds_after, self.s_holds_after)

    @property
    def breaks_warrant(self) -> bool:
        """Warrant predicate: in every state of the case, X and S agree.
        X=yes with S=no (or the reverse) is a counterexample in ANY state,
        even when both are invariant before/after. Uncertainty never supports pass.
        Whether the locked metamorphic relation itself holds is a separate
        predicate (`relation_inconsistent`, compared with the lock by the CLI)."""
        if self.uncertain:
            return True
        if self.x_holds != self.s_holds:
            return True
        return self.x_holds_after is not None and self.s_holds_after is not None and self.x_holds_after != self.s_holds_after


class DWOut(Judgment):
    warrant: str = Field(min_length=1, description="因為 X，所以 Spec 某條成立")
    applications: list[CaseApplication] = Field(min_length=1)

    def _problem(self):
        return any(a.breaks_warrant for a in self.applications)


class Panic(Strict):
    step: str
    kind: Literal["target_defect", "cannot_continue"]
    reason: str = Field(min_length=1)
    evidence: list[str] = Field(min_length=1)


STEP_MODELS = {
    "A1": A1Out,
    "A2": A2Out,
    "B1": B1Out,
    "B2": B2Out,
    "B3": B3Out,
    "B4": B4Out,
    "B5": B5Out,
    "D1": D1Out,
    "D3": D3Out,
    "D4": D4Out,
    "D5": D5Out,
    "D6": D6Out,
    "D7": D7Out,
    "D8": D8Out,
    "DW": DWOut,
}
