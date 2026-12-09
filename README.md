# sw-stack

English | [繁體中文](README.zh-TW.md)

A release repo of selected skills. Day-to-day development happens elsewhere; only picked, versioned copies land here.

## Contents

| Skill | Version |
|---|---|
| `skills/meta-test-review` — read-only Meta-test | 0.1.0 |

`SOURCE_COMMIT` records the upstream commit the copy came from.

## What the Meta-test does

It judges whether a **Target Test is written correctly** by reading only its Spec and its code, without running the code under test. Whether the Target Test *passes* is a separate question and out of scope.

## Usage

Requires Python 3.10+ and `pydantic`.

```sh
cd skills/meta-test-review
python scripts/meta_test_review.py start --spec SPEC.md --target TARGET_TEST.py --run RUN_DIR
python -m unittest discover -s tests    # controller tests
```

See `skills/meta-test-review/SKILL.md` for the full flow.

## Self-contained

The CLI reads only its own `prompts/`, `principles/` and `standards/` folders (the judging standards ship with the skill). No other skill, shared standard or design document is needed.
