# vpn-grab

[![CI](https://github.com/Mrb-BZ/vpn-grab/actions/workflows/ci.yml/badge.svg)](https://github.com/Mrb-BZ/vpn-grab/actions/workflows/ci.yml)
![platform](https://img.shields.io/badge/platform-macOS%20arm64-blue)
![python](https://img.shields.io/badge/python-3.9-3776AB)

> macOS 原生菜单栏一键工具：从 13 个公开来源抓取免费代理节点与 VPNGate 配置 → 用 mihomo 内核真实测速（延迟 + 吞吐）→ 输出 Clash YAML / base64 URI 订阅 / 已通过握手的 `.ovpn` → **自动推送成 FlClash 当前配置并删除上一版**。

> ☕ **如果这个工具帮到了你**：欢迎 [请作者喝杯咖啡](DONATE.md)，支持项目持续维护与扩展更多实用工具。不捐也照常使用全部功能。

![菜单栏里的 VPN 按钮](docs/images/menubar-vpn.png)

*安装并启动后，屏幕顶部菜单栏会出现 `VPN` 文字按钮（上图位于「窗口」菜单与系统状态图标之间）。点它展开全部功能。*

---

## 目录

- [功能一览](#功能一览)
- [工作流程](#工作流程)
- [环境要求](#环境要求)
- [安装](#安装)
- [使用教程](#使用教程)
  - [1. 菜单栏界面](#1-菜单栏界面)
  - [2. 点「立即抓取」之后发生什么](#2-点立即抓取之后发生什么)
  - [3. 自动推送到 FlClash](#3-自动推送到-flclash)
  - [4. 输出文件怎么看、怎么用](#4-输出文件怎么看怎么用)
  - [5. 命令行用法](#5-命令行用法)
  - [6. 定时刷新与开机自启](#6-定时刷新与开机自启)
  - [7. OpenVPN（VPNGate）首次授权](#7-openvpnvpn-gate-首次授权)
- [来源清单](#来源清单)
- [判定规则与默认参数](#判定规则与默认参数)
- [配置 `~/.vpn-grab/config.json`](#配置-vpn-grabconfigjson)
- [数据与目录](#数据与目录)
- [故障排查 FAQ](#故障排查-faq)
- [开发与测试](#开发与测试)
- [贡献](#贡献)
- [赞助与捐赠](#赞助与捐赠)
- [交流与反馈](#交流与反馈)

---

## 功能一览

- 🎛 **原生菜单栏 App**：`LSUIElement` 形态，不占 Dock、不抢应用菜单；极简菜单，**勾选即设置**。
- 🌐 **13 个公开来源**：VPNGate、FreeClashNode 网页、4 个每日更新的 GitHub 订阅仓库，以及 7 个默认关闭的兜底/宽泛适配源（详见[来源清单](#来源清单)）。
- ⚡ **真实测速**：用固定版本的 mihomo 内核逐个节点做延迟 + 下载吞吐，不用「看起来能连」猜活。
- 📦 **三种输出**：Clash/mihomo YAML（自动分组）、base64 URI 订阅、只含握手成功项的 `.ovpn`。
- 🚀 **自动推送到 FlClash**：每次抓取完自动写入 FlClash 成为当前配置，旧托管配置删掉，原有订阅不动。
- 🔁 **定时**：菜单内 30/60 分钟；`--every 30m` 前台循环；`--install-agent` launchd 后台任务；菜单可勾「登录时启动」。
- 🔒 **不信任上游**：Clash YAML 按白名单重建字段，丢弃上游 `rules/script/dns` 等；`.ovpn` 保存前剥离可执行指令。
- 🧰 **纯 HTTP**：没有无头浏览器、没有验证码对抗、不需要任何账号。

---

## 工作流程

![vpn-grab 工作流程图](docs/images/flow.svg)

1. **抓取**：直连优先 → 环境变量代理 → `scutil --proxy` → 探活常见端口；每源直连 6s 超时切代理、退避重试 2 次；单源失败跳过、其余继续。
2. **解析**：URI 支持 `vmess / vless / trojan / ss / hysteria2(hy2)`；Clash YAML 支持 mihomo 的 `ss/ssr/vmess/vless/trojan/hysteria2/hysteria/tuic/wireguard`，按类型白名单重建。
3. **去重命名**：语义唯一键去重，同一节点保留带原始 URI 的条目；`🇯🇵 JP-01` 风格命名。
4. **测速**：先用 mihomo 的控制接口测延迟，再通过独立监听端口下载测吞吐，存活即入输出。
5. **输出**：写 `~/.vpn-grab/dist/` 并归档一份。
6. **推送 FlClash**：短暂重启 FlClash，把新配置换成当前配置（失败自动回滚）。
7. **定时/后台**：跳过需要系统授权的 OpenVPN 验证，保留上次人工验证通过的 `.ovpn`。

---

## 环境要求

| 项目 | 要求 |
|---|---|
| 系统 | macOS，Apple Silicon（arm64） |
| Python | `/usr/bin/python3` 3.9（Command Line Tools 自带） |
| 随系统工具 | `curl`、`osascript`、`launchctl`、`defaults`、`sqlite3`（均由 macOS 提供） |
| 可选 | FlClash（`/Applications/FlClash.app`）——启用自动推送时使用；OpenVPN 验证首次会自动装 Homebrew + openvpn |
| 网络 | 能访问 GitHub raw、FreeClashNode、VPNGate 等公开源；本机有可用代理更好 |

---

## 安装

### 方式 A：下载安装包（推荐，双击即用）

前往 [Releases](https://github.com/Mrb-BZ/vpn-grab/releases/latest) 下载：

| 文件 | 用法 |
|---|---|
| `vpn-grab-1.0.0.dmg` | 双击挂载 → 把 `vpn-grab` 拖进 Applications 文件夹 → 打开 |
| `vpn-grab-1.0.0.zip` | 解压得到 `vpn-grab.app` → 拖进 Applications 文件夹 → 打开 |

- 首次打开会弹「无法验证开发者」：在 `vpn-grab.app` 上**右键 → 打开 → 再点「打开」**即可（开源项目未做 Apple 开发者公证）；之后可正常双击。
- 首次启动会自动在后台准备运行环境（bundle 内自带离线依赖，几秒钟），随后屏幕顶部菜单栏出现 `VPN`。
- 要求：macOS Apple Silicon（arm64），系统自带 Python 3.9（Command Line Tools）。
- 升级：下载新版本安装包替换 `/Applications/vpn-grab.app` 即可，`~/.vpn-grab/` 下的配置和输出会保留。

### 方式 B：从源码安装（开发 / 想跟进最新提交）

```bash
git clone https://github.com/Mrb-BZ/vpn-grab.git
cd vpn-grab
./install.sh
```

`install.sh` 会依次做：

1. `setup.sh`：建 `~/.vpn-grab/venv`（幂等），安装 `rumps==0.4.0`、`pyobjc-framework-Cocoa==11.1`、`PyYAML==6.0.2`。
2. 用 `packaging/launcher.sh` + `packaging/Info.plist` 模板**现场生成** `vpn-grab.app`（替换为本仓库的当前路径），项目目录一份、`/Applications/vpn-grab.app` 一份。
3. 若已有旧实例先退出，再 `open` 新的 `/Applications/vpn-grab.app`。

安装成功的标志：**顶部菜单栏出现 `VPN`**（见页面顶部截图）。

> 也可以不装 App，只用命令行：`./bin/vpn-grab`（见下文）。
> 生成的 `.app` 不进 git；仓库搬家后重新跑一次 `./install.sh` 即可。

---

## 使用教程

### 1. 菜单栏界面

点顶部 `VPN`，菜单从上到下：

| 菜单项 | 说明 |
|---|---|
| 顶部状态行 | `最近：存活 9 · 失败 839 · OpenVPN 0 · 23:31`（完成一次抓取后更新） |
| **🚀 立即抓取** | 完整流程：抓取 → 延迟/吞吐测速 → 输出 → 推 FlClash → 弹系统通知 |
| **来源 ▸** | 13 个源，每项前打勾开关；点一下即写回配置，无需保存 |
| **格式 ▸** | Clash YAML / base64 URI 订阅 / OpenVPN `.ovpn` 三个输出开关 |
| **定时 ▸** | 关闭 / 每 30 分钟 / 每 60 分钟（App 常驻时生效） |
| **登录时启动** | 勾选即注册 macOS 登录项，开机自动在菜单栏出现（默认关） |
| **打开输出文件夹** | 在访达中打开 `~/.vpn-grab/dist/` |
| **退出** | 退出 App（`--install-agent` 的 launchd 任务不受影响） |

抓取过程中菜单栏标题会变化：

| 状态 | 标题 |
|---|---|
| 空闲 | `VPN` |
| 抓取源 | `VPN …` |
| 延迟 / 吞吐 / OpenVPN 进度 | `VPN 12/96`（已完成 / 总数） |
| 安装 OpenVPN | `VPN 安装…` |
| 完成 | `VPN ✓9`，并发系统通知：`存活 9 · 失败 839 · OpenVPN 0 · 耗时 287s` |
| 失败 | `VPN ⚠`，通知失败原因 |

> 菜单栏文字没有出现？见 [FAQ](#故障排查-faq)。

### 2. 点「立即抓取」之后发生什么

1. **抓取**（10–30 秒）：13 个源中勾选的那些并发拉取；日志在 `~/.vpn-grab/logs/`。
2. **去重/命名**：例如一次实测：解析 1478 条 → 去重后 850 个节点。
3. **延迟测速**：每个节点经 mihomo 访问 `https://www.gstatic.com/generate_204`，5s 超时 ×2 取低、并发 16。850 个节点约需 5–8 分钟（大量死节点要等满 10 秒）。
4. **吞吐测速**：存活节点经 mihomo 下载 5MB 或 8s 先到为准、并发 4。
5. **输出**：写 `~/.vpn-grab/dist/` 并归档。
6. **推送 FlClash**：自动完成（见下一节）。
7. **通知**：系统通知 + 菜单栏 `VPN ✓N`。

### 3. 自动推送到 FlClash

默认开启（`config.json` → `"flclash_push": true`）。每次抓取出存活节点并生成 Clash YAML 后自动执行：

1. 若 FlClash 正在运行：先让它退出（`osascript quit`，超时则 SIGTERM）。
2. 把 FlClash 的 `database.sqlite`、`profiles/`、偏好设置备份到 `~/.vpn-grab/backups/flclash/`。
3. 把最新 YAML 写入 `~/Library/Application Support/com.follow.clash/profiles/816000000000000001.yaml`。
4. 在 FlClash 的 `database.sqlite` 的 `profiles` 表里：**删除旧的 vpn-grab 托管配置**（固定 id `816000000000000001`，或 label 以 `vpn-grab` 开头），插入新行：`type=file`、label `vpn-grab 自动更新`、`auto_update=0`。
5. 把偏好设置 `flutter.config.currentProfileId` 指向该配置。
6. 重新打开 FlClash，校验 7890 端口恢复、系统代理仍开启，并确认 `currentProfileId` 生效。
7. **任一步失败**：从备份恢复 FlClash 并重新打开，不影响其它输出。

![FlClash 仪表盘显示 vpn-grab 自动更新](docs/images/flclash-dashboard.png)

*推送后的 FlClash 仪表盘：配置卡片显示 **vpn-grab 自动更新**（9 代理 / 4 策略组 / 1 规则），右侧策略组是 vpn-grab 生成的手动选择、自动选择、🇺🇸 美国、🇩🇪 德国。*

要点：

- **只动 vpn-grab 自己的配置**；你原有的订阅（例如「星辰加速」）行和文件原样保留。
- 每次都是**原地更新同一个托管配置**并删除旧版；不会越堆越多。
- 推送时 FlClash 会短暂重启约 **3–5 秒**，系统代理自动恢复。
- `--no-flclash` 跳过本次；`"flclash_push": false` 永久关闭。
- FlClash 没在运行时：只写配置文件与偏好，不主动启动它，下次打开即生效。
- 结果记在 `dist/report.json` 的 `flclash` 字段：`ok / profile_id / label / restarted / replaced / error`。

### 4. 输出文件怎么看、怎么用

全部在 `~/.vpn-grab/dist/`：

| 文件 | 用途 | 怎么用 |
|---|---|---|
| `vpn-grab.yaml` | Clash/mihomo 配置 | FlClash 已被自动推送；其它客户端可直接导入。分组：`🚀 手动选择`、`⚡ 自动选择`（url-test 全部节点）、节点 ≥2 的地区组（url-test） |
| `vpn-grab.txt` | base64 URI 订阅 | v2rayN / Shadowrocket 等「从剪贴板导入」 |
| `ovpn/<CC>_<IP>.ovpn` | 仅握手成功且探测通过的 VPNGate 配置 | 用 OpenVPN 客户端导入；首次需 `vpn / vpn` 凭据 |
| `report.json` | 本次运行报告 | 各源成功/失败与原因、解析/去重/存活计数、节点延迟/吞吐清单、OpenVPN 结果、FlClash 推送结果 |
| `archive/<时间戳>/` | 每次运行的快照 | 自动保留最近 10 份；`~/.vpn-grab/backups/flclash/` 另存 FlClash 推送前备份 |

`report.json` 结构示例（节选）：

```json
{
  "generated_at": "2026-12-31T23:29:34+08:00",
  "duration_s": 320.5,
  "stats": {"parsed": 1478, "unique": 850, "tested": 848, "alive": 9, "dead": 839, "ovpn_candidates": 95},
  "nodes": [{"name": "🇺🇸 US-41", "type": "ss", "server": "64.204.147.189", "port": 19999, "latency_ms": 828, "speed_mbps": 0.151}],
  "openvpn": {"performed": true, "installed": true, "verified": [], "failed": 95, "skipped_reason": null},
  "outputs": {"clash": "~/.vpn-grab/dist/vpn-grab.yaml", "uri": "~/.vpn-grab/dist/vpn-grab.txt", "ovpn_dir": "~/.vpn-grab/dist/ovpn", "ovpn_files": 0},
  "flclash": {"ok": true, "profile_id": 816000000000000001, "label": "vpn-grab 自动更新", "restarted": true, "was_running": true, "replaced": [816000000000000001]}
}
```

### 5. 命令行用法

```bash
./bin/vpn-grab                      # 跑一次（首次启用 OpenVPN 验证会弹系统授权框）
./bin/vpn-grab --no-openvpn         # 本次跳过 OpenVPN 验证
./bin/vpn-grab --no-flclash         # 本次不推送 FlClash（不重启 FlClash）
./bin/vpn-grab --sources ripaojiedian,mfuu    # 临时只跑指定来源
./bin/vpn-grab --formats clash,uri            # 临时只出指定格式
./bin/vpn-grab --proxy http://127.0.0.1:7890  # 指定 HTTP 代理出口
./bin/vpn-grab --every 30m          # 前台循环；定时触发会跳过 OpenVPN 并保留上次通过的 .ovpn
./bin/vpn-grab --install-agent      # 安装 launchd 定时任务（默认每 30m，可用 --every 改）
./bin/vpn-grab --uninstall-agent    # 卸载 launchd 任务
./bin/vpn-grab --update-core        # 重新下载并校验 mihomo 内核
./bin/vpn-grab --menubar            # 启动菜单栏 App（等同双击 vpn-grab.app）
./bin/vpn-grab --version
```

- `--sources` / `--formats` 只覆盖**本次进程**，不写回 `config.json`。
- 所有源都失败且没有可用节点时，退出码非零。
- 详细过程日志由 `--every` / launchd 写进 `~/.vpn-grab/logs/launchd.out.log`。

### 6. 定时刷新与开机自启

| 方式 | 怎么开 | 何时生效 | 说明 |
|---|---|---|---|
| 菜单「定时」 | 菜单里选 30 / 60 分钟 | App 常驻时 | 定时触发会跳过 OpenVPN 验证，保留上次人工验证通过的 `.ovpn` |
| 前台循环 | `./bin/vpn-grab --every 30m` | 终端窗口开着 | Ctrl-C 退出 |
| launchd 后台 | `./bin/vpn-grab --install-agent [--every 30m]` | 登录后持续 | 写 `~/Library/LaunchAgents/com.vpngrab.agent.plist`，`StartInterval=1800`，`RunAtLoad=false` |
| 登录时启动菜单栏 | 菜单勾「登录时启动」 | 下次登录 | 注册 macOS 登录项，指向实际运行的 `.app`（`/Applications/vpn-grab.app`） |

定时/后台运行同样会在完成后**推送到 FlClash**（会短暂重启 FlClash）。

### 7. OpenVPN（VPNGate）首次授权

mihomo 不承载 OpenVPN，所以 `.ovpn` 单独处理，验证标准与代理节点相同：**握手成功 + 探测 URL（HTTP 204）+ 5MB/8s 吞吐**。

首次启用（`openvpn_verify=true` + 勾选 VPNGate + 勾选 ovpn 格式 + 不是定时触发）时：

1. **系统授权框 #1**（管理员密码）：创建 `/opt/homebrew` 并把目录授权给当前用户；随后以用户身份运行 Homebrew 官方安装脚本，再 `brew install openvpn`（2.7.10 + lz4/lzo/openssl@4/pkcs11-helper，约几分钟）。
2. **系统授权框 #2**：以 root 运行 `vpn_grab/openvpn_worker.py` 批量验证当前 VPNGate 列表（实测约 96 个配置，4 并发）。
3. 验证细节：测试副本剥离 `redirect-gateway / route* / dhcp-option / auth-user-pass / script-security / up / down / plugin…`，命令行追加 `--route-nopull`；探测用 `curl --interface utunN` **只让探测流量走隧道**，不改默认路由；凭据用 VPNGate 通用的 `vpn / vpn`（仅写入临时文件）。
4. **只输出握手成功的 `.ovpn`** 到 `dist/ovpn/`，并剥掉可执行指令；失败/未测的丢弃。
5. 定时/后台触发：跳过需要授权框的 OpenVPN 验证，保留上次人工验证通过的 `.ovpn` 并沿用其 `verified_at`。
6. 会在本机留下 Homebrew（`/opt/homebrew`）与 openvpn；可 `brew uninstall openvpn`，不随工具自动删。

> 取消授权框：记录 `openvpn.error`，保留上次通过的 `.ovpn`，其它输出照常。

---

## 来源清单

| 默认开（6） | 说明 |
|---|---|
| VPNGate OpenVPN | `https://www.vpngate.net/api/iphone/`，CSV 末列 base64 → `.ovpn`；本机常需经代理 |
| FreeClashNode 网页 | `https://www.freeclashnode.com/`，首页找当日文章 → 取当日主包 `0-*.txt` + `0-*.yaml`；当日缺失回退前一天并标注 |
| ripaojiedian/freenode | `raw.githubusercontent.com/ripaojiedian/freenode/main/sub`（base64，约 22 条） |
| Pawdroid/Free-servers | `raw.githubusercontent.com/Pawdroid/Free-servers/main/sub` |
| mfuu/FreeProxies | `master/sub`（base64）+ `master/sub.yaml`（Clash） |
| mahdibland/V2RayAggregator | `master/Eternity`（base64，约 200 条 ss） |

| 默认关（7，菜单可勾） | 说明 |
|---|---|
| freefq/free | 停更兜底（最后更新 2024-08） |
| ermaozi/get_subscribe | `subscribe/v2ray.txt` |
| free-nodes/v2rayfree | `main/sub`（原 aiboboxx/v2rayfree） |
| nodefree.org / v2rayshare.com / youneedawiki.com / merlinblog.xyz | 网页宽松适配（找当日文章/订阅链接/页面内 URI；当前网络多为超时，结构未识别时记失败） |

**明确不写适配器、只在报告里记 skipped**：已停放的 clashnode.com、实为 HTTP/SOCKS 代理列表的 freevpnnode.com、SPA 需 JS 的 nodebuf、死 DNS 域名（free.ymkeji.com / nodeshare.in / www.v2ray.cfd）、证书错误的 www.freev2ray.org、被 GitHub 403 block 的 barry-far/V2ray-Configs，以及需要登录/按需生成账号的 D 类「共享账号」站。

---

## 判定规则与默认参数

| 环节 | 规则 |
|---|---|
| 出口 | 直连优先（6s）→ 环境变量代理 → `scutil --proxy` → 探活 `127.0.0.1` 7890/7891/1087/1080 第一个通的；代理失败退避重试 2 次（1s、2s）；HTTP 用系统 curl（本机 FlClash 代理在 Python urllib 下会间歇 TLS EOF） |
| URI 协议 | `vmess`（base64 JSON）、`vless`（含 reality/ws/grpc/h2/http）、`trojan`、`ss`（含 obfs / v2ray-plugin）、`hysteria2(hy2)`；其它 scheme 跳过并计数 |
| Clash YAML | 按类型白名单重建字段（丢弃 `rules/script/dns/proxy-groups` 等）；不支持的协议/字段跳过并记日志 |
| 去重键 | 协议 + 服务器 + 端口 + 凭据 + network/sni/ws path/grpc service/reality 公钥/flow/plugin；同键优先保留带 URI 的 |
| 命名 | 从源名提示里的国旗 / 中文名 / 两位国家码识别，如 `🇯🇵 JP-01`；识别不到用 `协议-主机:端口`；不查 GeoIP |
| 延迟 | mihomo `GET /proxies/{name}/delay?url=https://www.gstatic.com/generate_204&timeout=5000`，2 次取低，并发 16 |
| 吞吐 | mihomo 独立 http 入口下载 `https://speed.cloudflare.com/__down?bytes=5000000`，5MB 或 8s 先到为准、并发 4；Cloudflare 403 时自动回退 `https://download.thinkbroadband.com/5MB.zip`（`speed_url_fallbacks` 可改） |
| 准入 | 延迟测试通过即入输出（`report.json` 标延迟与吞吐，按延迟升序）；界面/配置可按阈值筛选导出 |
| OpenVPN | 同标准；`--route-nopull`；只让探测走隧道；只输出握手成功的 `.ovpn` |
| 归档 | `archive/<YYYYmmdd-HHMMSS>/`，自动保留最近 10 份 |

---

## 配置 `~/.vpn-grab/config.json`

菜单勾选即时写回；`load_config()` 会补齐缺省键。常改项：

| 键 | 默认 | 说明 |
|---|---|---|
| `sources` | 见来源清单 | 每个源 `true/false` |
| `formats` | `{"clash": true, "uri": true, "ovpn": true}` | 输出格式开关 |
| `flclash_push` | `true` | 抓取后自动推送到 FlClash（会短暂重启 FlClash） |
| `openvpn_verify` | `true` | 是否做 OpenVPN 真实验证（首次需管理员授权） |
| `schedule_minutes` | `0` | 菜单定时间隔（0 关闭；30 / 60） |
| `latency_concurrency` / `throughput_concurrency` | `16` / `4` | 测速并发 |
| `latency_timeout_ms` / `latency_attempts` | `5000` / `2` | 延迟规则 |
| `throughput_seconds` / `throughput_bytes` | `8` / `5000000` | 吞吐规则 |
| `probe_url` / `speed_url` | gstatic 204 / Cloudflare 5MB | 探测 URL |
| `speed_url_fallbacks` | `["https://download.thinkbroadband.com/5MB.zip"]` | 吞吐备选（Cloudflare 对部分免费节点 IP 返回 403） |
| `fetch_direct_timeout` / `fetch_proxy_timeout` / `fetch_retries` | `6` / `8` / `2` | 拉取超时与重试 |
| `archive_keep` | `10` | 归档保留份数 |
| `core_version` / `core_sha256` | `v1.19.36` / `49ef7ee8…536acb` | 固定的 mihomo 内核与校验 |
| `openvpn_workers` / `openvpn_timeout_s` | `4` / `20` | OpenVPN 并发与握手超时 |
| `default_interval` | `"30m"` | `--install-agent` 默认间隔 |
| `login_item_enabled` | `false` | 菜单「登录时启动」状态（由菜单维护） |

---

## 数据与目录

```
vpn-grab/                         仓库（源码）
├─ README.md  CONTRIBUTING.md
├─ install.sh  setup.sh  requirements.txt
├─ bin/vpn-grab                   CLI 启动器
├─ packaging/launcher.sh          生成 .app 的启动器模板（含非 exec 说明）
├─ packaging/Info.plist           LSUIElement=true 的 Info.plist
├─ docs/images/                   README 用图（截图 / 流程图）
├─ tests/test_vpn_grab.py         17 项单测
└─ vpn_grab/
   ├─ cli.py  menubar.py          命令行 / 原生菜单栏（rumps + pyobjc）
   ├─ config.py  fetch.py         配置路径 / 出口发现 + curl 重试
   ├─ sources.py  parsers.py  nodes.py   13 源适配器 / URI·YAML 解析 / 去重命名
   ├─ core.py                     mihomo 下载校验、runtime 配置、延迟/吞吐
   ├─ openvpn.py  openvpn_worker.py     安装授权 / .ovpn 消毒 / root 验证 worker
   ├─ outputs.py  pipeline.py     输出归档 / 总流水线
   └─ flclash.py                  FlClash 推送（备份 / sqlite / 偏好 / 重启 / 回滚）

~/.vpn-grab/                      运行数据（不进 git）
├─ venv/                          Python 依赖
├─ bin/mihomo                     固定版本内核（sha256 校验后安装）
├─ cache/  logs/  run/            内核下载缓存、日志、测速 runtime
├─ dist/                          最新输出（yaml / txt / ovpn/ / report.json）
├─ archive/<时间戳>/              历史快照（保留 10 份）
├─ backups/flclash/               推送 FlClash 前的备份（恢复用）
└─ config.json                    用户配置
```

mihomo 内核：固定 `v1.19.36` 的 `mihomo-darwin-arm64-v1.19.36.gz`（22,903,729 B），sha256 `49ef7ee8877093f645c1c3b233af7846411591fca2c02c95e9626ae558536acb`（GitHub release asset digest）。下载带断点续传，官方通道不行时回退 `gh-proxy.com` / `ghproxy.net` 镜像，**无论哪条通道都做 sha256 校验**。

---

## 故障排查 FAQ

**Q：菜单栏看不到 `VPN` 按钮？**
- 确认 App 在跑：`pgrep -fl vpn_grab.menubar`。首次安装后要等 2–3 秒。
- 重新安装：`./install.sh`（会重新生成 `/Applications/vpn-grab.app` 并重启）。
- 已知坑：`.app` 启动器不能写成 `exec python …`，否则经 Finder 双击 / `open`（LaunchServices）启动时 NSStatusItem 静默不显示；必须保持 `packaging/launcher.sh` 里「bash 留前台、python 子进程 wait」的写法。
- 若菜单栏被刘海/其它图标挤占：按住 `⌘` 拖动图标重新排序。

**Q：抓取很慢或源失败？**
- 免费源 + 本机代理都不稳。直连 6s 超时后会自动切系统代理（`scutil --proxy`）并退避重试 2 次；单源失败不影响其它源。
- 看 `dist/report.json` → `sources[].error` / `note` / `skipped`。
- mihomo 内核下载失败：稍后重跑 `./bin/vpn-grab --update-core`（会断点续传）。

**Q：吞吐很多是 0？**
- 免费节点自身对 `speed.cloudflare.com` 常返回 403，已自动回退 thinkbroadband 5MB；仍为 0 说明该节点这两个测速地址都不通（延迟通过只代表 204 能过）。可改 `speed_url_fallbacks`。

**Q：FlClash 推送失败会怎样？**
- 任一步失败会从 `~/.vpn-grab/backups/flclash/` 回滚并重新打开 FlClash；`report.json.flclash.error` 有原因；其它输出照常。
- 想临时不打扰 FlClash：`--no-flclash`；永久关：`"flclash_push": false`。
- 推送会让 FlClash 重启约 3–5 秒；如果此刻正在用 FlClash 代理，连接会闪断后自动恢复。

**Q：FlClash 里会保留几个 vpn-grab 配置？**
- 永远只有 1 个：「vpn-grab 自动更新」，固定 id `816000000000000001`；每次原地更新并删除上一版。你的其它订阅（如「星辰加速」）不受影响。

**Q：OpenVPN 授权框取消了 / 装 Homebrew 失败？**
- 记录 `openvpn.error`，保留上次通过的 `.ovpn`，其余输出照常。再点一次「立即抓取」会重新弹授权。
- 本机没有 `brew`、没有 openvpn 时无法跳过；只验证代理节点可勾掉 VPNGate 或 `.ovpn` 格式。

**Q：看日志？**
`~/.vpn-grab/logs/`：`mihomo.log`、`openvpn-worker.log`、`launchd.out.log`、`launchd.err.log`、`menubar.log`。

**Q：卸载 / 清理？**
- 退出 App、`./bin/vpn-grab --uninstall-agent`（如装了 launchd）；菜单取消「登录时启动」。
- 删除 `/Applications/vpn-grab.app` 与项目里的 `vpn-grab.app`；删除 `~/.vpn-grab/` 即清掉全部数据（含 venv、备份）。
- OpenVPN 验证装过的 Homebrew/openvpn 如需移除：`brew uninstall openvpn`（Homebrew 本身不会自动删）。

---

## 开发与测试

```bash
./setup.sh                                                       # 建 venv + 依赖（幂等）
~/.vpn-grab/venv/bin/python -m unittest discover -s tests -v     # 17 项单测（解析/去重/输出/消毒）
./bin/vpn-grab --no-openvpn --sources ripaojiedian              # 小源端到端冒烟（约 30s）
./install.sh                                                     # 重新生成 .app 并重装
```

CI：GitHub Actions（`.github/workflows/ci.yml`）在每次 push / PR 上跑 `macos-latest` + Python 3.9 + `PyYAML==6.0.2` + 全部单测。

> 说明：单测只覆盖纯逻辑（解析、白名单、去重、命名、Clash 配置、`.ovpn` 消毒等 17 项）；真实网络抓取/测速/FlClash 推送/OpenVPN 授权需要在本机运行验证。

---

## 贡献

欢迎 Issue 与 PR。提交前请看 [CONTRIBUTING.md](CONTRIBUTING.md)：跑一遍单测、不要提交生成物与任何个人敏感信息、用户可见改动请同步更新 README 说明与截图。

---

## 交流与反馈

- 有问题、建议或想报 bug：直接在本仓库开 **Issue**。请尽量附上：macOS 版本、复现步骤、报错信息，以及 `~/.vpn-grab/logs/` 相关日志或 `dist/report.json` 里的 `sources` 状态（**贴之前先打码 token、订阅地址、个人 IP、用户名路径**）。
- 项目交流（Issue / PR 评论）会以中文回复；可复现的问题会修复并同步更新中文图文说明。商务 / 捐赠合作 / 安全披露等请直接联系仓库所有者。
- 想贡献代码？欢迎开 Issue 或提 PR，提交前请先看 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

## 赞助与捐赠

vpn-grab 免费、无广告、不锁功能。持续维护、适配不断变化的来源、打磨体验以及扩展更多实用工具，都需要投入时间和精力。如果它帮到了你，欢迎请作者喝杯咖啡，支持这个项目一直做下去。

<img src="docs/images/wechat-donate.jpg" width="320" alt="微信支付收款码（收款方：包子(*委)）">

- 微信扫码 → 核对收款方 **包子(*委)** → 随心金额（¥5 / ¥10 / ¥20 / ¥50 或自定义）
- 备注 `vpn-grab` 或你的 GitHub ID（想被写进致谢名单的话）
- **捐赠完全自愿**：不捐也照常完整使用全部功能；不接受未成年人捐赠

更多说明、资金用途与透明承诺见 [DONATE.md](DONATE.md)。

---

## 许可

本仓库暂未指定开源许可证（默认保留所有权利）。如需再分发或商用，请先联系仓库所有者。
