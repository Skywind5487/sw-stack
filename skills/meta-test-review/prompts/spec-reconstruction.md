# 沒有現成 Spec 時（降級做法，啟發式，尚未定案）

只在沒有 Spec 時使用，並用 `start --spec-origin reconstructed --reconstructed-by 誰` 標明。

整理的人要寫的是「這個測試真正想驗什麼」：user story、或一條一條的需求句子。建議：

- 由**不是 Target Test 作者**的人或 Agent 整理（獨立），最好知道專案的背景。
- **絕對不能看實作**（Target Test 的程式碼、被測物的程式碼）。最多只能看 Target Test 的 docstring 與註解。
- 只根據專案脈絡（需求、使用者說的話、專案文件）和上述說明文字寫。這一點程式查不到，靠啟動的人保證。
- 每一句都附上出處（哪份文件、哪句話）；沒有出處的就標明是推測。

**退出**：如果專案資料加上 Target Test 的說明文字與註解，仍然看不出這個測試想驗什麼，不要猜、不要去讀實作補。直接停下來回報「context 不足，沒有人知道它想幹嘛」，整個流程退回，交給 Target Test 的作者補寫說明。

這份整理出來的東西只是 Spec 的替身。報告會標示 Spec 是事後整理的，不是原始需求。

**指令**：整理者的輸入用 `meta_test_review.py describe --target TARGET`（只印 docstring 與註解，程式碼不會出現）。看不出想驗什麼就 `start --target TARGET --run DIR --spec-origin reconstructed --reconstructed-by WHO --insufficient-context "原因"`，流程直接退回，結果未判定。
