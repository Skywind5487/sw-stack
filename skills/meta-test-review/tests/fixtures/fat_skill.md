---
name: meta-test-review
description: "Review whether a Target Test is written correctly by reading its Spec and code, without running it."
version: 0.1.0
license: MIT
metadata:
  tags: [meta-test, test-review, read-only]
triggers:
  - Review whether a Target Test is correct
  - Run the Meta-test on a test file
---

# Meta-test review（唯讀）

判斷一份 Target Test「寫得對不對」，只讀 Spec 和 Target Test，不跑被測物。Target Test「過不過」不在這裡（後續的執行驗證階段）。依據：[ADR-0031](../../../../docs/adr/0031-read-only-meta-test-seven-questions-staged-flow.md)。

## 怎麼跑

CLI 管順序、每一步能看什麼、鎖定、格式檢查和最後合併。審查 Agent 每一步只讀 CLI 給的東西，交一份 JSON。

```sh
S=scripts/meta_test_review.py
python $S start  --spec SPEC.md --target TARGET_TEST.py [--sessions-root DIR] [--parent-ref REF.json]
                 # 非 Python 檔加 --docstring FILE；印出 JSON，其中 run 就是之後各指令的 RUN_DIR（sessions/<id>/rounds/round-N）
python $S retry  --session SESSION_DIR   # 同一個任務開下一輪（前一輪要已結束），舊的輪次原樣保留
python $S next   --run RUN_DIR            # 印出這一步的指示、輸入、答案格式
python $S check  --run RUN_DIR STEP A.json   # 只查格式與行號，不記錄
python $S submit --run RUN_DIR STEP A.json
python $S panic  --run RUN_DIR --step STEP --kind target_defect|cannot_continue --reason "..." --evidence "..."
python $S status --run RUN_DIR
python $S report --run RUN_DIR            # exit 0 過、1 不過、2 未判定
```

順序：A1 → A2（鎖住）→ B1 → B2 → B3 → B4 → B5 →（C 自動）→ D 段各項（`next --item D4` 可任意順序，彼此獨立）→ report。
給審查 Agent 的是 `next` 印出的封包；不要另外給它 Spec、Target Test 或其他步驟的答案。執行紀錄（`RUN_DIR`）放在審查 Agent 寫不到的地方。

## 分類（skill-authoring 的 Playbook／Principle／Test）

| 檔案 | 類別 | 內容 |
|---|---|---|
| `scripts/meta_test_review.py` | Playbook（由 CLI 實作） | 步驟、順序、每步可見的輸入、出口、合併 |
| `prompts/*.md` | Playbook（每步即時載入） | 每一步要做什麼、可以怎麼回報 |
| `principles/reviewing-agent.md` | Principle（每步注入） | 只看給的東西、附證據、可以喊停 |
| `standards/*.md` | Test 的標準 | 每條的標準本身與歷史反例 |
| `scripts/models.py` | Test（程式部分） | 只查不需要懂意思的事：欄位、選項、id 對應、行號與原文存在、判決跟自己的回答不矛盾 |
| `tests/` | 控制器測試 | `python -m unittest discover -s tests` |

## 七條與各步驟

| 條 | 在哪裡判 |
|---|---|
| 1 拿錯東西 | B2 盡頭 → D1 |
| 2 少拿東西 | B3「沒有」→ C 只做「沒填行號」的機械判斷 → fail |
| 獨立性（gold 與 observed） | A2 預想 gold → B5 實際 gold → D3 |
| 4 標準跟 Spec 對不上（含代理指標配套） | A2 vs B5 → D4 |
| 5 沒看該看的 | C 用行號重疊給提示 → D5 由審查 Agent 逐筆判 |
| 6 看了不該看的 | C 給提示 → D6 由審查 Agent 對每條路線分類（不自動通過） |
| 7 不確定卻說確定 | B4 → D7 |
| 8 小結論合併錯 | A2 vs B5 → D8 |
| warrant | A2 鎖住的例子套 B3、B5 → DW |

## 執行模式

預設兩個 Agent（A 側只看 Spec、B 側讀 Target Test，各自全新的 context）。`start --mode single-agent` 是刻意降級，由啟動者指定，報告會標「降級」。兩個 Agent 模式下，A/B 答案要填 `context_declaration`（`fresh` 或 `seen_other_side`；後者提早結束）。沒有 Spec 時：`--spec-origin reconstructed --reconstructed-by WHO`，整理方式見 `prompts/spec-reconstruction.md`（啟發式）。

## 獨立性的保證分兩層

- **CLI 保證**：每步封包內容受限、封包雜湊寫進紀錄；`submit --reviewer ID` 宣告審查者後，A 側（A1、A2）與 B 側（B1～B5）不可重複，重複就記未判定。
- **執行器保證（不是 CLI 的責任，CLI 無法證明）**：每個審查者真的是全新 context，沒有看過另一側。報告會註明審查者 id 有沒有宣告。

## 報告與版本

`report` 會重查 Spec、Target Test、A 段鎖定的指紋；不符就是「未判定」，並寫出審查時的 sha256，不會把舊判斷說成現在這份通過。

## 任務目錄、釘住版本與父子交接

- **任務目錄**：每個任務一個 `sessions/<id>/`（預設在本 skill 底下，`--sessions-root` 可改；預設位置不進版本控制），重試放 `rounds/round-N/`。使用者不指定目錄。`--run` 也可以給 session 目錄，等於它最新一輪。
- **釘住**：`start` 把腳本、提示、標準、原則、SKILL.md 的位元組雜湊與 Git commit 寫進 `pins.json`，並把 Spec 與 Target Test 原樣複製到 `inputs/`；每次交答案原樣存 `submissions/<步驟>.raw.json`。途中這些位元組有變，流程結束為未判定。
- **父子交接**：呼叫者（如 Standards 執行器）用 `--parent-ref REF.json`（欄位：`version=1, parent_session, parent_stage, parent_attempt, call_id, input_sha256, required_outputs（report、report-md）, result_type=meta-test-review-verdict, resume`）。本流程進入時綁上自己的 session，`report` 後寫 `sessions/<id>/receipt.json`（verdict：pass／revise／unknown，輸出檔雜湊），呼叫者用 `workflow_contract.py receipt` 驗收後才往下走。收據證明「這次跑完了」，不證明有人看懂報告。

## 範圍外

- 真的跑 Target Test、fixture、把預想的突變真的跑一遍：第二階段（可能在 CI）。
- 判決拿去做什麼：後續的執行驗證階段。
- 修 Target Test：修的人（worker）照 `report.md` 改，改完重跑。
