#!/bin/bash
# vpn-grab.app 独立发行版启动器：源码与依赖 wheel 都在 bundle 内，不依赖 git 仓库目录。
BUNDLE_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
RES_DIR="$BUNDLE_DIR/Contents/Resources"
HOME_DIR="${VPN_GRAB_HOME:-$HOME/.vpn-grab}"
LOG_DIR="$HOME_DIR/logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/menubar.log"
VENV_PY="$HOME_DIR/venv/bin/python"

# 首次运行（或环境不完整）：用 bundle 内自带的离线 wheel 建 ~/.vpn-grab/venv，不访问网络
if [ ! -x "$VENV_PY" ] || ! "$VENV_PY" -c "import rumps, objc, AppKit, yaml" >/dev/null 2>&1; then
  {
    echo "[$(date '+%F %T')] 首次运行：准备运行环境…"
    mkdir -p "$HOME_DIR"
    if [ ! -x "$VENV_PY" ]; then /usr/bin/python3 -m venv "$HOME_DIR/venv"; fi
    "$HOME_DIR/venv/bin/python" -m pip install --disable-pip-version-check --no-index \
      --find-links "$RES_DIR/wheels" -q -r "$RES_DIR/requirements.txt"
    "$HOME_DIR/venv/bin/python" -c "import rumps, objc, AppKit, yaml; print('deps ok')"
  } >> "$LOG" 2>&1 || { echo "[$(date '+%F %T')] 运行环境准备失败，详见 $LOG" >> "$LOG"; exit 1; }
fi

export PYTHONPATH="$RES_DIR${PYTHONPATH:+:$PYTHONPATH}"
export VPN_GRAB_APP_PATH="$BUNDLE_DIR"
# 注意：不能 exec。经 LaunchServices(open/双击) 启动时，exec 替换入口 bash 会导致菜单栏状态项不显示；
# 必须保持 bash 为 bundle 主进程、python 为子进程并 wait。
"$VENV_PY" -m vpn_grab.menubar >> "$LOG" 2>&1 &
child=$!
trap 'kill $child 2>/dev/null' EXIT TERM INT HUP
wait $child
