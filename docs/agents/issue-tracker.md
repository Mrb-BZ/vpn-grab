# Issue tracker：本地 Markdown

这个项目的 issues 和 specs 是 markdown 文件，放在**工作区根**（仓库 `vpn-grab/` 的上一级）的 `.scratch/` 下：

- 从 DSH 会话的工作目录（工作区根）看：`.scratch/vpn-grab/`
- 从仓库根（`vpn-grab/`）看：`../.scratch/vpn-grab/`

## 约定

- 每个 feature 一个目录：`.scratch/<feature-slug>/`（当前：`.scratch/vpn-grab/`）
- Spec 是 `.scratch/<feature-slug>/spec.md`
- Implementation issues 每个 ticket 一个文件，路径为 `.scratch/<feature-slug>/issues/<NN>-<slug>.md`，从 `01` 开始编号；绝不要写成一个 combined tickets file
- Triage state 记录为每个 issue file 顶部附近的 `Status:` 行（role 字符串见 `triage-labels.md`）
- Blocking edges 写在票头 `Blocked by:` / `**Blocked by:**`（列出 gate 它的票号 / 标题）
- Comments 和 conversation history 追加到文件底部的 `## Comments` heading 下

## 当 skill 说 "publish to the issue tracker" 时

在 `.scratch/<feature-slug>/issues/` 下创建新文件（必要时创建目录），按 dependency order（blockers 优先）从下一个空号开始编号。

## 当 skill 说 "fetch the relevant ticket" 时

读取引用路径处的 ticket（`.scratch/vpn-grab/issues/<NN>-<slug>.md`）；用户通常会直接传入路径或 issue number。

## Wayfinding 操作

供 `/zh-wayfinder` 使用：**map** 是一个文件，每个 ticket 对应一个 **child** 文件。

- **Map**: `.scratch/<effort>/map.md`（Notes / Decisions-so-far / Fog body）。
- **Child ticket**: `.scratch/<effort>/issues/NN-<slug>.md`，从 `01` 开始编号，body 中是问题。`Type:` 行记录 ticket 类型（`research`/`prototype`/`grilling`/`task`）；`Status:` 行记录 `claimed`/`resolved`。
- **Blocking**: 顶部附近的 `Blocked by: NN, NN` 行。当它列出的每个文件都是 `resolved` 时，ticket 即为 unblocked。
- **Frontier**: 扫描 `.scratch/<effort>/issues/` 中 open、unblocked 且 unclaimed 的文件；按编号第一个胜出。
- **Claim**: 在任何工作开始前设置 `Status: claimed` 并保存。
- **Resolve**: 把答案追加到 `## Answer` heading 下，设置 `Status: resolved`，然后向 `map.md` 中 map 的 Decisions-so-far 追加 context pointer（gist + link）。
