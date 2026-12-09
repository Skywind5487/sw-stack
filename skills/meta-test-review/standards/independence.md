# 獨立性標準：gold 與 observed

**標準（predicate）**：gold（應該怎樣）與 observed（實際怎樣）的取得路徑互不影響。gold 只來自獨立來源（Spec、人、agent-code loop 例如 Agent 看圖定門檻）；往回追不碰 Target Test 其他程式或被測物那一側。observed 往回追不碰 gold。

**提醒**：寫死的神奇數字本身不是錯，要看它真正從哪裡來。

**歷史反例**
- 期望值 import 被測模組的常數（Q31）。
- 門檻從有缺陷的版本反推（OCR 覆蓋率剛好 0.677，由有問題的 v22 反推）。
- 審查步驟看到了後面要比對的題目，答案往對方靠（2026-12-08 Meta-test 自己的分段問題）。
- 參考答案那一步看得到 Target Test（ADR-0020）。
