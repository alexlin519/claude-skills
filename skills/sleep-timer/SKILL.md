---
name: sleep-timer
description: Put this Mac to sleep after N minutes/hours and verify it really slept. 定时让 Mac 睡眠，并查系统日志确认真的睡了。触发 / triggers："X 小时后睡眠" "X 分钟后睡" "定时睡眠" "sleep in 2 hours" "sleep-timer"，以及取消、改时间、问能不能睡着。
---

# sleep-timer ｜ 定时让 Mac 自己睡

```bash
T=$(( $(date +%s) + 秒数 ))
nohup bash ~/.claude/skills/sleep-timer/night_sleep.sh "$T" 45 >/dev/null 2>&1 &
disown
```

第二个参数是看门狗分钟数。要在 Claude Code 沙盒外跑。macOS 没有 `setsid`，用 `nohup` + `disown`。

## 先体检，再说「已安排」

```bash
pmset -g | grep -iE "SleepDisabled|^ sleep"
pmset -g assertions | grep "pid " | grep -iE "PreventUserIdle|PreventSystem"
pmset -g sched
pgrep -fl night_sleep.sh
```

| `SleepDisabled` | 结论 |
|---|---|
| 0 | 能睡。`PreventUserIdleSystemSleep` 只挡「闲置自动睡」，`pmset sleepnow` 压得过 |
| 1 | 不能保证。这是系统级硬开关，改它要 sudo，通常是某个保持唤醒的工具设的。告诉用户先把那个工具关掉 |

- 已经挂着一个定时，先取消旧的再排新的。
- 脚本到点会结束当前用户的 `caffeinate`。有长任务靠它撑着的话，先跟用户说。

## 为什么不用 `pmset schedule sleep`

它遇到「用户正在活动」会自动推迟，而蓝牙鼠标之类的设备会一直产生活动信号。`pmset sleepnow` 不看用户活动，也不要 sudo。

## 取消、改时间

```bash
touch ~/.claude/night_sleep.cancel   # 到点那一刻检查；脚本启动时会清掉旧的取消文件
pkill -f night_sleep.sh              # 立刻撤掉
```

改时间 = 撤掉旧的，重新排一个。

## 事后问「昨晚睡了没」

看 `~/.claude/night_sleep.log` 和 `pmset -g log | grep "Entering Sleep"`，以后者为准。日志里的 DarkWake 是维护唤醒，不等于醒了。
