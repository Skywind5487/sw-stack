# ref：背景資料（給想了解的人看）

這個資料夾是參考資料，不是操作步驟。**輕度掃描不需要它，CLI 模式的 Agent 不應該知道它在哪裡**：CLI 會在每一步當下給那一步需要的東西，預先把背景塞進 Agent 的腦袋，只會讓它偷看答案或分心。想知道的人，自己來讀這裡。

## 清單（照這個順序讀）

1. `how-errors-are-caught.md`：九項檢查各自對應哪個步驟，錯是怎麼被抓到的。
2. `files-and-roles.md`：這個 skill 裡每個檔案是什麼角色。
3. `modes-and-limits.md`：兩個入口的差別、已知限制、範圍外的事。

## 規則

- 任何入口的操作文件（`SKILL.md`、`playbook.md`）要讓人只靠自己就能照做，不能要求讀 ref。
- `SKILL.md` 不寫 ref 的位置；只有 `playbook.md` 與根目錄的 README 會指到這裡。
- CLI 發給 Agent 的每一步指示，不提 ref。
