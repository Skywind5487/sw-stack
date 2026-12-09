# DW：warrant 檢查

1. 根據 B3 和 B5，把 Target Test 沒說出口的推論寫成一句：「因為 X，所以 Spec 某條成立」。Target Test 有寫配套就用它寫的。
2. 拿 A2 鎖住的每一個例子套進這句話：在這個例子裡，X 成立嗎（`x_holds`）？Spec 那條成立嗎（`s_holds`）？
3. 只要有一個例子 X 成立但 Spec 不成立（會漏抓），或 X 不成立但 Spec 成立（會誤殺），warrant 就是錯的：verdict 為 fail，finding 寫出是哪個例子。

例：warrant「pad 是 0，所以文字框貼緊文字」；例子「文字框縮進字裡面」：pad 是 0（X 成立），但沒貼緊（Spec 不成立）→ warrant 錯。

注意：每一格 `x_holds`、`s_holds`（及 `*_after`）都是你讀程式後的**預測**，不是執行結果；每個例子都要附 `evidence`（行號或原文）。看不出來就填 `unclear`，不要編。「warrant 對不對」是：每個狀態下 X 與 S 都一致；X 與 S 不一致就是反例，即使變形前後各自都沒變。「變形關係有沒有成立」是另一件事（A2 鎖住的關係），不要混在一起。

A2 已鎖住每個例子的 `spec_expects`，你不可改寫。`pass` 的例子 `s_holds` 要是 yes，`fail` 的例子要是 no；你認為鎖錯了就 panic。`unchanged`（變形）的例子要給變形前（`x_holds`、`s_holds`）與變形後（`x_holds_after`、`s_holds_after`）兩組：Spec 前後不該變；X 與 S 在任一狀態不一致，warrant 就是錯的。任何一格是 `unclear`，verdict 就不能是 pass。
