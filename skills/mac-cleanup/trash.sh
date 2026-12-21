#!/bin/bash
# 把给的路径放进废纸篓（能「放回原处」），每条都记日志。从不 rm。
# 优先用系统自带的 /usr/bin/trash（macOS 15 起才有）；没有就让访达来放，
# 那条路要给终端开「系统设置 › 隐私与安全性 › 自动化 › 访达」。
# 会写 ~/.Trash 和 ~/Library/Logs，要在 Claude Code 沙盒外跑。
# 用法：bash trash.sh "/路径/一" "/路径/二" ...
set -u
LOG="$HOME/Library/Logs/mac-cleanup.log"

human () { awk -v k="${1:-0}" 'BEGIN{split("K M G T",u);s=k;i=1;while(s>=1024&&i<4){s/=1024;i++};printf("%.1f%s",s,u[i])}'; }
log_op () { printf '%s\t%s\t%s\t%s\n' "$(date '+%F %T')" "$1" "$2" "$3" >> "$LOG" 2>/dev/null; }

to_trash () {
  if [ -x /usr/bin/trash ]; then
    /usr/bin/trash "$1" >/dev/null 2>&1
  else
    # 路径走参数传进去，不拼进脚本文本，名字里有引号也不会出事
    osascript -e 'on run argv' -e 'tell application "Finder" to delete (POSIX file (item 1 of argv) as alias)' \
      -e 'end run' "$1" >/dev/null 2>&1
  fi
}

[ "$#" -eq 0 ] && { echo "用法：trash.sh <路径> [<路径> ...]"; exit 1; }
mkdir -p "$(dirname "$LOG")" 2>/dev/null
{ : >> "$LOG"; } 2>/dev/null || echo "⚠ 日志写不进 $LOG，照样放进废纸篓，但这次不留记录。"

ok=0
total=0
for p in "$@"; do
  # 必须是绝对路径，而且不能是根目录、家目录或家目录的上一级
  case "$p" in
    /*) ;;
    *) echo "  ✗ 要绝对路径：$p"; continue ;;
  esac
  case "${p%/}" in
    ''|/Users|"$HOME"|"$HOME/Library"|/System*|/Library|/Applications)
      echo "  ✗ 不动这个：$p"; continue ;;
  esac
  if [ ! -e "$p" ]; then echo "  找不到：$p"; continue; fi
  kb=$(du -sk "$p" 2>/dev/null | awk '{print $1}')
  sz=$(human "${kb:-0}")
  to_trash "$p"
  if [ -e "$p" ]; then
    echo "  ✗ 没放进去（权限不够，或者正在用）：$p"
    log_op trash-failed "$sz" "$p"
  else
    echo "  ✓ $sz  $p"
    log_op trashed "$sz" "$p"
    ok=$((ok + 1))
    total=$((total + ${kb:-0}))
  fi
done

echo
echo "放进废纸篓 $ok 个，共 $(human "$total")。空间还没腾出来，清空废纸篓才算。"
echo "放错了：打开废纸篓，右键 › 放回原处。"
echo "日志：$LOG"
