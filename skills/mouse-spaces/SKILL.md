---
name: mouse-spaces
description: Switch macOS Spaces and open Notification Center with an ordinary mouse (hold middle button and flick, scroll at the top edge, or a side button). 用普通鼠标切 macOS 桌面、弹通知中心。触发 / triggers："鼠标切桌面" "中键不灵" "方向反了" "太灵敏" "侧键弹通知中心" "mouse-spaces"，或要调手感、换键、卸载。
disable-model-invocation: true
---

# mouse-spaces ｜ 触控板手势的鼠标版

| 动作 | 效果 |
|---|---|
| 按住中键左右甩 | 切到旁边的桌面 |
| 鼠标顶到屏幕最上沿，拨滚轮 | 切到旁边的桌面 |
| `buttons` 里绑的键按一下 | `left` / `right` / `notify` |

中键没甩够距离就松手，会原样补发成一次普通中键点击。

## 安装

需要 Xcode Command Line Tools。以下都在沙盒外跑。

```bash
bash ~/.claude/skills/mouse-spaces/mouse-spaces.sh install
```

会编译出 `~/Applications/MouseSpaces.app` 并设成登录自启。弹出授权窗口后：

1. 点「打开系统设置」。
2. 在「隐私与安全性 › 辅助功能」里打开「鼠标切桌面」。
3. 跑 `mouse-spaces.sh status`，日志里出现「就绪」就好了。

切桌面靠系统快捷键 ⌃← / ⌃→，要在「系统设置 › 键盘 › 键盘快捷键 › 调度中心」里开着。

## 调手感：只改 `mouse-spaces.json`

2 秒内自动生效。**别为了调手感去改 `.swift`**：重新编译后，辅助功能授权会失效，要重新勾一次。

| 键 | 含义 |
|---|---|
| `middleDrag` / `edgeScroll` | 开关两种手势 |
| `dragDistance` | 甩多远才算，越小越灵敏 |
| `invertDrag` / `invertScroll` | 方向反过来 |
| `buttons` | 例如 `{"3": "notify"}`；3、4 通常是侧键 |
| `exclude` | 在这些 app（bundle id）里不抢鼠标键 |

## 不灵了

1. `mouse-spaces.sh status`：没在跑就重新 `install`。
2. 在跑但没反应：多半是辅助功能授权失效，关掉再打开那个勾。
3. `mouse-spaces.sh selftest`：真切一格再切回来，分清是手势没认出来，还是系统快捷键没开。
4. 侧键触发了两件事：别的 app 也绑了这个键，去那边解绑。

卸载：`mouse-spaces.sh uninstall`。
