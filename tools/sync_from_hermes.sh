#!/usr/bin/env bash
# 從 hermes-profile 同步一個版本的 meta-test-review 到這個 repo。
# 用法：tools/sync_from_hermes.sh /path/to/hermes-profile <commit-or-branch>
set -euo pipefail
SRC_REPO="${1:?hermes-profile 路徑}"; REF="${2:?commit 或分支}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SUB=.agents/skills/dogfood/meta-test-review
SHA="$(git -C "$SRC_REPO" rev-parse "$REF")"
rm -rf "$HERE/skills/meta-test-review"; mkdir -p "$HERE/skills/meta-test-review"
git -C "$SRC_REPO" archive "$SHA" "$SUB" | tar -x -C "$HERE/skills/meta-test-review" --strip-components=4
find "$HERE/skills" -name __pycache__ -prune -exec rm -rf {} +
# 此 repo 不附 ADR：把指向 docs/adr 的連結換成文字
sed -i -E 's#\[ADR-0031\]\([^)]*\)#hermes-profile 的 ADR-0031#' "$HERE/skills/meta-test-review/SKILL.md"
echo "$SHA" > "$HERE/SOURCE_COMMIT"
echo "已同步 $SHA；請更新 README 的版本號後 commit。"
