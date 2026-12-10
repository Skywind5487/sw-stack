"""The five deliverable forms of the read-only Meta-test.
Each form is a pydantic model. Its field descriptions are the instructions the Agent
reads: the Agent fills a form by reading these models, not by reading any other format
note. Only format is checked here: fields present, types, listed options, schema_version,
and "unknown needs a reason". Whether a reading is right is never decided by code.
"""
from __future__ import annotations
from typing import Generic, Literal, TypeVar, Union
from pydantic import BaseModel, ConfigDict, Field, model_validator
SCHEMA_VERSION = "meta-test-forms/1"
ORDER = ["locate", "expect", "actual", "judgment", "report"]
T = TypeVar("T")
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")
class Problem(Strict):
    text: str = Field(min_length=1, description="遇到的問題，例如沒有 Spec、Spec 是猜的、某條路線追不下去、某項資料找不到")
    where: str = Field(default="", description="問題出在哪裡（檔案、行號或交付項目）")
class Common(Strict):
    schema_version: str = Field(description=f"固定填 {SCHEMA_VERSION}")
    run_mode: Literal["one_agent", "two_subagents"] = Field(
        description="跑法：one_agent 一個 Agent 全做；two_subagents 兩個 subagent")
    by: str = Field(min_length=1, description="做這份交付項目的 Agent 或人")
    problems: list[Problem] = Field(
        default_factory=list, description="做的過程中當下遇到的所有問題；沒有就填空陣列")
    halt: bool = Field(default=False, description="發現重大不對勁、要中斷並回退時填 true")
    halt_reason: str = Field(default="", description="halt 為 true 時說明為什麼中斷")
    @model_validator(mode="after")
    def _halt_needs_reason(self):
        if self.halt and not self.halt_reason.strip():
            raise ValueError("halt 為 true 時要附 halt_reason")
        return self
class Semantic(BaseModel, Generic[T]):
    """A semantic field: either a real value, or the word unknown plus a reason."""
    value: Union[T, Literal["unknown"]] = Field(
        description="答案；真的答不出來就填字串 unknown")
    reason: str = Field(default="", description="填 unknown 時必填：為什麼答不出來")
    @model_validator(mode="after")
    def _unknown_needs_reason(self):
        if self.value == "unknown" and not self.reason.strip():
            raise ValueError("填 unknown 時要附理由（reason）")
        return self
class Ref(Strict):
    file: str = Field(min_length=1, description="檔案路徑")
    line: int = Field(ge=1, description="行號（從 1 起算）")
    text: str = Field(min_length=1, description="該行原文，從檔案整行抄")
class RouteStep(Ref):
    terminal: bool = Field(default=False, description="這一行是路線的盡頭（字面值、輸入資料、外部來源等）；整條路線要有且只有一行標 true，而且在最後一行。盡頭可以在別的檔案（例如 fixture 檔），照樣用 file 與 line 指過去")
# ---- 1. 定位 ----------------------------------------------------------------
class SpecRef(Strict):
    file: str = Field(min_length=1, description="Spec 檔案路徑")
    start_line: int = Field(ge=1, description="Spec 段落起始行")
    end_line: int = Field(ge=1, description="Spec 段落結束行")
    quote: str = Field(min_length=1, description="Spec 段落原文，從 Spec 抄")
class GitState(Strict):
    commit_sha: str = Field(pattern=r"^[0-9a-f]{40}$", description="目前 commit 的完整 SHA")
    uncommitted: bool = Field(description="是否有未提交的修改")
class SpecConflict(Strict):
    id: str = Field(min_length=1, description="矛盾的代號，例如 C1；預想要用同一個代號說明採用哪一邊")
    text: str = Field(min_length=1, description="白話說明兩段怎麼矛盾")
    refs: list[SpecRef] = Field(min_length=2, description="矛盾的兩段（至少兩段）Spec 原文，每段都要從 Spec 抄")
class LocateForm(Common):
    """定位：找出 Target Test 對應 Spec 的哪幾段。只能交 Spec 段落，不得帶出 Target Test 的內容。
    Spec 的問題（猜的、矛盾、缺）寫在這裡，不要寫進 Target Test 的錯。"""
    target_path: str = Field(min_length=1, description="要審的 Target Test 檔案路徑；路徑相對於 start 時給的 --root")
    test_names: list[str] = Field(
        description="Target Test 裡的測試名稱陣列；每個元素是 '檔案路徑::測試函式名'，例如 tests/test_x.py::test_y，與 targets.json 的 id 相同")
    purpose: Semantic[str] = Field(description="這份 Target Test 想驗證什麼，一句話；物件格式為 {value, reason}，答不出來 value 填 unknown 並在 reason 寫原因")
    spec_status: Literal["found", "guessed", "none"] = Field(
        description="found 找到 Spec；guessed 沒有 Spec，自己猜了一份；none 沒有且不猜")
    spec_refs: list[SpecRef] = Field(
        default_factory=list, description="對應的 Spec 段落（found 時至少一段）。不能引 Target Test 的行")
    spec_conflicts: list[SpecConflict] = Field(
        default_factory=list, description="Spec 自相矛盾的地方；沒有就填空陣列。有矛盾時，預想要逐條寫明採用哪一邊")
    guess_basis: str = Field(
        default="", description="guessed 時必填：猜的依據（Target Test 的哪些說明文字或註解）")
    git: Union[Literal["非 Git"], GitState] = Field(
        description="Git 狀態：目標是 Git 倉庫就填 commit SHA 與是否有未提交修改；否則填「非 Git」")
    @model_validator(mode="after")
    def _spec_status_needs_evidence(self):
        if self.spec_status == "found" and not self.spec_refs:
            raise ValueError("spec_status 為 found 時至少要有一段 spec_refs")
        if self.spec_status == "guessed" and not self.guess_basis.strip():
            raise ValueError("spec_status 為 guessed 時要附 guess_basis")
        return self
# ---- 2. 預想 ----------------------------------------------------------------
CaseKind = Literal["明顯對", "明顯錯", "可能被冤枉", "可能被放過", "突變", "蛻變"]
class Case(Strict):
    kind: CaseKind = Field(description="案例種類，六種之一")
    description: str = Field(min_length=1, description="這個案例怎樣的 Object 或變化")
class ConflictChoice(Strict):
    conflict_id: str = Field(min_length=1, description="對應定位裡 spec_conflicts 的代號，例如 C1；每個矛盾都要有一條")
    adopted: str = Field(min_length=1, description="採用哪一邊，以及為什麼；這一條預想照採用的那邊寫")
class ExpectItem(Strict):
    id: str = Field(min_length=1, description="小條代號")
    statement: str = Field(min_length=1, description="Spec 規定應該怎樣（應該怎樣，不是 Target Test 怎麼寫）")
    needs: list[str] = Field(
        default_factory=list,
        description="預想需要的每一項資料名稱（實際要逐項回答）。名稱要與 actual.needs 裡的 name 一字不差；不一致會在報告的完整性列出")
    cases: list[Case] = Field(
        default_factory=list,
        description="預想的案例，六種各一：明顯對、明顯錯、可能被冤枉、可能被放過、突變、蛻變。缺哪一種就要在 not_applicable 寫理由；缺了只在報告的完整性列出，不會退件")
    not_applicable: dict[CaseKind, str] = Field(
        default_factory=dict, description="某種案例不適用時，寫該種類與理由（預想鎖住前講死）；理由不能是空字串")
class ExpectForm(Common):
    """預想：只讀 Spec 寫應該怎樣與案例，交出即鎖住，之後不能改。
    六種案例與 needs 的完整性規則寫在 ExpectItem 的欄位註解；SKILL.md 有範例。"""
    items: list[ExpectItem] = Field(min_length=1, description="小條清單；每條一個 id")
    conflict_choices: list[ConflictChoice] = Field(
        default_factory=list,
        description="定位列出的 spec_conflicts 每一條都要在這裡寫明採用哪一邊；沒有矛盾就留空。缺一條就退件")
# ---- 3. 實際 ----------------------------------------------------------------
class DataNeed(Strict):
    name: str = Field(min_length=1, description="需要的資料名稱")
    found_at: Semantic[Ref] = Field(
        description="這份資料在 Target Test 哪一行被拿到。物件格式為 {value, reason}；value 是 {file, line, text} 物件（不是字串），text 從整行抄；拿不到則 value 填字串 unknown 並在 reason 寫原因")
class ActualForm(Common):
    """實際：從下結論的那幾行往回追，每一筆資料都列出並附行號與原文。"""
    conclusion: Ref = Field(description="下結論的那一行")
    route: list[RouteStep] = Field(min_length=1, description="從結論往回追的路線，每一步一行；從下結論的那一行出發，最後一行標 terminal=true 表示盡頭")
    needs: list[DataNeed] = Field(default_factory=list, description="預想需要的每一項資料，在哪裡拿到")
    actual_standard: Semantic[str] = Field(description="Target Test 實際用的標準，白話寫；答不出來填 unknown")
# ---- 4. 判斷 ----------------------------------------------------------------
Verdict = Literal["pass", "fail", "unknown"]
class Criterion(Strict):
    verdict: Verdict = Field(description="pass 通過；fail 不通過；unknown 答不出來")
    reason: str = Field(min_length=1, description="理由（每一項都必填，unknown 尤其要寫為什麼）")
    evidence: list[str] = Field(default_factory=list, description="證據（檔案:行號 或 Spec 段落）")
class ProofStep(Strict):
    code: str = Field(min_length=1, description="這一步的代號，同一份不可重複")
    statement: str = Field(min_length=1, description="這一步推出什麼")
    basis_codes: list[str] = Field(default_factory=list, description="依據：引用前面步驟的代號（可以多個）")
    basis_refs: list[Ref] = Field(default_factory=list, description="依據：引用 Target Test 或 Spec 的行（原文從整行抄）")
class Invariant(Strict):
    statement: str = Field(min_length=1, description="Target Test 的不變量：任何情況下一定成立的事")
    steps: list[ProofStep] = Field(min_length=1, description="逐步證明；每一步的依據是引用或前一步代號；程式只查證明的形狀")
class JudgmentForm(Common):
    """判斷：九條檢查各給 pass、fail 或 unknown，附理由與證據；另附不變量與逐步證明。"""
    take_right_thing: Criterion = Field(description="一、拿對東西：資料是從真正的 Object 拿的嗎")
    data_complete: Criterion = Field(description="一、資料拿齊：Spec 需要的資料都拿了嗎")
    data_useful: Criterion = Field(description="一、拿了有用：拿到的資料都用在結論上嗎")
    no_irrelevant: Criterion = Field(description="一、不看無關：結論沒用到 Spec 沒提的資料嗎")
    criterion_aligned: Criterion = Field(description="二、標準對齊：實際標準與 Spec 一致嗎（代理指標要有配套）")
    doubt_not_pass: Criterion = Field(description="二、存疑不放行：不確定時有沒有被當成通過")
    merge_correct: Criterion = Field(description="二、合併正確：小結論的合併方式對嗎")
    independent: Criterion = Field(description="三、待測物與金標準獨立：金標準與觀察來源互不影響嗎")
    warrant: Criterion = Field(description="三、推論成立：由 Target Test 寫的理由推得 Spec 成立嗎")
    invariant: Invariant = Field(description="不變量與逐步證明：寫出不變量並逐步證明，套用同一組推論鏈檢查")
# ---- 5. 報告 ----------------------------------------------------------------
FindingKind = Literal["target_error", "spec_gap"]
class Finding(Strict):
    source: str = Field(min_length=1, description="問題源頭（Spec 缺口或 Target Test 的錯，依源頭歸組）")
    text: str = Field(min_length=1, description="問題是什麼，白話")
    line: int | None = Field(default=None, ge=1, description="引用的行號（若有）")
    kind: FindingKind = Field(
        default="target_error",
        description="target_error 表示 Target Test 寫錯了；spec_gap 表示 Spec 缺、猜的或自相矛盾。Spec 的問題一定要填 spec_gap，否則會被算到 Target Test 頭上")
class ReportForm(Common):
    """報告：先回答使用者的問題，再列問題與 unknown。不給修法建議。"""
    answer: str = Field(min_length=1, description="先直接回答：有沒有問題、標準可信嗎、有沒有沒寫配套的代理指標")
    findings: list[Finding] = Field(default_factory=list, description="發現的問題")
    unknowns: list[str] = Field(default_factory=list, description="每個 unknown：哪一條、卡在哪、缺什麼")
FORMS = {
    "locate": LocateForm,
    "expect": ExpectForm,
    "actual": ActualForm,
    "judgment": JudgmentForm,
    "report": ReportForm,
}
def model_for(name: str):
    return FORMS[name]
