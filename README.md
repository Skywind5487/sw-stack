# sw-stack

Skywind5487 的 skills release repo（目前私人）。主要開發與小版本更新在 `hermes-profile`，這裡只放挑過的大版本複本。

## 目前內容

| Skill | 版本 | 來源 commit |
|---|---|---|
| `skills/meta-test-review`（唯讀 Meta-test） | 0.1.0 | 見 `SOURCE_COMMIT`（hermes-profile 的 PR 254 分支 `claude/project-thread-1khon2`，尚未合併 master） |

## 使用

需要 Python 3.10+ 與 `pydantic`。

```sh
cd skills/meta-test-review
python scripts/meta_test_review.py start --spec SPEC.md --target TARGET_TEST.py --run RUN_DIR
python -m unittest discover -s tests    # 控制器測試
```
詳細流程見 `skills/meta-test-review/SKILL.md`。

## 依賴與暫時沒有的東西

- 不依賴 hermes-profile 的其他 skill、Standards 或 ADR；CLI 只讀自己資料夾裡的 `prompts/`、`principles/`、`standards/`。
- `skills/meta-test-review/standards/` 是 Meta-test 自己的七條判斷標準，CLI 執行時要載入，所以保留。hermes-profile 其他地方的 Standards 沒有帶過來，之後再慢慢同步。
- SKILL.md 原本連到 hermes-profile 的 ADR-0031，這裡改成文字說明，ADR 不附。
- 新模式（docs 預設、單 subagent、unknown 繼續審、沒 Spec 可猜但警告）還在 hermes-profile 開發，尚未包含。

## 從 hermes-profile 同步

```sh
tools/sync_from_hermes.sh /path/to/hermes-profile <commit-or-branch>
```
腳本會覆蓋 `skills/meta-test-review`、寫入 `SOURCE_COMMIT`；之後手動更新上表版本號。
