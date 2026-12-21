#!/usr/bin/env python3
"""把 raw.json + speakers.json 拼成「清理版」和「通读版」的底稿。

⚠️ 这一步只做**机械活**：贴说话人、套已知误听词典、合并同一个人的连续发言。
判断活（哪个 S 是谁、词典没覆盖的误听、要不要删某句应答）**仍然要通读一遍再改**。
脚本先把体力活做掉，剩下的交给 Claude 或人来改。

用法:
  python3 polish.py <out_dir> --title="Weekly sync" --map=S0=A,S1=S \
      [--fixes=fixes.tsv] [--source=原文件名.m4a]

产出 (out_dir 下):
  cleaned.md      清理版底稿（带时间戳、带说话人、误听词用 ⟨⟩ 标出）
  readthrough.md  通读版底稿（无时间戳、同一人的话并成整段）
  dropped.txt     通读版里被删掉的纯应答，逐条列出（要写进通读版开头交代）

fixes.tsv 每行：  听成<TAB>实际        （大小写不敏感，整词匹配）
不给就不替换。样例见 examples/fixes.tsv。
"""
import json
import os
import re
import sys

# 误听词典默认是空的：听错什么取决于录音在聊什么。自己的词写进 fixes.tsv，用 --fixes 传。
# 只放几乎不会误伤的；有歧义的（同一个词有时是听错、有时是真的）留到通读时改。
DEFAULT_FIXES = []

BACKCHANNEL = re.compile(
    r"^(yeah|yes|yep|ok|okay|sure|right|mm-?hmm|uh-?huh|i see|exactly|"
    r"嗯|对|是的|对啊|好|好的)[\s.,!?。，！？]*$", re.I)


def hms(t):
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}"


def load_fixes(path):
    if not path:
        return DEFAULT_FIXES
    out = []
    for line in open(path):
        if line.strip() and "\t" in line:
            a, b = line.rstrip("\n").split("\t", 1)
            out.append((rf"\b{re.escape(a)}\b", f"⟨{b}⟩"))
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a.split("=")[0]: a.split("=", 1)[-1] for a in sys.argv[1:] if a.startswith("--")}
    out_dir = args[0]
    title = flags.get("--title", os.path.basename(out_dir))
    source = flags.get("--source", "")
    spk_map = dict(p.split("=") for p in flags.get("--map", "").split(",") if "=" in p)
    fixes = load_fixes(flags.get("--fixes"))

    raw = json.load(open(os.path.join(out_dir, "raw.json")))
    turns = json.load(open(os.path.join(out_dir, "speakers.json")))
    total = raw["total"]

    # 通读一遍之后的人工修正，每行：时间戳 \t 说话人(留空=不改) \t 改后的整句(留空=不改)
    # 声纹分离改不掉的两类错都靠它兜：①归属判错 ②whisper 把两个人的话并进了一句
    # 落盘成文件而不是直接改 md，是为了重跑 polish.py 时修正不丢。
    overrides = {}
    ov_path = flags.get("--overrides")
    if ov_path and os.path.exists(ov_path):
        for line in open(ov_path):
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            ts = parts[0].strip()
            # 同一个时间戳写多行 = 把这一句拆成多句（whisper 把两个人的话并进一句时用）
            overrides.setdefault(ts, []).append(
                (parts[1].strip() if len(parts) > 1 else "",
                 parts[2] if len(parts) > 2 else ""))

    rows, applied, hand_dropped, seen = [], {}, [], {}
    for seg in raw["segments"]:
        # 两句落在同一秒时，第二句的键是「00:05:09#2」，否则一条修正会同时打中两句
        key = hms(seg["start"])
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            key = f"{key}#{seen[key]}"
        ov = {}
        for t in turns:
            o = min(seg["end"], t["end"]) - max(seg["start"], t["start"])
            if o > 0:
                ov[t["speaker"]] = ov.get(t["speaker"], 0) + o
        dur = max(0.01, seg["end"] - seg["start"])
        if ov:
            spk = max(ov, key=ov.get)
            second = sorted(ov.values())[-2] if len(ov) > 1 else 0
            unsure = ov[spk] / dur < 0.5 or second > 0.4 * ov[spk]
        else:
            spk, unsure = (rows[-1]["spk"] if rows else "?"), True

        text = seg["text"]
        for pat, rep in fixes:
            new = re.sub(pat, rep, text, flags=re.I)
            if new != text:
                applied[pat] = applied.get(pat, 0) + 1
                text = new
        spk = spk_map.get(spk, spk)
        ovs = overrides.get(key, [("", "")])
        ov_spk, ov_text = ovs[0]
        if ov_spk:
            spk, unsure = ov_spk, False      # 人工定了就不再打问号
        if ov_text:
            text = ov_text
        if ov_text == "DROP":                # 漏网的幻听，人工点名删掉
            hand_dropped.append((hms(seg["start"]), seg["text"]))
            continue
        rows.append({"t": seg["start"], "end": seg["end"],
                     "spk": spk, "unsure": unsure, "text": text})
        for more_spk, more_text in ovs[1:]:  # 拆出来的后半句，说话人留空 = 跟前半句同一个人
            if more_text:
                rows.append({"t": seg["start"], "end": seg["end"],
                             "spk": more_spk or rows[-1]["spk"], "unsure": False,
                             "text": more_text})

    # ---- 清理版：每句都在、顺序不动，换人空一行 ----
    out, prev = [], None
    for r in rows:
        if r["spk"] != prev:
            out.append("")
            out.append(f"[{hms(r['t'])}] **{r['spk']}{'(?)' if r['unsure'] else ''}：**{r['text']}")
        else:
            out.append(f"[{hms(r['t'])}] {'(?)' if r['unsure'] else ''}{r['text']}")
        prev = r["spk"]

    # 文末自动列出所有订正过的词：⟨⟩ 标在正文里是「这里动过手」，
    # 表格是让读的人能一眼扫完、不用在 400 行里找。
    marks = {}
    for r in rows:
        for m in re.finditer(r"⟨([^⟩]+)⟩", r["text"]):
            marks.setdefault(m.group(1), []).append(hms(r["t"]))
    table = ""
    if marks:
        table = ("\n\n---\n\n## 订正过的词（正文里用 ⟨⟩ 标着）\n\n"
                 "| 订正成 | 出现在 |\n|---|---|\n")
        for k, v in sorted(marks.items(), key=lambda x: x[1][0]):
            shown = "、".join(v[:6]) + (f" 等 {len(v)} 处" if len(v) > 6 else "")
            table += f"| {k} | {shown} |\n"
        table += "\n`⟨?⟩` = 实在听不出、也猜不了的地方，没有硬填。\n"

    head = (f"# {title} — 清理版（带说话人）\n\n"
            f"来源：`{source}` · {hms(total)} · whisper-large-v3-turbo + "
            f"sherpa-onnx 声纹分离 · {len(rows)} 句\n\n"
            f"`⟨…⟩` = 按上下文订正的误听词；`(?)` = 说话人归属不确定（两人抢同一句）\n\n"
            f"原始转写的每一句都在，顺序不动，不合并、不摘要、不删减"
            + (f"；只人工删掉 {len(hand_dropped)} 句机器产生的垃圾（幻听或重复解码，"
               + "、".join(f"{t} {x!r}" for t, x in hand_dropped) + "）。\n\n---\n"
               if hand_dropped else "。\n\n---\n"))
    open(os.path.join(out_dir, "cleaned.md"), "w").write(head + "\n".join(out) + "\n" + table)

    # ---- 通读版：并段 + 删掉夹在对方整段话里的纯应答 ----
    dropped = []
    keep = []
    for i, r in enumerate(rows):
        lone = (BACKCHANNEL.match(r["text"].strip())
                and i > 0 and i < len(rows) - 1
                and rows[i - 1]["spk"] != r["spk"] and rows[i + 1]["spk"] != r["spk"])
        (dropped if lone else keep).append(r)

    paras, cur, prev = [], [], None
    for r in keep:
        if r["spk"] != prev and cur:
            paras.append((prev, " ".join(cur)))
            cur = []
        cur.append(r["text"])
        prev = r["spk"]
    if cur:
        paras.append((prev, " ".join(cur)))

    body = "\n\n".join(f"**{s}**：{t}" for s, t in paras)

    # 删了什么必须在开头交代清楚，而且**少的时候直接列出来**——
    # 通读版是会单独拿出去看的一份文件，让它去引用同目录的 dropped.txt 等于没交代。
    if 0 < len(dropped) <= 10:
        items = "、".join(f"{hms(r['t'])} {r['spk']} 「{r['text'].strip()}」" for r in dropped)
        dropped_note = "：" + items + "。\n"
    elif dropped:
        dropped_note = "；逐条列在同目录 dropped.txt 里。\n"
    else:
        dropped_note = "。\n"

    head2 = (f"# {title} — 通读版\n\n"
             f"{hms(total)} · 从逐句转写整理：去掉时间戳，同一个人连着说的话并成整段。\n\n"
             f"删掉的只有 {len(dropped)} 处，全是夹在对方整段话中间的纯应答"
             f"（「Yeah」「Okay」之类，整轮就这么一句）" + dropped_note +
             f"除此之外一个字没删没改——口语、重复、说半句、语法不通全部照原样留着。\n\n"
             f"`⟨…⟩` 是按上下文订正的误听词。带时间戳的两份在同目录。\n\n---\n\n")
    open(os.path.join(out_dir, "readthrough.md"), "w").write(head2 + body + "\n")

    with open(os.path.join(out_dir, "dropped.txt"), "w") as f:
        for r in dropped:
            f.write(f"[{hms(r['t'])}] {r['spk']}: {r['text']}\n")

    print(f"清理版 {len(rows)} 句 · 通读版 {len(paras)} 段 · 删掉纯应答 {len(dropped)} 处")
    print("词典命中:", {p: n for p, n in applied.items()})


if __name__ == "__main__":
    main()
