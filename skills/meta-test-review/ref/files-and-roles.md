# 檔案與角色

| 檔案 | 角色 |
|---|---|
| `SKILL.md` | 路由：選入口，說明好標準 |
| `playbook.md` | 輕度掃描的文字版完整流程 |
| `scripts/meta_test_review.py` | CLI：步驟、順序、每步可見的輸入、出口、合併、批次 |
| `scripts/models.py` | 只查不需要懂意思的事的紀錄格式 |
| `scripts/docs_mode.py` | 輕度掃描報告的檢查與渲染（`docs check`） |
| `prompts/*.md` | CLI 每一步要做什麼，當下才載入 |
| `principles/reviewing-agent.md` | CLI 每一步附上的原則：只看給的東西、附證據、可以喊停 |
| `standards/*.md` | 每一條的標準與歷史反例；兩個入口共用 |
| `tests/` | 控制器測試：`python -m unittest discover -s tests` |

`standards/` 同時被 `playbook.md` 和 CLI 使用。CLI 模式的 Agent 只會在需要的那一步看到對應的標準。
