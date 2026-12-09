# sw-stack

[English](README.md) | 繁體中文

選出來的 skills 大版本複本（目前私人）。主要開發與小版本更新在另一個開發 repo，這裡只放挑過的大版本。

## 目前內容

| Skill | 版本 | 來源 commit |
|---|---|---|
| `skills/meta-test-review`（唯讀 Meta-test） | 0.1.0 | 見 `SOURCE_COMMIT`（開發 repo 的一個尚未合併分支） |

## 使用

需要 Python 3.10+ 與 `pydantic`。

```sh
cd skills/meta-test-review
python scripts/meta_test_review.py start --spec SPEC.md --target TARGET_TEST.py --run RUN_DIR
python -m unittest discover -s tests    # 控制器測試
```
詳細流程見 `skills/meta-test-review/SKILL.md`。

## 依賴與暫時沒有的東西

- 不依賴 其他 skill、Standards 或設計文件；CLI 只讀自己資料夾裡的 `prompts/`、`principles/`、`standards/`。
- `skills/meta-test-review/standards/` 是 Meta-test 自己的七條判斷標準，CLI 執行時要載入，所以保留。開發 repo 其他地方的 Standards 沒有帶過來，之後再慢慢同步。
- SKILL.md 原本連到 開發 repo 的設計文件，這裡改成文字說明。
- 新模式（docs 預設、單 subagent、unknown 繼續審、沒 Spec 可猜但警告）還在 開發 repo 開發，尚未包含。

## 從開發 repo 同步

```sh
tools/sync_from_dev.sh /path/to/dev-repo <commit-or-branch>
```
腳本會覆蓋 `skills/meta-test-review`、寫入 `SOURCE_COMMIT`；之後手動更新上表版本號。
