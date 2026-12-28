---
name: mac-cleanup
description: Find what is eating disk space on a Mac (read-only scan first), then move only what the user picks to the Trash. 电脑清理：先只读量一遍出总表，再逐项问，一律进废纸篓。触发 / triggers："电脑清理" "磁盘满了" "空间不够" "什么占了这么多地方" "free up disk space"。
disable-model-invocation: true
---

# mac-cleanup ｜ 电脑清理

## 铁律

- **先量后删**。没出总表之前不删任何东西。
- **一律进废纸篓**，用 `trash.sh`，不用 `rm`。清空废纸篓由用户自己来。
- **没选 = 不动**。用户没明确点到的，当作保留。
- 聊天记录、照片图库、手机备份**不在访达里删**，去对应的 app 里删，否则会弄坏资料库。
- 系统、`/Library`、快照这些归 macOS 管，不用 sudo 去删。

## 步骤

1. 只读扫描：
   ```bash
   bash ~/.claude/skills/mac-cleanup/scan.sh        # 单个文件门槛默认 1G，可传 500M
   ```
   量家目录（含隐藏文件夹）、各 app 的数据、大文件、疑似重复下载、网页附件文件夹、Claude Code 对话记录。没有「完全磁盘访问」权限时，受保护的文件夹会少算，照实说。
2. 出一张总表：是什么、多大、删了会怎样、建议。按大小排，小于几百 MB 的合并成一行。
3. 逐项问用户删不删。能重新下载或重新生成的排前面；只有一份的单独问，说清删了找不回来。
4. 沙盒外执行：
   ```bash
   bash ~/.claude/skills/mac-cleanup/trash.sh "/绝对/路径/一" "/绝对/路径/二"
   ```
5. 报告放进废纸篓多少，并提醒：清空废纸篓之后空间才真的腾出来。

用户说「这个留着，以后别问」→ 把绝对路径加进 `~/.mac-cleanup/keep.txt`，一行一个。

## 常见大户

| 是什么 | 怎么处理 |
|---|---|
| 浏览器、包管理器、Xcode DerivedData 缓存 | 可以删，会自动重建 |
| `node_modules`、`.venv` | 项目不活跃就可以删，能重装 |
| 本地 AI 模型 | 问还用不用，能重新下载 |
| 微信等聊天 app 的数据 | 在 app 的存储管理里清 |
| iPhone 备份 | 在访达的「管理备份」里删 |
| 安装包 `.dmg` / `.pkg` | 装好了就可以删 |
