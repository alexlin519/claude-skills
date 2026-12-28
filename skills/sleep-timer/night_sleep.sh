#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# night_sleep.sh <target_epoch> [看门狗分钟数=45]
#
# 到点强制让 Mac 睡眠；没睡着就重试，直到系统日志确认真的睡了。
# 用 nohup + disown 脱离终端 / Claude Code 会话独立运行。
#
# 为什么不用 `pmset schedule sleep`：它会因为「用户正在活动」而自动推迟。
#   蓝牙鼠标之类的设备会不断产生 HID 事件，系统以为人还在，到点就悄悄跳过。
#   `pmset sleepnow` 不看用户活动，而且不需要 sudo。
#
# 为什么要重试：sleepnow 发出后不一定立刻生效，睡下去也可能马上又被弄醒。
#
# 什么时候收手：
#   · 系统电源日志里出现了本次尝试之后的 Entering Sleep
#   · 某一轮进程被冻结超过 20 分钟（睡过又被人叫醒）
#   · 看门狗时间到（默认 45 分钟）
#   · 出现取消文件 ~/.claude/night_sleep.cancel
#
# 中途叫停：touch ~/.claude/night_sleep.cancel
# 日志：~/.claude/night_sleep.log
# ─────────────────────────────────────────────────────────────────────────────
TARGET="${1:?用法: night_sleep.sh <target_epoch> [看门狗分钟数]}"
WATCH_MIN="${2:-45}"
[[ "$TARGET" =~ ^[0-9]{1,11}$ && "$WATCH_MIN" =~ ^[1-9][0-9]{0,2}$ ]] || exit 2
umask 077
LOG="$HOME/.claude/night_sleep.log"
CANCEL="$HOME/.claude/night_sleep.cancel"
WAIT=150          # 每次 sleepnow 之后观察多久
LONG_SLEEP=1200   # 睡够这么久才醒 = 判定是人叫醒的

mkdir -p "$HOME/.claude"
log(){ echo "[$(date '+%F %T')] $*" >> "$LOG"; }

rm -f "$CANCEL"
now=$(date +%s); wait_s=$(( TARGET - now ))
log "armed pid=$$ target=$(date -r "$TARGET" '+%F %T') 看门狗=${WATCH_MIN}min in ${wait_s}s"
[ "$wait_s" -gt 0 ] && sleep "$wait_s"

deadline=$(( TARGET + WATCH_MIN * 60 ))
n=0
while [ "$(date +%s)" -lt "$deadline" ]; do
  if [ -f "$CANCEL" ]; then log "发现取消文件，收工"; exit 0; fi
  n=$((n+1))
  log "第 $n 次尝试"
  SD=$(pmset -g | awk '/SleepDisabled/{print $2}')
  log "SleepDisabled=$SD $( [ "$SD" = "1" ] && echo '⚠️ 这是硬拦，pmset sleepnow 多半穿不过去；等它变 0（保持唤醒类工具松手）才睡得着' )"
  pmset -g assertions 2>&1 | grep -E "PreventUserIdleSystemSleep|UserIsActive" | grep "pid " >> "$LOG"
  t0=$(date +%s)
  pmset sleepnow >> "$LOG" 2>&1
  sleep "$WAIT"
  el=$(( $(date +%s) - t0 ))
  slept=$(( el - WAIT ))
  [ "$slept" -lt 0 ] && slept=0
  # 别用「经过多少秒」猜睡没睡着：维护唤醒（DarkWake）期间本进程照常运行，
  # 机器已经睡了，这里看到的却像从没睡过。以系统电源日志为准。
  T0S=$(date -r "$t0" '+%Y-%m-%d %H:%M:%S')
  if pmset -g log 2>/dev/null | grep "Entering Sleep" \
       | awk -v s="$T0S" '{ if ($1" "$2 >= s) found=1 } END { exit !found }'; then
    log "✅ 第 $n 次：系统日志确认已进入睡眠（本次尝试之后有 Entering Sleep）—— 收工"
    exit 0
  fi
  log "第 $n 次：观察 ${WAIT}s 经过 ${el}s，系统日志里没有新的 Entering Sleep → 确实没睡着"
  if [ "$slept" -ge "$LONG_SLEEP" ]; then
    log "（另外：本轮冻结了 $((slept/60)) 分钟，像是睡过又被人叫醒，收工）"; exit 0
  fi
done
log "看门狗 ${WATCH_MIN} 分钟到期，共尝试 $n 次，放弃"
