#!/usr/bin/env python3
"""从本机对话记录里捞出一场旧会话的「说过的话」，不带工具输出。只读。

  old_session.py find 关键词        找是哪一场（搜标题和用户说过的话），列编号、日期、大小
  old_session.py show <id 前几位>   打印那场：最近一次压缩的摘要 + 最后几轮用户的话和 Claude 的最后回复
     --max 24000                    最多打印多少字，超了从旧的开始丢
     --all                          不只摘要之后，整场都要
"""
import glob, json, os, re, sys
from datetime import datetime

ROOT = os.path.expanduser("~/.claude/projects")
NOISE = re.compile(r"<(system-reminder|local-command-\w+|task-notification)\b.*?</\1>", re.S)
BOILER = re.compile(r"^This session is being continued.*?\n|\nIf you need specific details from before compaction.*", re.S)
KEEP = 6  # 压缩时原样保留的几轮排在摘要前面，所以最后几轮总是带上
TAGS = re.compile(r"</?(command-name|command-message|command-args|pasted_content)[^>]*>")


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def clean(s):
    return TAGS.sub(" ", NOISE.sub("", s)).strip()


def load(path):
    """返回 (标题, 轮次, 摘要)。轮次 = [时间, 他说的, 我最后回的]；摘要 = (在第几轮之前, 文本)。"""
    title, turns, summary = None, [], None
    for line in open(path, encoding="utf-8", errors="ignore"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "custom-title":
            title = d.get("customTitle")
        if d.get("isSidechain") or d.get("type") not in ("user", "assistant"):
            continue
        body = text_of((d.get("message") or {}).get("content"))
        if d["type"] == "user":
            if d.get("isCompactSummary"):
                summary = (len(turns), BOILER.sub("", clean(body)).strip())
                continue
            body = clean(body)
            if body and not d.get("isMeta"):
                turns.append([d.get("timestamp", ""), body, ""])
        elif body.strip() and turns:
            turns[-1][2] = body.strip()
    return title, turns, summary


def day(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%m-%d %H:%M") if ts else "?"


def files():
    return sorted(glob.glob(os.path.join(ROOT, "*", "*.jsonl")), key=os.path.getmtime, reverse=True)


def find(word):
    n = 0
    for p in files():
        if word not in open(p, encoding="utf-8", errors="ignore").read():
            continue
        title, turns, _ = load(p)
        hits = [t for t in turns if word in t[1]]
        if not turns or not (hits or word in (title or "")):
            continue
        said = re.sub(r"\s+", " ", (hits or turns)[-1][1])[:70]
        print("%s | 最后 %s | %d 轮 | %s | %s" % (os.path.basename(p)[:8], day(turns[-1][0]), len(turns), title or "没起名", said))
        n += 1
        if n == 10:
            break
    if not n:
        print("没找到含「%s」的会话" % word)


def show(sid, limit, everything):
    hit = [p for p in files() if os.path.basename(p).startswith(sid)]
    if len(hit) != 1:
        sys.exit("编号 %s 对上 %d 场，给长一点的编号" % (sid, len(hit)))
    title, turns, summary = load(hit[0])
    start = max(0, min(summary[0], len(turns) - KEEP)) if summary and not everything else 0
    print("# %s | %s | 共 %d 轮\n全文在 %s" % (title or "没起名", os.path.basename(hit[0])[:8], len(turns), hit[0]))
    if summary and not everything:
        half = limit // 2
        print("\n## 最近一次压缩的摘要\n" + summary[1][:half])
        if len(summary[1]) > half:
            print("（摘要还有 %d 字没打印，要就加大 --max）" % (len(summary[1]) - half))
        limit -= min(len(summary[1]), half)
    out, used = [], 0
    for ts, said, reply in reversed(turns[start:]):
        block = "\n## %s\n用户：%s\nClaude：%s" % (day(ts), said[:1200], reply[:2000] or "（没有文字回复）")
        if used + len(block) > limit:
            break
        out.append(block)
        used += len(block)
    left = len(turns) - start - len(out)
    if left:
        print("\n（更早的 %d 轮没打印，要就加大 --max）" % left)
    print("\n".join(reversed(out)))


def main():
    a = sys.argv[1:]
    if len(a) < 2 or a[0] not in ("find", "show"):
        sys.exit(__doc__)
    if a[0] == "find":
        find(a[1])
    else:
        show(a[1], int(a[a.index("--max") + 1]) if "--max" in a else 24000, "--all" in a)


if __name__ == "__main__":
    main()
