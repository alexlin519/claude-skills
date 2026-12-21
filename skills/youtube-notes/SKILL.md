---
name: youtube-notes
description: Turn a YouTube link into a Markdown note with a structured summary and clickable timestamped highlights. 给一个 YouTube 链接，抓带时间戳的字幕，写成「摘要 + 精彩片段」笔记，每个片段可点击跳转。触发 / triggers：YouTube 链接 + "总结" "存成笔记" "summarize this video" "youtube-notes"。
---

# youtube-notes ｜ YouTube → 可跳转的笔记

## 装一次

```bash
pip3 install youtube-transcript-api yt-dlp
```

## 步骤

1. 抓字幕（要联网，沙盒外跑）：
   ```bash
   python3 ~/.claude/skills/youtube-notes/fetch_youtube.py "<链接>" "$TMPDIR"
   ```
   打印一行 JSON（标题、作者、字幕来源、文件路径）。文件里每行是 `[秒数s] 文字`。
2. `source` 是 `none` = 没有字幕。先问用户要不要下载音频用本地 whisper 转，别直接开跑。
3. **通读整份字幕**再动笔。长视频分段读，不能只读开头。
4. 按下面的模板写成 Markdown，存到用户说的位置；没说就问一次。

## 笔记模板

```markdown
---
source: https://youtu.be/<id>
author: <频道>
---

# <标题>

## 一句话
<这个视频到底说了什么>

## 摘要
- <按论点组织，不按时间流水账>

## 精彩片段
- [12:34](https://youtu.be/<id>?t=754) **<这段的要点>** ——「<原话>」
```

## 规矩

- 精彩片段 5–10 条，挑有信息量、反常识或有具体数字的，在全片里分布开。
- 时间戳取字幕里那一行的秒数，不估。引文照抄字幕，自动字幕明显听错的字可以改，改了用 `⟨ ⟩` 标出。
- 视频里没说的不写进摘要；自己的判断另起一行标明。
- 需要代理就设 `YT_PROXY`。
