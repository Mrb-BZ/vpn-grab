#!/bin/bash
# 一键安装：准备 venv 依赖 → 用 packaging/ 模板生成 vpn-grab.app → 装进 /Applications → 启动菜单栏 App
# 模板里的 __PROJECT_DIR__ 会被替换成本仓库的当前绝对路径，所以 clone 到任何目录都能用。
set -euo pipefail
PROJECT="$(cd "$(dirname "$0")" && pwd)"
"$PROJECT/setup.sh"

build_app() {
  local dest="$1"
  rm -rf "$dest"
  mkdir -p "$dest/Contents/MacOS"
  cp "$PROJECT/packaging/Info.plist" "$dest/Contents/Info.plist"
  printf 'APPL????' > "$dest/Contents/PkgInfo"
  /usr/bin/python3 - "$PROJECT" "$PROJECT/packaging/launcher.sh" "$dest/Contents/MacOS/vpn-grab" <<'PY'
import sys
project, src, dst = sys.argv[1:4]
s = open(src, encoding="utf-8").read()
esc = project.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")
s = s.replace("__PROJECT_DIR__", esc)
open(dst, "w", encoding="utf-8").write(s)
PY
  chmod +x "$dest/Contents/MacOS/vpn-grab"
}

# 项目目录里也放一份生成的 .app（已被 .gitignore 忽略），方便直接双击
build_app "$PROJECT/vpn-grab.app"

DEST="/Applications/vpn-grab.app"
# 先退出正在跑的旧实例，避免出现两个菜单栏图标
pkill -f "vpn_grab.menubar" 2>/dev/null || true
sleep 1
build_app "$DEST"
/usr/bin/open "$DEST"
echo "已安装并启动: ${DEST}  （菜单栏顶部会出现 VPN 文字，点它展开菜单）"
