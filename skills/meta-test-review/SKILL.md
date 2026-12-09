---
name: meta-test-review
description: "Review whether a Target Test is written correctly by reading its Spec and code, without running it."
version: 0.1.0
author: skywind5487
license: MIT
metadata:
  hermes:
    tags: [meta-test, test-review, read-only]
triggers:
  - Review whether a Target Test is correct
  - Run the Meta-test on a test file
---

# Meta-test review（唯讀）

判斷一份 Target Test「寫得對不對」，只讀 Spec 和 Target Test，不跑被測物。Target Test「過不過」不在這裡（Level 2）。依據：hermes-profile 的 ADR-0031（此 repo 不附 ADR，見根目錄 README）。

## 怎麼跑

CLI 管順序、每一步能看什麼、鎖定、格式檢查和最後合併。審查 Agent 每一步只讀 CLI 給的東西，交一份 JSON。

```sh
S=scripts/meta_test_review.py
python $S start  --spec SPEC.md --target TARGET_TEST.py --run RUN_DIR   # 非 Python 檔加 --docstring FILE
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
| 2 少拿東西 | B3「沒有」→ C 自動判 fail |
| 獨立性（gold 與 observed） | A2 預想 gold → B5 實際 gold → D3 |
| 4 標準跟 Spec 對不上（含代理指標配套） | A2 vs B5 → D4 |
| 5 沒看該看的 | B3 行號不在 B2 路線上 → C 自動判 fail |
| 6 看了不該看的 | C 列出多出來的路線 → D6 |
| 7 不確定卻說確定 | B4 → D7 |
| 8 小結論合併錯 | A2 vs B5 → D8 |
| warrant | A2 鎖住的例子套 B3、B5 → DW |

## 範圍外

- 真的跑 Target Test、fixture、把預想的突變真的跑一遍：第二階段（可能在 CI）。
- 判決拿去做什麼：Level 2。
- 修 Target Test：修的人（worker）照 `report.md` 改，改完重跑。
