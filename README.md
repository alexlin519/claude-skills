# claude-skills

Eight [Claude Code](https://claude.com/claude-code) skills I built for my own Mac and use for real work. Each one pairs a short `SKILL.md` (when to act, what to ask, what never to do) with a script that does the deterministic part. Everything runs locally; the only network use is installing models and fetching YouTube captions.

我给自己的 Mac 做的八个 Claude Code skill。每个都是「一份说明 + 一个脚本」：判断交给模型，确定的活交给脚本。

| Skill | What it does | 做什么 | Stack |
|---|---|---|---|
| [meeting-transcript](skills/meeting-transcript) | Recording → speaker-labelled transcript, with hallucination filtering, gap detection and a bilingual edition | 录音转带说话人的文字稿和双语版 | Python, mlx-whisper, sherpa-onnx |
| [obsidian-vault-index](skills/obsidian-vault-index) | Semantic search over an Obsidian vault, filing suggestions, and a check that quoted sentences really exist | Obsidian 语义检索、归档建议、引文核验 | Python, sentence-transformers |
| [mouse-spaces](skills/mouse-spaces) | Trackpad gestures for an ordinary mouse: switch Spaces, open Notification Center | 普通鼠标切桌面、弹通知中心 | Swift, CGEventTap, Accessibility API |
| [podcast-transcriber](skills/podcast-transcriber) | Transcribes episodes downloaded in Apple Podcasts | 苹果播客转全文 | Python, whisper.cpp, SQLite |
| [youtube-notes](skills/youtube-notes) | YouTube link → summary note with clickable timestamps | YouTube 转可跳转笔记 | Python, yt-dlp |
| [session-handoff](skills/session-handoff) | Wraps up a long Claude Code session, or recovers what was said in an old one without resuming it | 会话收尾、接旧对话 | Python |
| [mac-cleanup](skills/mac-cleanup) | Read-only disk scan first; only what you pick goes to the Trash | 先量后删，一律进废纸篓 | Bash |
| [sleep-timer](skills/sleep-timer) | Sleeps the Mac after N minutes and checks the system log to confirm it did | 定时睡眠并核实 | Bash, pmset |

## Install

```bash
git clone https://github.com/alexlin519/claude-skills.git
mkdir -p ~/.claude/skills
cp -R claude-skills/skills/<name> ~/.claude/skills/
```

Then ask Claude Code in plain words, or type `/<name>`. Extra dependencies are listed in each `SKILL.md`. Skill instructions are written in Chinese with English triggers; Claude follows them in either language.

macOS only, except `obsidian-vault-index`, `youtube-notes` and `session-handoff`, which are plain Python. `meeting-transcript` needs Apple Silicon.
