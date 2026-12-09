# ADR-0013：CLI 介面：stdout 只有一個 JSON，批次為選用

狀態：有效

## 背景

CLI 的呼叫者常常是另一個 Agent 或程式，它們要能穩定解析輸出，並且知道下一步該做什麼；同時審查很多份 Target Test 時，不該一份份手動來。

## 決定

1. 每個指令的 stdout 只有一個 JSON 物件；錯誤以 JSON 寫到 stderr，stdout 保持空白；進度文字只走 stderr。
2. 每次輸出附 `next_action`（可直接執行的命令），審查者照它走即可；`--help` 列出全部指令。
3. 多份 Target Test 可用批次指令一次發出同一步的請求並一次收回；批次與多 Agent 都只在嚴格流程且明確要求時使用，並可限制同時的 Agent 數與每批數量。
4. 執行狀態放在 `sessions/<id>/rounds/round-N/`；每次執行釘住會影響判決的檔案的雜湊，使結果可重現。Git 資訊預設自動記錄（只記錄，不 commit，也不假裝乾淨）。
5. 呼叫者可以交一份父層參照（`--parent-ref`），CLI 在結束時回一份它自己簽發的收據，內容綁定這次的輸入與輸出雜湊。

## 理由

穩定的機器可讀介面，才能讓 Agent 只靠 `--help` 與 `next_action` 就操作整個流程。
