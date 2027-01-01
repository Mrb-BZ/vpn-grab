# 领域文档

Engineering skills 探索 codebase 时，应如何消费这个 repo 的 domain documentation。

## 探索前先读取这些

- repo 根目录的 **`GLOSSARY.md`**，或
- repo 根目录的 **`GLOSSARY-MAP.md`**（如果存在）：它指向每个 context 的一个 `GLOSSARY.md`。读取与当前话题相关的每个文件。
- **`docs/adr/`**：读取与你即将处理区域相关的 ADRs。在 multi-context repos 中，也检查 `src/<context>/docs/adr/` 中的 context-scoped decisions。

如果这些文件不存在，**静默继续**。不要标记缺失；不要提前建议创建。`/zh-domain-modeling` skill（经由 `/zh-grill-with-docs` 和 `/zh-improve-codebase-architecture` 调用）会在 terms 或 decisions 实际被解决时懒创建它们。

## 文件结构

Single-context repo（本项目当前就是）：

```
vpn-grab/                              ← git 仓库根
├── AGENTS.md
├── GLOSSARY.md                        ← 领域词汇（尚未创建，需要时由 /zh-domain-modeling 懒创建）
├── docs/
│   ├── adr/                           ← 决策记录（需要时创建 NNNN-title.md）
│   └── agents/                        ← 本配置
└── vpn_grab/                          ← Python 包（菜单栏 App / 抓取 / 测速 / 输出 / 推送）
../.scratch/vpn-grab/                  ← issue tracker（工作区根，见 issue-tracker.md）
```

## 使用 glossary 的词汇

当你的输出命名某个 domain concept 时（issue title、refactor proposal、hypothesis、test name），使用 `GLOSSARY.md` 中定义的 term。不要漂移到 glossary 明确避免的 synonyms。

如果你需要的概念还不在 glossary 中，这是一个信号：要么你正在发明项目没有使用的语言（重新考虑），要么确实存在缺口（为 `/zh-domain-modeling` 记录）。

## 标记 ADR 冲突

如果你的输出与现有 ADR 矛盾，明确指出，而不是静默覆盖：

> _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_
