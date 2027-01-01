# AGENTS.md — vpn-grab

macOS 原生菜单栏工具：从 13 个公开来源抓取免费代理节点与 VPNGate 配置 → mihomo 真实测速 → 输出 Clash YAML / base64 URI / `.ovpn` → 自动推送成 FlClash 当前配置。使用说明见 `README.md`，贡献指南见 `CONTRIBUTING.md`。

## Agent skills

### Issue tracker

Issues and specs live as local markdown under `.scratch/vpn-grab/` at the workspace root (the parent of this repo: `../.scratch/vpn-grab/`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical labels: `needs-triage` / `needs-info` / `ready-for-agent` / `ready-for-human` / `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` at the repo root (created lazily when needed) and ADRs in `docs/adr/`. See `docs/agents/domain.md`.

## 项目速记

- 语言：回复、文档、提交信息用简体中文；代码标识符 / 命令 / 日志保持原文。
- 测试：`~/.vpn-grab/venv/bin/python -m unittest discover -s tests -v`（依赖缺失先 `./setup.sh`）。
- 重新生成并安装菜单栏 App：`./install.sh`；生成独立安装包：`./packaging/build_release.sh`。
- 任何面向用户的功能/行为变更都要同步更新 README 中文图文说明（见 `CONTRIBUTING.md`）。
