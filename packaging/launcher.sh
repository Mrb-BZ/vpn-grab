#!/bin/bash
# vpn-grab.app 轻量壳：首次运行自动建 venv，然后启动原生菜单栏 App（LSUIElement，不占 Dock）
PROJECT="__PROJECT_DIR__"
HOME_DIR="${VPN_GRAB_HOME:-$HOME/.vpn-grab}"
LOG_DIR="$HOME_DIR/logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/menubar.log"
VENV_PY="$HOME_DIR/venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  "$PROJECT/setup.sh" >> "$LOG" 2>&1 || exit 1
fi
export PYTHONPATH="$PROJECT${PYTHONPATH:+:$PYTHONPATH}"
APP_BUNDLE="$(cd "$(dirname "$0")/../../.." && pwd)"
export VPN_GRAB_APP_PATH="$APP_BUNDLE"
# 注意：这里不能 exec。经 LaunchServices(open/双击) 启动时，exec 替换掉 bundle 的入口 bash 会让
# 子 Python 进程的 NSStatusItem 不显示；保持 bash 作为 bundle 主进程、python 作为子进程并 wait 才正常。
"$VENV_PY" -m vpn_grab.menubar >> "$LOG" 2>&1 &
child=$!
trap 'kill $child 2>/dev/null' EXIT TERM INT HUP
wait $child
