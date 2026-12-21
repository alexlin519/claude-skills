#!/usr/bin/env python3
"""苹果播客里已下载的单集 → 全文文字稿。只读播客资料库和音频，绝不动它们。

  podcast.py list                    待转 / 已转 / 跳过，各有哪些（待转的带编号）
  podcast.py run 2 | run EP89        转一集：编号，或标题里的字（已转过的加 --force 重来）
  podcast.py run --all [--hours 3]   从最近下载的开始一集接一集；过了 N 小时就不再开新的一集
  podcast.py skip 3 | skip 白噪音     不转这一集
  podcast.py unskip 白噪音
  podcast.py status                  一行数字：待转几集、已转几集

run 必须沙盒外（GPU + 写 home）。转写用 ffmpeg + whisper-cli，断了那一集从头重转。
成品：~/Downloads/播客文字稿/<节目> - <标题>.txt
账本：~/.podcast-transcriber/ledger.json
模型：环境变量 WHISPER_MODEL，默认 ~/whisper-models/ggml-large-v3-turbo-q5_0.bin
"""
import datetime as dt
import fcntl
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from urllib.parse import quote, unquote, urlparse

HOME = os.path.expanduser("~")
DB = HOME + "/Library/Group Containers/243LU875E5.groups.com.apple.podcasts/Documents/MTLibrary.sqlite"
MODEL = os.environ.get("WHISPER_MODEL", HOME + "/whisper-models/ggml-large-v3-turbo-q5_0.bin")
OUT = HOME + "/Downloads/播客文字稿"
LEDGER = HOME + "/.podcast-transcriber/ledger.json"
WORK = HOME + "/.podcast-transcriber/work"

MIN_MINUTES = 10        # 更短的是白噪音、预告，不进待转
APPLE_EPOCH = 978307200


def ledger():
    try:
        with open(LEDGER, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def record(ep, **fields):
    book = ledger()
    book[ep["uuid"]] = {"show": ep["show"], "title": ep["title"],
                        "at": dt.datetime.now().isoformat(timespec="seconds"), **fields}
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER + ".tmp", "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=1)
    os.replace(LEDGER + ".tmp", LEDGER)


def downloaded():
    """已下载且文件还在的单集，最近下载的在前。"""
    sql = """select e.ZUUID uuid, p.ZTITLE show, e.ZTITLE title, e.ZDURATION dur, e.ZASSETURL url,
                    e.ZPUBDATE pub, e.ZWEBPAGEURL link, e.ZITEMDESCRIPTIONWITHOUTHTML notes
             from ZMTEPISODE e join ZMTPODCAST p on e.ZPODCAST = p.Z_PK
             where e.ZASSETURL is not null and e.ZASSETURL <> '' order by e.ZDOWNLOADDATE desc"""
    rows = None
    # ro 能看到还没并入主库的最新下载；打不开时退到 immutable
    for mode in ("mode=ro", "immutable=1"):
        try:
            con = sqlite3.connect(f"file:{quote(DB)}?{mode}", uri=True)
            con.row_factory = sqlite3.Row
            rows = [dict(r) for r in con.execute(sql)]
            con.close()
            break
        except sqlite3.OperationalError as e:
            err = e
    if rows is None:
        sys.exit(f"打不开播客资料库：{err}")
    for r in rows:
        r["path"] = unquote(urlparse(r["url"]).path)
        r["dur"] = r["dur"] or 0
    return [r for r in rows if os.path.exists(r["path"])]


def todo(eps, book):
    return [e for e in eps if e["uuid"] not in book and e["dur"] >= MIN_MINUTES * 60]


def pick(key, eps, book):
    if key.isdigit() and int(key) <= 99:
        queue = todo(eps, book)
        if not 1 <= int(key) <= len(queue):
            sys.exit(f"没有第 {key} 集，先跑 list")
        return queue[int(key) - 1]
    hits = [e for e in eps if key.lower() in f"{e['show']} {e['title']}".lower()]
    if len(hits) != 1:
        sys.exit(f"「{key}」对上 {len(hits)} 集：" + "；".join(e["title"] for e in hits[:8])
                 + ("" if hits else "已下载的里面没有，要先在播客 App 里点下载"))
    return hits[0]


def language(ep):
    text = ep["show"] + ep["title"]
    if re.search(r"[가-힣]", text):
        return "ko"
    if re.search(r"[぀-ヿ]", text):
        return "ja"
    if re.search(r"[一-鿿]", text):
        return "zh"
    return None     # 交给 whisper 自己判


def transcribe(ep):
    """ffmpeg 转 16k 单声道 wav → whisper-cli 出 txt → 加上节目信息放进下载文件夹。"""
    work = os.path.join(WORK, ep["uuid"])
    os.makedirs(work, exist_ok=True)
    wav, base = os.path.join(work, "audio.wav"), os.path.join(work, "text")
    lang = language(ep) or "auto"
    whisper = ["whisper-cli", "-m", MODEL, "-l", lang, "-otxt", "-of", base, "-f", wav]
    if lang == "zh":
        whisper += ["--prompt", "以下是普通话的句子，使用简体中文和标点符号。"]
    print(f"▶ {ep['show']} | {ep['title']}（{ep['dur'] / 60:.0f} 分钟）", flush=True)
    t0 = time.time()
    for cmd in (["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", ep["path"], "-vn",
                 "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav], whisper):
        code = subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode
        if code:
            record(ep, status="failed", why=f"{cmd[0]} 退出码 {code}")
            print(f"✗ 没转成：{cmd[0]} 退出码 {code}", flush=True)
            return False
    with open(base + ".txt", encoding="utf-8", errors="replace") as f:
        body = f.read().strip()
    os.remove(wav)
    if not body:
        record(ep, status="failed", why="转出来是空的")
        print("✗ 转出来是空的", flush=True)
        return False
    head = [ep["title"], f"节目：{ep['show']}", f"链接：{ep['link'] or ''}",
            "机器转写，没校对过；人名、专名以节目简介为准。", "",
            "———— 节目简介 ————", (ep["notes"] or "").strip(), "", "———— 全文 ————", ""]
    name = re.sub(r'[/\\:*?"<>|\n]+', " ", f"{ep['show']} - {ep['title']}").strip()
    path = os.path.join(OUT, name[:75].strip() + ".txt")   # 文件名上限 255 字节，中文一字 3 字节
    os.makedirs(OUT, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(head) + "\n" + body + "\n")
    record(ep, status="done", txt=path, chars=len(body))
    print(f"✓ {len(body)} 字 · 用时 {(time.time() - t0) / 60:.0f} 分钟 · {path}", flush=True)
    return True


def run(args):
    force = "--force" in args
    hours = float(args[args.index("--hours") + 1]) if "--hours" in args else None
    os.makedirs(WORK, exist_ok=True)
    lock = open(os.path.join(WORK, ".lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("已经有一集在转了，等它完")

    if "--all" in args:
        t0, ok, bad = time.time(), 0, 0
        while hours is None or time.time() - t0 < hours * 3600:
            queue = todo(downloaded(), ledger())
            if not queue:
                break
            if transcribe(queue[0]):
                ok += 1
            else:
                bad += 1
        print(f"这一轮：转好 {ok} 集，没成 {bad} 集，还剩 {len(todo(downloaded(), ledger()))} 集")
        return 1 if bad else 0

    keys = [a for a in args if not a.startswith("--")]
    if len(keys) != 1:
        sys.exit("run 后面给一个编号或标题里的字，或 --all")
    book = ledger()
    ep = pick(keys[0], downloaded(), book)
    done = book.get(ep["uuid"], {})
    if done.get("status") == "done" and not force:
        print(f"这集转过了：{done['txt']}（要重来加 --force）")
        return 0
    return 0 if transcribe(ep) else 1


def show_list():
    eps, book = downloaded(), ledger()
    queue = todo(eps, book)
    print(f"待转 {len(queue)} 集，共 {sum(e['dur'] for e in queue) / 3600:.1f} 小时音频")
    for i, e in enumerate(queue, 1):
        print(f"  {i}. [{e['dur'] / 60:.0f} 分] {e['show']} | {e['title']}")
    for status, label in (("done", "已转"), ("failed", "没转成"), ("skip", "跳过")):
        rows = [b for b in book.values() if b["status"] == status]
        if rows:
            print(f"{label} {len(rows)} 集")
            for b in rows:
                print(f"  - {b['show']} | {b['title']}  {b.get('txt') or b.get('why') or ''}")


def main(args):
    cmd, rest = (args[0], args[1:]) if args else ("help", [])
    if cmd == "list":
        show_list()
    elif cmd == "run":
        return run(rest)
    elif cmd in ("skip", "unskip") and rest:
        book = ledger()
        if cmd == "skip":
            ep = pick(rest[0], downloaded(), book)
            if book.get(ep["uuid"], {}).get("status") == "done":
                sys.exit("这集已经转好了，不用跳过")
            record(ep, status="skip")
            print("跳过：" + ep["title"])
        else:
            hits = [u for u, b in book.items() if b["status"] != "done" and rest[0] in b["show"] + b["title"]]
            for u in hits:
                print("放回待转：" + book.pop(u)["title"])
            with open(LEDGER, "w", encoding="utf-8") as f:
                json.dump(book, f, ensure_ascii=False, indent=1)
    elif cmd == "status":
        book = ledger()
        queue = todo(downloaded(), book)
        failed = sum(b["status"] == "failed" for b in book.values())
        print(f"待转 {len(queue)} 集（{sum(e['dur'] for e in queue) / 3600:.1f} 小时音频）· 已转 "
              f"{sum(b['status'] == 'done' for b in book.values())}" + (f" · 没转成 {failed}" if failed else ""))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
