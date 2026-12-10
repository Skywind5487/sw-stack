# sw-stack

English | [繁體中文](README.zh-TW.md)

A release repo of selected skills. Day-to-day development happens elsewhere; only picked, versioned copies land here.

## Contents

| Skill | Version |
|---|---|
| `skills/meta-test-review` — read-only Meta-test | 1.1.0 |

`SOURCE_COMMIT` records the upstream commit the copy came from.

## What the Meta-test does

It judges whether a **Target Test is written correctly** by reading only its Spec and its code, without running the code under test. Whether the Target Test *passes* is a separate question and out of scope.

## Layout

- `skills/meta-test-review/SKILL.md` — the instructions an Agent reads first.
- `skills/meta-test-review/forms/` — the five deliverable forms (pydantic models in `schema.py`), the checks (`check.py`), the batch entry point (`batch.py`), and the integrated report (`integrate.py`).
- `skills/meta-test-review/tests/` — controller tests.

## Decisions

Design decisions are recorded in the development repository; this repository only ships the results.

## Usage

Requires Python 3 with `pydantic`. Tests also need `hypothesis` (see `requirements-dev.txt`).

```sh
cd skills/meta-test-review
pip install -r ../../requirements-dev.txt
python3 -m unittest discover -s tests
cd forms && python3 batch.py start --help  # 用法見 SKILL.md
```
