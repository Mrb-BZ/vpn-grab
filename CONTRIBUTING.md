# 贡献指南

感谢关注 vpn-grab！欢迎开 Issue 提建议、报 bug，也欢迎直接提 PR。

## 提交 PR 前

- 先跑单测（依赖缺失时先 `./setup.sh`）：
  ```bash
  ~/.vpn-grab/venv/bin/python -m unittest discover -s tests -v
  ```
- 只改与本次相关的内容；不要提交生成的 `vpn-grab.app/`、`__pycache__/`、`.DS_Store`、日志、本地配置与备份。
- **不要提交任何凭据或个人数据**：token、订阅地址、个人 IP、本机绝对路径、FlClash 的 `database.sqlite` / `profiles/`、未打码的截图等。截图请先打码并在入库前去掉 EXIF 元数据。
- 用户可见的改动请同步更新 [README.md](README.md) 对应说明与截图（图片放 `docs/images/`），保持文档与行为一致。
- 主分支是 `main`；CI 在每次 push / PR 上运行单测（`macos-latest`、Python 3.9）。详见 [.github/workflows/ci.yml](.github/workflows/ci.yml)。

## 代码结构

见 README 的[数据与目录](README.md#数据与目录)一节：抓取与源适配器在 `vpn_grab/sources.py`，解析在 `parsers.py`，测速在 `core.py`，FlClash 推送在 `flclash.py`，OpenVPN 在 `openvpn.py`，界面在 `menubar.py`。

## 提交信息

用简短中文或英文说明「改了什么/为什么」即可；一个 PR 聚焦一件事。
