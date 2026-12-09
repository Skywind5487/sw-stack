# warrant 標準

**標準**：Target Test 的推論「因為 X，所以 Spec 某條成立」，在 A 段鎖住的每一個例子裡都要成立：不能有 X 成立但 Spec 不成立（漏抓），也不能有 X 不成立但 Spec 成立（誤殺）。

**歷史反例**
- 「pad 是 0，所以文字框貼緊」：文字框縮進字裡，pad 也是 0（issue 238 Case 1）。
- 「三個綠燈都亮，所以派送成功」：綠燈量在錯的 process 上（sky Case 2）。
- 「拒絕訊號存在，仍記成 committed」：504→504 沒前進卻判成功（sky Case 7）。
