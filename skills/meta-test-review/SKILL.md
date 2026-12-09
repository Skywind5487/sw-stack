---
name: meta-test-review
description: "Review whether a Target Test is written correctly by reading its Spec and code, without running it."
version: 0.2.0
license: MIT
metadata:
  tags: [meta-test, test-review, read-only]
triggers:
  - Review whether a Target Test is correct
  - Run the Meta-test on a test file
---

# Meta-test review（唯讀）

判斷一份 Target Test「寫得對不對」：只讀它的 Spec 和程式，不跑被測物。Target Test 過不過，是後續執行驗證階段的事。

## 先選一個入口

- **輕度掃描（預設）**：讀 `playbook.md`，一個人照著做完。這是 CLI 的文字版，內容完整，不需要別的檔案。
- **CLI（重）**：只有在使用者明確要求正式留證據、或明確指定用 CLI 時才用。可以派 subagent 來做，但預設只派一個負責整個審查（或乾脆自己直接做）；使用者沒要求就不要派多個。

CLI 模式的做法：直接執行 `python scripts/meta_test_review.py --help`，再 `start`，之後照每次輸出的 `next_action` 走。每個指令的 stdout 只有一個 JSON 物件；每一步該做什麼、答案格式與標準，CLI 會在那一步才給你。**不要預先去讀這個資料夾裡的其他檔案，也不要自己找背景資料。** 狀態在 `sessions/<id>/rounds/round-N/`，最後由 `report` 產生 `report.json` 與 `report.md`。

想知道「這些錯是怎麼被抓到的」（操作流程）：請在上面兩個入口裡選一個，不能兩個都不選。輕：讀 `playbook.md` 並依序做。重：執行 CLI 的 `--help`，由 CLI 一步步帶你。

## 好標準是什麼

一份 Target Test 要同時滿足下面九件事。每一件都附有歷史上真的出現過的反例，細節在對應入口裡。

- **拿對東西**：下結論用的資料，來自這次真的被測物，不是假的、寫死的、舊的或自己存的標準答案。
- **沒少拿**：Spec 需要的每一項資料，Target Test 都有去拿。
- **標準跟 Spec 對得上**：過關標準合起來等於 Spec 的標準。用代理指標（拿容易量的東西代替真正在乎的）可以，但必須寫明：它代表 Spec 哪一部分、什麼時候會跟 Spec 不一樣、管不到的由誰補。沒寫就是直接信任代理指標，算錯。
- **拿了就有用**：拿到的資料真的進了結論，不是拿了不看。
- **沒看不該看的**：結論只用 Spec 在乎的資料；交給評分 Agent 的話也算結論的一部分，裡面不該有作者名、模型名等會左右判決的東西。
- **不確定不能說確定**：任何一項需要的資料沒拿到（逾時、出錯、空結果、沒回答），Target Test 必須明寫處理，結果只能是不過或未判定，不能當成通過。
- **小結論合併對**：照 Spec 的合併方式；Spec 沒寫，就是任一不過→不過，沒有不過但有未判定→未判定，全部過→過。
- **標準答案與實際結果互不影響**：「應該怎樣」和「實際怎樣」各自的來源不能互相牽動；標準答案不能從被測物算出來。
- **推論站得住**：「因為 X，所以 Spec 成立」在正確的、錯誤的、容易誤殺或漏抓的例子裡都成立。

## 範圍外

真的跑 Target Test、準備 fixture、把預想的突變真的跑一遍；拿判決去做什麼；修 Target Test（修的人照 `report.md` 改，改完重跑）。
