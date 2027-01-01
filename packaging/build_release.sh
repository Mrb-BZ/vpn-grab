#!/bin/bash
# 生成可分发安装包：
#   build/vpn-grab.app           独立 .app（内含 vpn_grab 源码 + 离线依赖 wheel）
#   build/vpn-grab-<ver>.dmg     双击挂载 → 拖进 Applications
#   build/vpn-grab-<ver>.zip     解压即用的 .app
# 用法：./packaging/build_release.sh [版本号]
set -euo pipefail
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${1:-$(/usr/bin/python3 -c "import plistlib;print(plistlib.load(open('$PROJECT/packaging/Info.plist','rb'))['CFBundleShortVersionString'])")}"
BUILD="$PROJECT/build"
APP="$BUILD/pkg/vpn-grab.app"

rm -rf "$BUILD"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/vpn_grab"

cp "$PROJECT/packaging/Info.plist" "$APP/Contents/Info.plist"
printf 'APPL????' > "$APP/Contents/PkgInfo"
cp "$PROJECT/packaging/release_launcher.sh" "$APP/Contents/MacOS/vpn-grab"
chmod +x "$APP/Contents/MacOS/vpn-grab"

rsync -a --exclude '__pycache__' --exclude '*.pyc' "$PROJECT/vpn_grab/" "$APP/Contents/Resources/vpn_grab/"
cp "$PROJECT/requirements.txt" "$APP/Contents/Resources/requirements.txt"
cp -R "$PROJECT/packaging/wheels" "$APP/Contents/Resources/wheels"

# 去扩展属性；ad-hoc 签名（没有 Apple Developer ID 公证，首次打开需右键→打开）
xattr -cr "$APP" 2>/dev/null || true
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || echo "warn: ad-hoc codesign failed"

# DMG：app + Applications 快捷方式
DMG_DIR="$BUILD/dmg"
mkdir -p "$DMG_DIR"
cp -R "$APP" "$DMG_DIR/vpn-grab.app"
ln -s /Applications "$DMG_DIR/Applications"
hdiutil create -volname "vpn-grab $VERSION" -srcfolder "$DMG_DIR" -ov -format UDZO "$BUILD/vpn-grab-$VERSION.dmg" >/dev/null

# ZIP：解压得到 vpn-grab.app
( cd "$DMG_DIR" && ditto -c -k --sequesterRsrc --keepParent vpn-grab.app "$BUILD/vpn-grab-$VERSION.zip" )

echo "构建完成（v${VERSION}）："
ls -lah "$BUILD/vpn-grab-$VERSION.dmg" "$BUILD/vpn-grab-$VERSION.zip"
