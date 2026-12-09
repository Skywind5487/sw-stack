# sw-stack

English | [繁體中文](README.zh-TW.md)

A release repo of selected skills. Day-to-day development happens elsewhere; only picked, versioned copies land here.

## Contents

| Skill | Version |
|---|---|
| `skills/meta-test-review` — read-only Meta-test | 0.2.0 |

`SOURCE_COMMIT` records the upstream commit the copy came from.

## What the Meta-test does

It judges whether a **Target Test is written correctly** by reading only its Spec and its code, without running the code under test. Whether the Target Test *passes* is a separate question and out of scope.

## Two entry points

`skills/meta-test-review/SKILL.md` is a short router with two entries:

- **Light scan (default):** `playbook.md`, a complete text version of the review. One reviewer reads it and follows it; unknown answers do not stop the review, and a missing Spec is guessed with a visible warning.
- **CLI (heavy):** the strict staged flow, used only when asked for. Run `python scripts/meta_test_review.py --help` and follow `next_action`.

Background material lives in `skills/meta-test-review/ref/` (start at `ref/README.md`). The CLI deliberately never points to it, so an Agent driving the CLI only sees what each step hands it.

## Decisions

Design decisions are recorded in the development repository; this repository only ships the results.

## Usage

Requires Python 3.10+ and `pydantic`.

```sh
cd skills/meta-test-review
python scripts/meta_test_review.py --help
python -m unittest discover -s tests    # controller tests
```

## Self-contained

The CLI reads only its own `prompts/`, `principles/` and `standards/` folders. No other skill, shared standard or design document is needed.
