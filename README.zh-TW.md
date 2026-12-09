# sw-stack

[English](README.md) | 繁體中文

選出來的 skills 大版本複本。主要開發與小版本更新在另一個開發 repo，這裡只放挑過的版本。

## 目前內容

| Skill | 版本 | 來源 commit |
|---|---|---|
| `skills/meta-test-review`（唯讀 Meta-test） | 0.2.0 | 見 `SOURCE_COMMIT`（只涵蓋 CLI 本體） |

## 兩個入口

`skills/meta-test-review/SKILL.md` 是一份很短的路由，有兩個入口：

- **輕度掃描（預設）**：`playbook.md`，是審查流程的完整文字版。一個審查者讀了照著做；答不出來的項目標 unknown 繼續審，沒有 Spec 就猜一份並帶明顯警告。
- **CLI（重）**：嚴格的分段流程，要明確要求才用。執行 `python scripts/meta_test_review.py --help`，照 `next_action` 走。

背景資料放在 `skills/meta-test-review/ref/`（從 `ref/README.md` 開始）。CLI 刻意不指向它，使用 CLI 的 Agent 只會看到每一步當下給它的東西。

## 決策紀錄

`docs/adr/` 只收目前仍有效的決策，編號連續、沒有缺號。

## 使用

需要 Python 3.10+ 與 `pydantic`。

```sh
cd skills/meta-test-review
python scripts/meta_test_review.py --help
python -m unittest discover -s tests    # 控制器測試
```

## 獨立可用

CLI 只讀自己資料夾裡的 `prompts/`、`principles/`、`standards/`，不依賴其他 skill、共用標準或設計文件。

## 從來源 repo 同步

```sh
tools/sync_from_dev.sh /path/to/source-repo <commit-or-branch>
```

腳本只覆蓋 CLI 本體（`scripts/`、`prompts/`、`principles/`、`standards/`、`tests/`）並寫入 `SOURCE_COMMIT`；`SKILL.md`、`playbook.md`、`ref/`、`docs/adr/` 由這個 repo 自己維護。同步後要自行去識別化、跑測試、更新版本號。
