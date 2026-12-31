#!/bin/bash
# 创建 ~/.vpn-grab/venv 并安装 rumps / pyobjc / PyYAML（幂等）。
set -euo pipefail
PROJECT="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR="${VPN_GRAB_HOME:-$HOME/.vpn-grab}"
VENV="$HOME_DIR/venv"
mkdir -p "$HOME_DIR"/{logs,run,cache,bin,dist,archive} "$HOME_DIR/dist/ovpn"
if [ ! -x "$VENV/bin/python" ]; then
  /usr/bin/python3 -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install --disable-pip-version-check -q -r "$PROJECT/requirements.txt"
echo "依赖就绪: $VENV"
