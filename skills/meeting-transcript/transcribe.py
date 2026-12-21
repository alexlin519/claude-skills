#!/usr/bin/env python3
"""会议录音转写 —— mlx-whisper large-v3-turbo + 静音幻听过滤。

🚨 必须在沙盒外跑（MLX 要 Metal GPU，沙盒里直接崩）。

用法:
  python3 transcribe.py <audio> <out_dir> [--lang=en] [--prompt-file=P] [--force]

产出 (out_dir 下):
  audio.wav   16k 单声道（下游 diarize.py 也用它）
  raw.json    检查点 + 结构化片段（含 no_speech_prob 等质量字段）
  raw.md      带时间戳的逐句原始转写，静音缺口显式标出

## 为什么不切掉静音、只标注它

第一版的做法是先 VAD 切出说话区间、只喂有声部分。实测翻车两次：
  · -45dB 门限在底噪高的录音上一段静音都检不出来（底噪比它高），等于没切；
  · -35dB 能检出静音，但录音里有大段「两个人小声看图」的低音量真话，
    切掉就永久丢了，而且丢得无声无息。
所以改成：**whisper 照样跑全程**（不丢任何真话），静音只用来
**判定某一句是不是幻听**。宁可多留一句可疑的并标出来，不可静默删掉真话。

## 幻听长什么样（都是实测样本）

  · 「Zel Zel Zel Zel …」重复到满屏 —— 开头 50 秒无人说话那段
  · 「Thank you.」每隔正好 30 秒来一句 —— 全落在长静音里
按「重复词块」和「落在静音区间内」两条判掉，比只看 no_speech_prob 稳。
"""
import json
import os
import re
import subprocess
import sys
import time

SR = 16000
SIL_DB = "-35dB"    # 实测这台机器的录音底噪：-45dB 检不出静音，-35dB 才对
SIL_MIN = 2.0       # 短于 2 秒的停顿不算静音
CHUNK_TARGET = 600  # 检查点粒度：尽量每 10 分钟切一刀，且刀口落在静音里
GAP_MARK = 20.0     # 静音超过这么久，在 raw.md 里标一条缺口

# 静音里常见的幻听短语（whisper 拿训练数据里的字幕尾巴填空）
HALLU_PHRASES = re.compile(
    r"^(thank you|thanks for watching|please subscribe|字幕|請不吝|訂閱|"
    r"谢谢观看|谢谢大家|bye|you)[\s.!,。！]*$", re.I)


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def to_wav(src, wav):
    if not os.path.exists(wav):
        r = sh(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", src,
                "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", wav])
        if r.returncode:
            sys.exit("ffmpeg 转 wav 失败: " + r.stderr[-500:])
    return wav


def duration(path):
    r = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=nk=1:nw=1", path])
    return float(r.stdout.strip())


def silences(wav, total):
    """返回 [(start, end)] 静音区间。只用于标记幻听，不用于切掉音频。"""
    r = sh(["ffmpeg", "-nostdin", "-i", wav, "-af",
            f"silencedetect=noise={SIL_DB}:d={SIL_MIN}", "-f", "null", "-"])
    out, cur = [], None
    for m in re.finditer(r"silence_(start|end): (-?[\d.]+)", r.stderr):
        if m.group(1) == "start":
            cur = max(0.0, float(m.group(2)))
        elif cur is not None:
            out.append((cur, float(m.group(2))))
            cur = None
    if cur is not None:
        out.append((cur, total))
    return out


def trim_edges(cs, ce, sils):
    """把一块的**两头**的静音削掉（中间的静音一秒都不动）。

    🚨 这一步是必须的，不是优化。录音开头如果有几十秒静音，whisper 会在这个窗口里
    先吐一大段乱码（「olildildild…」），**然后把紧跟其后的开场白整段吞掉**——
    幻听不只是多出垃圾，它会把后面的真话一起带走。
    削掉头尾的静音，这段就正常出来了。

    只削两头是因为**中间的静音里有真话**：压低声音说的话会被 -35dB 判成静音，
    按静音切岛会把它删掉。
    """
    for s, e in sils:
        if s <= cs < e:
            cs = max(cs, e - 0.5)
        if s < ce <= e:
            ce = min(ce, s + 0.5)
    return cs, ce


def cut_points(sils, total):
    """每 ~10 分钟切一刀做检查点，刀口挑在静音正中间，避免切断一句话。"""
    pts, target = [0.0], CHUNK_TARGET
    while target < total - 60:
        cands = [(s + e) / 2 for s, e in sils if abs((s + e) / 2 - target) < 120]
        pts.append(min(cands, key=lambda c: abs(c - target)) if cands else target)
        target = pts[-1] + CHUNK_TARGET
    pts.append(total)
    return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]


TOKEN_RUN = re.compile(r"\b(\w+)\b(?:\W+\1\b){5,}", re.I)  # 同一个词连着 6 次以上
CHAR_RUN = re.compile(r"(\S)\1{7,}")                        # 同一个字连着 8 次以上
# 没有分隔符的重复：「ildildildild…」「木木木」这类。前两条都抓不到它，
# 因为既没有空格分词、单字符也没连着重复。2-8 字的片段连着 4 次以上就算。
GRAM_RUN = re.compile(r"(.{2,8}?)\1{3,}")


def in_silence(seg, sils):
    """这一句有多大比例落在静音区间里。"""
    dur = max(0.01, seg["end"] - seg["start"])
    cov = sum(max(0.0, min(seg["end"], e) - max(seg["start"], s)) for s, e in sils)
    return cov / dur


def judge(seg, sils):
    """返回 None = 留下；返回字符串 = 判为幻听，字符串是理由。"""
    t = seg["text"].strip()
    if not t:
        return "空"
    if TOKEN_RUN.search(t) or CHAR_RUN.search(t) or GRAM_RUN.search(t):
        return "重复词块"
    sil_frac = in_silence(seg, sils)
    if sil_frac > 0.8 and HALLU_PHRASES.match(t):
        return f"静音里的套话({sil_frac:.0%})"
    if sil_frac > 0.9 and seg.get("nsp", 0) > 0.35:
        return f"静音里且 no_speech={seg['nsp']:.2f}"
    if seg.get("cr", 0) > 2.6 and seg.get("alp", 0) < -0.8:
        return "压缩比异常"
    return None


ISOLATION = 15.0   # 前后这么久都没有别的话，才算「孤零零冒出来的」


def final_pass(segs, sils):
    """全局再过一遍：judge() 只看单句，这里补上「看邻居」的那一类。

    静音里的短句要不要当幻听，**光看它自己判不出来**：
      · 100% 落在静音里，但前后几秒都有话 —— 多半是说话人压低声音接着说，不能删；
      · 同样 100% 落在静音里，前后两分钟一句话都没有 —— 凭空冒出来的，是幻听。
    两者唯一的区别是**孤不孤立**，所以这一判必须等全文都转完了才能做。
    """
    verdict = [judge(s, sils) for s in segs]

    # 同一句话连着重复 3 段以上 = 幻听卡住了。judge() 只看单句，看不见这个。
    # 实测样本：开头的「Battery / Battery / Battery」、「Let me see.」连吐五遍。
    # 真人不会一模一样地连说三遍；就算是「Yeah. Yeah. Yeah.」这种应答，丢了也无所谓，
    # 而且照样留在 dropped 里可复查。
    # ⚠️ 相邻要跳过空段：whisper 会在中间吐出一堆空 text 的段，
    # 按原始下标看「Battery / 空 / Battery / 空 / Battery」根本不相邻，规则就废了。
    idx = [i for i, s in enumerate(segs) if s["text"].strip()]
    p = 0
    while p < len(idx):
        q = p
        key = segs[idx[p]]["text"].strip().lower()
        while q + 1 < len(idx) and segs[idx[q + 1]]["text"].strip().lower() == key:
            q += 1
        if q - p + 1 >= 3:
            for k in idx[p:q + 1]:
                verdict[k] = verdict[k] or f"连续重复 {q - p + 1} 段"
        p = q + 1
    # 只拿「单句判下来是真话」的当邻居——空段和已判定的幻听不算数，
    # 否则一串幻听互相当邻居，就把彼此都救活了。
    solid = [s for s, v in zip(segs, verdict) if not v]

    kept, dropped = [], []
    for seg, why in zip(segs, verdict):
        if not why and len(seg["text"].strip()) <= 20 and in_silence(seg, sils) > 0.9:
            before = seg["start"] - max([s["end"] for s in solid
                                         if s["end"] <= seg["start"]], default=-1e9)
            after = min([s["start"] for s in solid
                         if s["start"] >= seg["end"]], default=1e9) - seg["end"]
            if before >= ISOLATION and after >= ISOLATION:
                why = f"静音里孤零零的短句（前后 {int(min(before, after))}s 无人说话）"
        (dropped if why else kept).append(dict(seg, **({"why": why} if why else {})))
    return kept, dropped


def find_holes(ckpt, sils):
    """找出「该有话却一句都没转出来」的时段。**只报，不改**。

    两种漏法，都不会报错、不会留下任何痕迹：
      ① whisper 一声不吭地整段跳过（开头的问候语最容易这么没）；
      ② 把半分钟标成一句四个字的话（一句「There we go.」占满 30 秒）——
         按时间看有覆盖，其实里面说的话全丢了。
    所以判据是**密度**不是有没有：低于每秒 1.5 个字符的长句子，按「没覆盖」算。
    静音占比超过 70% 的空档不算漏——那本来就没人说话。
    """
    total = ckpt["total"]
    segs = sorted(ckpt["segments"], key=lambda x: x["start"])

    def sparse(s):
        d = s["end"] - s["start"]
        return d >= 8.0 and len(s["text"]) / d < 1.5

    solid = [s for s in segs if not sparse(s)]
    holes, prev_end = [], 0.0
    for s in solid + [{"start": total, "end": total}]:
        if s["start"] - prev_end >= 8.0:
            a, b = prev_end, s["start"]
            cov = sum(max(0.0, min(b, e) - max(a, st)) for st, e in sils) / (b - a)
            if cov < 0.7:
                holes.append([round(a, 1), round(b, 1), round(cov, 2)])
        prev_end = max(prev_end, s["end"])
    return holes, solid, sparse


def repair_pass(ckpt, sils, audio, lang, prompt):
    """把「该有话却一句都没有」的时段**单独切成小窗重转一遍**，捞回被吞掉的真话。

    为什么需要这一步：幻听不只是多吐垃圾，**它会把后面紧跟的真话一起吞掉**；
    而且 whisper 有时**一声不吭地整段跳过**，连幻听都不留。
    典型情形：开头几十秒是噪音（不是静音，-35dB 判不出来），whisper 在这个窗口里
    反复吐同一句短话，后面的开场白整段消失；同一段音频换个起点只喂后半截，
    开场白立刻就出来了。

    为什么不改成「先检测哪里有人说话、只转那些地方」：试过两种检测器，都不行——
      · ffmpeg 按 -35dB 判：低音量的真话落在「静音」里，会被删掉；
      · pyannote 神经 VAD：同样会漏掉低音量的句子。
    **两种检测器都会漏掉真正的低音量说话**，所以「只转检出来的部分」这条路是死的。
    正确姿势是：全程都转（不漏），幻听只做标记，然后在幻听附近补一刀重转。
    """
    import mlx_whisper
    # 触发条件是「**该有话却没有话**」，不是「哪里出过幻听」。
    # 一开始按幻听位置触发，结果没救回任何东西：whisper 有时**一声不吭地整段跳过**，
    # 那里根本没有幻听可标。反过来按覆盖率找就稳了——
    # 留下来的句子之间隔了很久、而那段又**不是静音**，那就是漏了。
    holes, solid, sparse = find_holes(ckpt, sils)
    if not holes:
        return 0

    added = 0
    for a, b, cov in holes:
        # 切成小窗逐个重转：整段一起喂，前面的噪音照样会把后面的真话带走
        lo, hi = max(0.0, a - 1.0), min(total, b + 3.0)
        got = 0
        w = lo
        while w < hi - 2:
            we = min(hi, w + 25.0)
            r = mlx_whisper.transcribe(
                audio[int(w * SR):int(we * SR)],
                path_or_hf_repo="mlx-community/whisper-large-v3-turbo",
                language=lang, initial_prompt=prompt or None,
                condition_on_previous_text=False, verbose=False)
            for s in r["segments"]:
                seg = {"start": round(w + s["start"], 2), "end": round(w + s["end"], 2),
                       "text": s["text"].strip(), "nsp": round(s.get("no_speech_prob", 0), 3),
                       "alp": round(s.get("avg_logprob", 0), 3),
                       "cr": round(s.get("compression_ratio", 0), 2), "repaired": True}
                if judge(seg, sils) or len(seg["text"]) < 3:
                    continue
                # 去重要**按文字**，不能按时间重叠。
                # 小窗里 whisper 给的时间戳很不准（开场的问候语实际在 65 秒，
                # 它报 51 秒＝窗口开头）。按时间挡，捞回来的真话会被邻近的句子全部挡掉——
                def words(x):
                    return set(re.findall(r"\w+", x.lower()))
                w1 = words(seg["text"])
                dup = False
                for k in ckpt["segments"]:
                    if abs(k["start"] - seg["start"]) > 45:
                        continue
                    w2 = words(k["text"])
                    if w1 and w2 and len(w1 & w2) / len(w1 | w2) > 0.6:
                        dup = True
                        break
                if dup:
                    continue
                ckpt["segments"].append(seg)
                added += 1
                got += 1
            w += 17.0   # 25 秒窗、8 秒重叠，免得一句话正好卡在窗口缝里
        print(f"  补转 {hms(lo)}–{hms(hi)} → 捞回 {got} 句", flush=True)

    # 补转真的捞回东西之后，那个占着位子的稀疏空壳就该让位了
    if added:
        keep = []
        for s in ckpt["segments"]:
            if sparse(s) and any(min(s["end"], n["end"]) - max(s["start"], n["start"]) > 0.5
                                 for n in ckpt["segments"] if n.get("repaired")):
                ckpt["dropped"].append(dict(s, why="补转已覆盖，原为稀疏空壳"))
            else:
                keep.append(s)
        ckpt["segments"] = keep
    ckpt["segments"].sort(key=lambda x: x["start"])
    return added


def hms(t):
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}"


def write_raw_md(ckpt, out_dir, src):
    total = ckpt["total"]
    holes = ckpt.get("holes", [])
    lines, prev = [], 0.0
    for seg in ckpt["segments"]:
        # 缺口分两种，写法必须不一样：真静音是「没人说话」，洞是「有人说话但没转出来」。
        # 混成一句「未检出语音」，等于把漏转伪装成沉默——读的人会以为那段本来就没内容。
        hole = next((h for h in holes if abs(h[0] - prev) < 2 and abs(h[1] - seg["start"]) < 2), None)
        if hole:
            lines.append(f"\n[{hms(hole[0])}–{hms(hole[1])}] ⚠️ 疑似漏转："
                         f"这段有声（静音只占 {hole[2]:.0%}）却没转出文字，建议回听\n")
        elif seg["start"] - prev >= GAP_MARK:
            lines.append(f"\n[{hms(prev)}–{hms(seg['start'])}] （静音约 "
                         f"{int(seg['start'] - prev)} 秒，未检出语音）\n")
        lines.append(f"[{hms(seg['start'])}] {seg['text']}")
        prev = max(prev, seg["end"])
    if total - prev >= GAP_MARK:
        lines.append(f"\n[{hms(prev)}–{hms(total)}] （静音约 {int(total - prev)} 秒，未检出语音）")

    head = (f"来源: {os.path.basename(src)} · {hms(total)} · whisper-large-v3-turbo\n"
            f"{len(ckpt['segments'])} 句 · 另滤掉 {len(ckpt['dropped'])} 句静音幻听"
            f"（全部留在 raw.json 的 dropped 里，可复查）\n")
    with open(os.path.join(out_dir, "raw.md"), "w") as f:
        f.write(head + "\n---\n\n" + "\n".join(lines) + "\n")
    print("DONE", os.path.join(out_dir, "raw.md"), flush=True)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a.split("=")[0]: a.split("=", 1)[-1] for a in sys.argv[1:] if a.startswith("--")}
    src, out_dir = args[0], args[1]
    lang = flags.get("--lang") or None
    prompt = ""
    if flags.get("--prompt-file"):
        prompt = open(flags["--prompt-file"]).read().strip()

    # --refilter：不重跑 whisper，只拿当前的 judge() 重新过一遍已有的 raw.json。
    # 调幻听规则时用它，秒出结果；被滤掉的句子也能被放回来（dropped 里的也重判）。
    if "--refilter" in flags:
        ck = json.load(open(os.path.join(out_dir, "raw.json")))
        sils = [tuple(s) for s in ck["silences"]]
        allsegs = sorted(ck["segments"] + [{k: v for k, v in d.items() if k != "why"}
                                           for d in ck["dropped"]], key=lambda x: x["start"])
        ck["segments"], ck["dropped"] = final_pass(allsegs, sils)
        json.dump(ck, open(os.path.join(out_dir, "raw.json"), "w"), ensure_ascii=False)
        write_raw_md(ck, out_dir, src)
        print(f"重新过滤：留 {len(ck['segments'])} 句 / 滤 {len(ck['dropped'])} 句")
        return

    os.makedirs(out_dir, exist_ok=True)
    wav = to_wav(src, os.path.join(out_dir, "audio.wav"))
    total = duration(wav)
    ckpt_path = os.path.join(out_dir, "raw.json")

    ckpt = {}
    if os.path.exists(ckpt_path) and "--force" not in flags:
        ckpt = json.load(open(ckpt_path))
    if "chunks" not in ckpt:
        sils = silences(wav, total)
        ckpt = {"src": os.path.abspath(src), "total": total,
                "silences": [list(s) for s in sils],
                "chunks": [list(c) for c in cut_points(sils, total)],
                "done": [], "segments": [], "dropped": []}
        json.dump(ckpt, open(ckpt_path, "w"), ensure_ascii=False)

    sils = [tuple(s) for s in ckpt["silences"]]
    chunks = [tuple(c) for c in ckpt["chunks"]]
    sil_total = sum(e - s for s, e in sils)
    print(f"总长 {hms(total)} · 静音 {len(sils)} 段共 {hms(sil_total)} · "
          f"分 {len(chunks)} 块转写", flush=True)

    import mlx_whisper
    from mlx_whisper.audio import load_audio
    audio = load_audio(wav, sr=SR)

    t0 = time.time()
    for i, (cs, ce) in enumerate(chunks):
        if i in ckpt["done"]:
            continue
        cs, ce = trim_edges(cs, ce, sils)   # 见 trim_edges：头尾的静音会吃掉紧随其后的真话
        r = mlx_whisper.transcribe(
            audio[int(cs * SR):int(ce * SR)],
            path_or_hf_repo="mlx-community/whisper-large-v3-turbo",
            language=lang,
            initial_prompt=prompt or None,
            condition_on_previous_text=False,  # 防止幻听顺着上下文滚雪球
            verbose=False,
        )
        kept = dropped = 0
        for s in r["segments"]:
            seg = {"start": round(cs + s["start"], 2), "end": round(cs + s["end"], 2),
                   "text": s["text"].strip(),
                   "nsp": round(s.get("no_speech_prob", 0), 3),
                   "alp": round(s.get("avg_logprob", 0), 3),
                   "cr": round(s.get("compression_ratio", 0), 2)}
            why = judge(seg, sils)
            if why:
                seg["why"] = why
                ckpt["dropped"].append(seg)
                dropped += 1
            else:
                ckpt["segments"].append(seg)
                kept += 1
        ckpt["done"].append(i)
        ckpt["segments"].sort(key=lambda x: x["start"])
        json.dump(ckpt, open(ckpt_path, "w"), ensure_ascii=False)
        print(f"[{i + 1}/{len(chunks)}] {hms(cs)}–{hms(ce)} 留 {kept} 句 / "
              f"滤掉 {dropped} 句幻听 ({time.time() - t0:.0f}s)", flush=True)

    # 全文转完了才做「看邻居」那一判（见 final_pass 的说明）
    allsegs = sorted(ckpt["segments"] + [{k: v for k, v in d.items() if k != "why"}
                                         for d in ckpt["dropped"]], key=lambda x: x["start"])
    ckpt["segments"], ckpt["dropped"] = final_pass(allsegs, sils)

    # 补转默认**不做**，只报告哪里像是漏了。
    # 因为小窗重转出来的时间戳很不准（实测开场的问候语实际在 65 秒、它报 51 秒），
    # 自动拼回原文会拼出一堆内容重叠的近似句，比漏掉更难收拾。
    # 所以：洞照报（这个判得准），要不要补、补出来的放在哪，交给人看一眼再定。
    if "--repair" in flags:
        n = repair_pass(ckpt, sils, audio, lang, prompt)
        print(f"补转共捞回 {n} 句（⚠️ 时间戳不准，务必人工核对）", flush=True)
        ckpt["segments"], ckpt["dropped"] = final_pass(
            sorted(ckpt["segments"], key=lambda x: x["start"]), sils)

    ckpt["holes"], _, _ = find_holes(ckpt, sils)
    if ckpt["holes"]:
        print(f"⚠️ {len(ckpt['holes'])} 处疑似漏转（有声但没转出东西）：", flush=True)
        for a, b, cov in ckpt["holes"]:
            print(f"   {hms(a)}–{hms(b)}（静音占比 {cov:.0%}）", flush=True)
        print("   → 回听确认；要机器补一刀就加 --repair，补完必须人工核对", flush=True)
    json.dump(ckpt, open(ckpt_path, "w"), ensure_ascii=False)
    write_raw_md(ckpt, out_dir, src)


if __name__ == "__main__":
    main()
