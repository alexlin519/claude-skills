---
name: skill-usage
description: Analyze Claude Code token usage by skill and separate cache reads, writes and subagents. Use for local usage audits or finding unexpectedly large turns. 按技能统计用量、查看缓存和子任务。
---

# Skill usage

Run `usage.py` from this folder with Python 3.9+. It only reads the selected directory.

- Try the synthetic sample with `python3 usage.py --demo`.
- For an explicit request to analyze the user's Claude Code history, run `python3 usage.py --root "$HOME/.claude/projects" --days 30`. Respect a narrower scope or different time range. Omit `--days` for all dates. Add `--json` for structured results.
- Never paste logs into chat. Report aggregate counters and mention skipped records or unreadable files. Skill names can also be sensitive. Remove them before sharing externally.
- Explain the largest input or cache consumer and suggest one specific check. Keep billing and token counts separate.

## How to read the results

A slash command or Skill tool call sets the label until the next user text turn in the same file and session. Tool results alone keep the label. Subagents get a separate bucket. The newest usage record per message ID wins, with the last one winning a tie.

These are approximate associations. Custom commands may appear as skills. Totals include input, cache creation, cache reads and output, which can have different prices. This tool does not estimate cost or count installations.
