#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# 「鼠标切桌面」的构建/安装器 —— 触控板三指左右滑的鼠标版。
#
# 手势（实现和每个配置项的含义都在 mouse-spaces.swift，这里不抄）：
#   ① 按住中键（滚轮按下去）左右甩一下 → 切到旁边的桌面
#   ② 鼠标顶到屏幕最上沿，拨一格滚轮   → 切到旁边的桌面
#
# 用法：bash mouse-spaces.sh install | uninstall | status | selftest | left | right | notify
#
# 调手感（距离、方向、关掉某个手势、给某个 app 让路）一律改 mouse-spaces.json，
# 2 秒内自动生效。别去改 swift：重编 = 授权失效。做成 .app 是因为辅助功能授权
# 认的是 app 的 cdhash：重编一次 cdhash 就变，系统设置里那个勾就不算数了。
# ─────────────────────────────────────────────────────────────────────────────
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$HERE/mouse-spaces.swift"
CLI="$HERE/bin/mouse-spaces"
CONF="$HERE/mouse-spaces.json"

APP_NAME="MouseSpaces"
APP="$HOME/Applications/$APP_NAME.app"
EXEC="$APP/Contents/MacOS/$APP_NAME"
BUNDLE_ID="io.github.mouse-spaces"

LABEL="$BUNDLE_ID"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/mouse-spaces.log"

# CLI 版：手动跑 left / right / selftest 用的，跟 app 里那份是同一个二进制
build_cli() {
  mkdir -p "$HERE/bin"
  if [ ! -x "$CLI" ] || [ "$SRC" -nt "$CLI" ]; then
    swiftc -O -o "$CLI" "$SRC" || return 1
  fi
}

build_app() {
  # 源码没动就别重签：TCC 记的是 cdhash，白重签一次 = 白把辅助功能授权打掉一次
  if [ -x "$EXEC" ] && [ ! "$SRC" -nt "$EXEC" ]; then
    echo "（源码没变，沿用现有 app，授权不受影响）"
    return 0
  fi
  REBUILT=1

  mkdir -p "$APP/Contents/MacOS"
  cp "$CLI" "$EXEC" || return 1

  cat > "$APP/Contents/Info.plist" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleIdentifier</key>
	<string>$BUNDLE_ID</string>
	<key>CFBundleName</key>
	<string>$APP_NAME</string>
	<key>CFBundleDisplayName</key>
	<string>鼠标切桌面</string>
	<key>CFBundleExecutable</key>
	<string>$APP_NAME</string>
	<key>CFBundlePackageType</key>
	<string>APPL</string>
	<key>CFBundleShortVersionString</key>
	<string>1.0</string>
	<key>LSUIElement</key>
	<true/>
	<key>LSMinimumSystemVersion</key>
	<string>13.0</string>
</dict>
</plist>
PLISTEOF

  codesign --force --sign - "$APP" 2>/dev/null || {
    echo "❌ codesign 失败"; return 1; }
}

install_agent() {
  REBUILT=0
  build_cli || { echo "❌ 编译失败"; exit 1; }
  build_app || { echo "❌ app 构建失败"; exit 1; }
  mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

  cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>Label</key>
	<string>$LABEL</string>
	<key>ProgramArguments</key>
	<array>
		<string>$EXEC</string>
		<string>daemon</string>
		<string>$CONF</string>
	</array>
	<key>RunAtLoad</key>
	<true/>
	<key>KeepAlive</key>
	<true/>
	<key>ProcessType</key>
	<string>Interactive</string>
	<key>StandardErrorPath</key>
	<string>$HOME/Library/Logs/mouse-spaces.stderr.log</string>
</dict>
</plist>
PLISTEOF

  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
  launchctl bootstrap "gui/$(id -u)" "$PLIST" || { echo "❌ launchctl bootstrap 失败"; exit 1; }

  echo "✅ 已装好：$APP"
  echo "   配置 $CONF"
  echo "   日志 $LOG"

  if [ "$REBUILT" = "1" ]; then
    echo
    echo "⚠️ 新编译的 → 要在系统设置里给一次辅助功能授权（旧的勾还在也不算数）。"
    echo "   屏幕上会弹对话框，点「打开系统设置」，把「鼠标切桌面」打开。"
    echo "   列表里已经有一条打着勾的旧条目的话，先跑："
    echo "     tccutil reset Accessibility $BUNDLE_ID"
    echo "     launchctl kickstart -k gui/\$(id -u)/$LABEL"
    echo "   勾上之后不用重启，日志里出现「就绪」就是好了：bash $0 status"
  fi
}

uninstall_agent() {
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
  rm -f "$PLIST"
  rm -rf "$APP"
  echo "✅ 已卸载（app、LaunchAgent 都删了；源码和配置还在 $HERE）。"
  echo "   系统设置的辅助功能列表里会剩个失效条目，可以顺手删掉。"
}

case "${1:-status}" in
  install)   install_agent ;;
  uninstall) uninstall_agent ;;
  left|right|notify|selftest)
    build_cli || { echo "❌ 编译失败"; exit 1; }
    "$CLI" "$1" ;;
  status)
    if launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
      pgrep -f "$APP_NAME daemon" >/dev/null \
        && echo "✅ 运行中" \
        || echo "⚠️ agent 已加载但进程不在，看 ~/Library/Logs/mouse-spaces.stderr.log"
    else
      echo "❌ 没装"
    fi
    echo "--- 日志尾部 ---"
    tail -n 15 "$LOG" 2>/dev/null || echo "(还没有日志)"
    ;;
  *) echo "用法: $0 install | uninstall | status | selftest | left | right | notify"; exit 2 ;;
esac
