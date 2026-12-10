#!/usr/bin/env bash
# 從來源 repo 同步某個版本到這個 repo。
# 覆蓋 SKILL.md、forms/、tests/、sessions/.gitignore；README 與版本號由人工更新。
# 用法：tools/sync_from_dev.sh /path/to/source-repo <commit-or-branch>
set -euo pipefail
SRC_REPO="${1:?來源 repo 路徑}"; REF="${2:?commit 或分支}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SUB=.agents/skills/dogfood/meta-test-review
SHA="$(git -C "$SRC_REPO" rev-parse "$REF")"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
git -C "$SRC_REPO" archive "$SHA" "$SUB" | tar -x -C "$TMP" --strip-components=4
DST="$HERE/skills/meta-test-review"
rm -rf "$DST/forms" "$DST/tests" "$DST/sessions"
cp "$TMP/SKILL.md" "$DST/SKILL.md"
cp -r "$TMP/forms" "$TMP/tests" "$TMP/sessions" "$DST/"
find "$HERE/skills" -name __pycache__ -prune -exec rm -rf {} +
echo "$SHA" > "$HERE/SOURCE_COMMIT"
echo "已同步 $SHA。接著：1) 去識別化（ADR 編號、內部 issue/PR 編號、人名、路徑）；2) 跑測試；3) 更新 README 版本號；4) commit。"
