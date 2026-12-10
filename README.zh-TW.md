# sw-stack

[English](README.md) | 繁體中文

選出來的 skills 大版本複本。主要開發與小版本更新在另一個開發 repo，這裡只放挑過的版本。

## 目前內容

| Skill | 版本 | 來源 commit |
|---|---|---|
| `skills/meta-test-review`（唯讀 Meta-test） | 1.1.0 | 見 `SOURCE_COMMIT` |

## 內容結構

- `skills/meta-test-review/SKILL.md`：Agent 最先讀的說明。
- `skills/meta-test-review/forms/`：五份交付項目的表單（`schema.py`，pydantic 模型）、驗收（`check.py`）、一次審很多份的入口（`batch.py`）、整合報告（`integrate.py`）。
- `skills/meta-test-review/tests/`：控制器測試。

## 決策紀錄

設計決定記在開發 repo；這裡只放成果。

## 使用

需要 Python 3 與 `pydantic`；測試另外需要 `hypothesis`（見 `requirements-dev.txt`）。

```sh
pip install -r requirements-dev.txt
cd skills/meta-test-review
python3 -m unittest discover -s tests    # 控制器測試
```
