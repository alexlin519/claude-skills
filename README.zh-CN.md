# Claude Code 的十个实用技能

[单独下载](https://github.com/alexlin519/claude-skills/releases/latest) · [English](README.md) · [MIT](LICENSE)

我把日常反复做的检查写进脚本。比如 AI 觉得两篇笔记有关联，可以提议引用哪句话，脚本会去另一份文件里核对原句。

## 先试一下用量统计

[下载 skill-usage.zip](https://github.com/alexlin519/claude-skills/releases/latest/download/skill-usage.zip)，解压后，在能看到 `skill-usage` 文件夹的目录运行下面的命令。只需要 Python 3.9 以上。

```sh
python3 skill-usage/usage.py --demo
```

演示只读自带的模拟数据。你会看到 4 次请求、共 3,260 个 token。重复记录按消息编号去重，缓存读写和子任务单列。技能归属根据对话中的指令推断，不能直接当作账单。

## 按需选择

克隆仓库后，运行 `python3 tour.py` 就能在本机体验[七个模拟示例](GUIDE.md)。其中包括检查 AI 编造的引文、找出断链、纠正转写术语。无需联网或上传个人资料。

| 使用说明 | 用途 | 依赖 | 下载 |
|---|---|---|---|
| [skill-usage](skills/skill-usage/SKILL.md) | 统计每个技能的输入、输出、缓存和子任务 | Python 3.9+ | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/skill-usage.zip) |
| [skill-check](skills/skill-check/SKILL.md) | 发布前查断链、私人路径和命名 | Python 3.9+ | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/skill-check.zip) |
| [session-handoff](skills/session-handoff/SKILL.md) | 从本地对话中找回上次的决定 | Python, Claude Code logs | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/session-handoff.zip) |
| [obsidian-vault-index](skills/obsidian-vault-index/SKILL.md) | 检索关联笔记，核对引文是否有出处 | Python, optional embeddings | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/obsidian-vault-index.zip) |
| [meeting-transcript](skills/meeting-transcript/SKILL.md) | 区分发言人，标出漏听段落，可拼装双语稿 | Apple Silicon, MLX, sherpa-onnx | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/meeting-transcript.zip) |
| [podcast-transcriber](skills/podcast-transcriber/SKILL.md) | 转写苹果播客里已下载的单集 | macOS, whisper.cpp | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/podcast-transcriber.zip) |
| [youtube-notes](skills/youtube-notes/SKILL.md) | 用视频字幕生成可跳转的笔记 | Python, YouTube access | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/youtube-notes.zip) |
| [mouse-spaces](skills/mouse-spaces/SKILL.md) | 普通鼠标中键切桌面 | macOS, Swift, Accessibility | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/mouse-spaces.zip) |
| [mac-cleanup](skills/mac-cleanup/SKILL.md) | 先统计磁盘占用，只把指定文件移到废纸篓 | macOS, Bash | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/mac-cleanup.zip) |
| [sleep-timer](skills/sleep-timer/SKILL.md) | 定时休眠，从日志核对是否睡着 | macOS, pmset | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/sleep-timer.zip) |

跨 Claude Code 和 Codex 交接时，可以用 [Agent Handoff](https://github.com/alexlin519/agent-handoff) 保存带版本号的进度。上表里的 session-handoff 负责从 Claude Code 本地记录里找回对话。

## 安装一个技能

检查源码后，把解压出来的技能文件夹放到 `~/.claude/skills/` 下。已有同名文件夹时别覆盖。也可以克隆仓库，运行下面的安装器。

```sh
git clone https://github.com/alexlin519/claude-skills.git
cd claude-skills
python3 kit.py install skill-usage
```

安装器只复制清单中的文件，不会覆盖已有目录。按单项说明装好依赖，启动 Claude Code，输入 `/skill-usage`，比如“统计最近七天的用量，只给汇总”。

两个诊断脚本本身不联网。通过 AI 客户端运行时，输出可能发给模型。转录和语义搜索可能下载模型，YouTube 笔记需要访问网站。鼠标手势、清理和休眠需要手动调用，执行前请核对登录项、文件范围和休眠时间。反馈问题时请用模拟数据。
