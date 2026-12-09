# 決策紀錄（ADR）

這裡只收**目前仍然有效**、對使用或維護這個 repo 有意義的決策。被取代的舊決策不保留；編號連續、沒有缺號。新增一條就接在最後一號，要改既有決策就直接修改那一條並更新內容。

| 編號 | 主題 |
|---|---|
| [0001](0001-meta-test-only-reads-and-judges-correctness.md) | Meta-test 只判斷「寫得對不對」，只讀不跑 |
| [0002](0002-code-checks-only-what-needs-no-meaning.md) | 程式只查不需要懂意思的事 |
| [0003](0003-good-standards-nine-checks.md) | 九項判斷標準，每項附歷史反例 |
| [0004](0004-proxy-metrics-need-companion-notes.md) | 代理指標可以用，但必須寫配套 |
| [0005](0005-gold-and-observed-independence.md) | 標準答案與實際結果的取得路徑必須互不影響 |
| [0006](0006-expected-paths-from-the-spec-first.md) | 先只讀 Spec，預想路徑與案例，鎖住再與真的 Target Test 比 |
| [0007](0007-warrant-check-replaces-declared-argument.md) | 用 warrant 檢查，取代要求 Target Test 附完整論證結構 |
| [0008](0008-strict-staged-flow.md) | 嚴格流程：分段、每步交 JSON、前段鎖住後段才開 |
| [0009](0009-records-exits-panic-and-merge.md) | 每一步留紀錄、有明確出口、可以喊停、最後固定合併 |
| [0010](0010-reviewer-arrangement-and-known-limits.md) | 審查者的安排與已知限制（嚴格流程） |
| [0011](0011-default-light-mode-playbook.md) | 預設輕度掃描：一份文字 playbook、單一審查者、答不出來也繼續 |
| [0012](0012-skill-md-is-a-router-ref-is-separate.md) | SKILL.md 只做路由；ref 另放，CLI 模式的 Agent 看不到 ref 的位置 |
| [0013](0013-cli-interface-single-json-and-batch.md) | CLI 介面：stdout 只有一個 JSON，批次為選用 |
