# DW：warrant 檢查

1. 根據 B3 和 B5，把 Target Test 沒說出口的推論寫成一句：「因為 X，所以 Spec 某條成立」。Target Test 有寫配套就用它寫的。
2. 拿 A2 鎖住的每一個例子套進這句話：在這個例子裡，X 成立嗎（`x_holds`）？Spec 那條成立嗎（`s_holds`）？
3. 只要有一個例子 X 成立但 Spec 不成立（會漏抓），或 X 不成立但 Spec 成立（會誤殺），warrant 就是錯的：verdict 為 fail，finding 寫出是哪個例子。

例：warrant「pad 是 0，所以文字框貼緊文字」；例子「文字框縮進字裡面」：pad 是 0（X 成立），但沒貼緊（Spec 不成立）→ warrant 錯。
