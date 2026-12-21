---
name: session-handoff
description: Wrap up a long Claude Code session before /compact or /clear, or pull the conversation out of an old session without resuming it. 收尾：判断该压缩、清空还是接着聊，先落盘再给写好的 /compact；也能从几天前的会话里只捞「说过的话」接着做。触发 / triggers："收尾" "准备 compact" "接上几天前那个对话" "wrap up" "pick up that old session"。
---

# session-handoff ｜ 收尾、接旧对话

`/compact` 和 `/clear` 只有用户能打。Claude 负责判断，并把要粘贴的那一行写好。

## 收尾

1. **一句话判断**，三选一，带理由：
   - 下一件事跟这件无关 → `/clear` 或新开对话
   - 还要接着做，细节用得上 → `/compact`
   - 正做到一半，或后台任务没回来 → 先别压，说清做到哪一步再压
2. **先存再压**：没写进文件的结论、决定、路径，列出来并落盘。已经在文件里的只报路径。
3. **给 2–3 条写好的 `/compact`**，各放一个代码块，标出推荐哪条。差别在「留什么」：只留结论和下一步／连同否掉的方案和原因／只留某个主题。每条都写明在做什么、已定的决定、没做完的、相关文件路径。

## 接旧对话

恢复一场很大的旧会话，等于把所有工具输出重新付一遍钱。这里只捞说过的话：

```bash
S=~/.claude/skills/session-handoff/old_session.py
python3 $S find 关键词          # 是哪一场：编号、日期、大小
python3 $S show <id 前几位>     # 最近一次压缩的摘要 + 之后双方说过的话
python3 $S show <id> --all --max 24000
```

捞出来后，先用三五句话说清上次停在哪、下一步是什么，跟用户对上再动手。旧会话里提到的文件可能已经变了，用之前重新看一眼。

脚本只读 `~/.claude/projects/` 里的本机记录。
