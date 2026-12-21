#!/usr/bin/env python3
"""把 readthrough.md + 译好的中文，装成「英文原版」和「双语」两份成品。

为什么要有这一步：两份成品里的英文必须逐字一致。手抄一遍英文再往里加中文，迟早抄错；
这里英文只有一个来源（polish.py 的 readthrough.md），改了订正重跑一遍就两份同步。
翻译本身仍然要逐段写，脚本不碰。

用法:
  python3 assemble.py <工作目录> [--splits=splits.txt]
      只列出分段（编号 + 说话人 + 词数 + 开头）——写中文之前先看这个对号

  python3 assemble.py <工作目录> --zh=zh.md --out=<目录> --title="Weekly sync" \
      --head-en=head_en.md --head-bi=head_bi.md [--splits=splits.txt]

  splits.txt  每行一个句首；在这句前面另起一段（同一个人的长独白用，只加分段不动字）。
              每个句首必须在全文里唯一。
  zh.md       每段中文前面单独一行「#段号」，段号就是上面列出来的编号。
  head-*.md   两份成品各自的开头（标题、日期、删了什么、说话人怎么定的）。
"""
import os
import re
import sys


def blocks(workdir, splits):
    body = open(os.path.join(workdir, "readthrough.md")).read().split("\n---\n", 1)[1]
    for s in splits:
        assert body.count(s) == 1, f"分段句首不唯一或不存在: {s!r} ×{body.count(s)}"
    out = []
    for para in [p.strip() for p in body.split("\n\n") if p.strip()]:
        m = re.match(r"\*\*(.+?)\*\*：(.*)$", para, re.S)
        spk, text = m.group(1), m.group(2)
        cuts = sorted(text.index(s) for s in splits if s in text)
        prev = 0
        for c in cuts:
            if c > 0:
                out.append((spk, text[prev:c].strip()))
                prev = c
        out.append((spk, text[prev:].strip()))
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a.split("=")[0]: a.split("=", 1)[-1] for a in sys.argv[1:] if a.startswith("--")}
    workdir = args[0]
    splits = []
    if flags.get("--splits"):
        splits = [l.rstrip("\n") for l in open(flags["--splits"]) if l.strip()]
    bl = blocks(workdir, splits)

    if "--zh" not in flags:
        for i, (spk, text) in enumerate(bl, 1):
            print(f"{i:3d} {spk:5s} {len(text.split()):4d}w  {text[:70]}")
        return

    zh = {}
    for chunk in re.split(r"\n(?=#\d+\n)", open(flags["--zh"]).read().strip()):
        n, text = chunk.split("\n", 1)
        zh[int(n[1:])] = text.strip()
    missing = [i for i in range(1, len(bl) + 1) if i not in zh]
    extra = [i for i in zh if i > len(bl)]
    assert not missing and not extra, f"中文缺段 {missing} / 多段 {extra}（英文共 {len(bl)} 段）"
    # ⟨⟩ 订正记号两边要对得上——对不上多半是中文错位了一段
    off = [i for i, (_, t) in enumerate(bl, 1) if t.count("⟨") != zh[i].count("⟨")]
    if off:
        print(f"⚠️ 这些段中英两边的 ⟨⟩ 个数不一样，看看是不是错位: {off}")

    title, out = flags["--title"], flags["--out"]
    en = open(flags["--head-en"]).read().rstrip() + "\n\n---\n\n" + \
        "\n\n".join(f"**{s}**：{t}" for s, t in bl) + "\n"
    bi = open(flags["--head-bi"]).read().rstrip() + "\n\n---\n\n" + \
        "\n\n".join(f"**{s}**：{t}\n\n〔中〕{zh[i]}" for i, (s, t) in enumerate(bl, 1)) + "\n"
    open(os.path.join(out, f"{title} · 转写 (英文原版).md"), "w").write(en)
    open(os.path.join(out, f"{title} · 转写 (双语).md"), "w").write(bi)
    print(f"{len(bl)} 段 → {out}")


if __name__ == "__main__":
    main()
