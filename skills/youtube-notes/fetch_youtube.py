#!/usr/bin/env python3
"""Given a YouTube URL/ID → fetch metadata + a TIMESTAMPED transcript, write it to a
file, and print one compact JSON line. This is the ONLY piece Claude Code can't do
itself (it can't reach YouTube's captions), so it's the whole point of this skill.

Run OUTSIDE the sandbox (needs youtube.com):
  python3 fetch_youtube.py "<youtube url or 11-char id>" [out_dir]

- Transcript: youtube-transcript-api (1.x API: .list()/.fetch()). Prefer manual en/zh,
  else generated, else any language.
- Metadata (title/uploader): YouTube oEmbed (fast, no auth). Duration ≈ last cue start.
- No captions available → source="none" → caller falls back to whisper
  (python3 -m yt_dlp -x --audio-format wav → whisper-cli or any local ASR).

Output file: <out_dir>/<video_id>.txt, one line per merged chunk: "[<start_seconds>s] text"
(<start_seconds> is what you drop into a jump link:  https://youtu.be/<id>?t=<seconds>)
"""
import json, os, re, sys, tempfile, glob, shutil, subprocess, urllib.request

# Optional proxy: set YT_PROXY, or HTTPS_PROXY / ALL_PROXY.
# e.g. export YT_PROXY=http://127.0.0.1:7890
PROXY = (os.environ.get("YT_PROXY") or os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
         or os.environ.get("ALL_PROXY") or os.environ.get("all_proxy"))

def vid_from(u):
    m = re.search(r'(?:v=|/shorts/|/embed/|youtu\.be/|/live/)([A-Za-z0-9_-]{11})', u)
    if m: return m.group(1)
    u = u.strip()
    return u if re.fullmatch(r'[A-Za-z0-9_-]{11}', u) else None

def oembed(vid):
    try:
        url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})) if PROXY else urllib.request.build_opener()
        with opener.open(url, timeout=15) as r:
            j = json.load(r)
        return j.get("title"), j.get("author_name")
    except Exception:
        return None, None

def snips(fetched):
    out = []
    for s in fetched:
        if isinstance(s, dict):
            out.append({"start": s["start"], "duration": s.get("duration", 0) or 0, "text": s["text"]})
        else:
            out.append({"start": s.start, "duration": getattr(s, "duration", 0) or 0, "text": s.text})
    return out

def get_via_api(vid):
    from youtube_transcript_api import YouTubeTranscriptApi
    prefer = ['en', 'en-US', 'en-GB', 'zh-Hans', 'zh-Hant', 'zh', 'zh-CN', 'zh-TW']
    kwargs = {}
    if PROXY:
        try:
            from youtube_transcript_api.proxies import GenericProxyConfig
            kwargs["proxy_config"] = GenericProxyConfig(http_url=PROXY, https_url=PROXY)
        except Exception:
            pass
    api = YouTubeTranscriptApi(**kwargs)
    tl = api.list(vid)
    tr = None
    try: tr = tl.find_manually_created_transcript(prefer)
    except Exception:
        try: tr = tl.find_generated_transcript(prefer)
        except Exception:
            for t in tl:
                tr = t; break
    if not tr:
        return None, None, None
    return snips(tr.fetch()), tr.language_code, tr.is_generated

def get_via_ytdlp(vid, url):
    td = tempfile.mkdtemp()
    try:
        cmd = [sys.executable, "-m", "yt_dlp", "--skip-download", "--write-auto-subs",
               "--write-subs", "--sub-langs", "en.*,zh.*", "--sub-format", "json3",
               "-o", os.path.join(td, "%(id)s.%(ext)s"), "--no-warnings", url]
        if PROXY:
            cmd[3:3] = ["--proxy", PROXY]
        subprocess.run(cmd, capture_output=True, text=True, timeout=150)
        files = sorted(glob.glob(os.path.join(td, "*.json3")), key=lambda f: (0 if ".en" in os.path.basename(f) else 1, f))
        if not files:
            return None, None
        j = json.load(open(files[0]))
        segs = []
        for ev in j.get("events", []):
            if "segs" not in ev: continue
            txt = "".join(s.get("utf8", "") for s in ev["segs"]).replace("\n", " ").strip()
            if txt:
                segs.append({"start": ev.get("tStartMs", 0) / 1000.0, "duration": ev.get("dDurationMs", 0) / 1000.0, "text": txt})
        parts = os.path.basename(files[0]).split(".")
        return segs, (parts[-2] if len(parts) >= 3 else None)
    finally:
        shutil.rmtree(td, ignore_errors=True)

def merge(segs, max_gap=1.5, max_secs=14.0, max_chars=220):
    out = []
    for s in segs:
        t, txt = round(float(s["start"]), 1), s["text"].replace("\n", " ").strip()
        if not txt: continue
        if out and (t - out[-1]["_e"] <= max_gap) and (t - out[-1]["t"] < max_secs) and (len(out[-1]["text"]) + len(txt) < max_chars):
            out[-1]["text"] = (out[-1]["text"] + " " + txt).strip()
            out[-1]["_e"] = t + float(s.get("duration", 0) or 0)
        else:
            out.append({"t": t, "text": txt, "_e": t + float(s.get("duration", 0) or 0)})
    for o in out: o.pop("_e", None)
    return out

def main():
    url_in = sys.argv[1] if len(sys.argv) > 1 else None
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser("~/.youtube")
    if not url_in:
        print(json.dumps({"error": "no url"})); return 2
    vid = vid_from(url_in)
    if not vid:
        print(json.dumps({"error": "cannot parse video id", "input": url_in})); return 2
    os.makedirs(out_dir, exist_ok=True)
    out = {"video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "watch": f"https://youtu.be/{vid}"}
    out["title"], out["uploader"] = oembed(vid)

    segs, lang, gen, source = [], None, None, "none"
    try:
        s, lang, gen = get_via_api(vid)
        if s: segs, source = s, "transcript-api"
    except Exception as e:
        out["api_error"] = repr(e)[:200]
    if not segs:
        try:
            s, lang = get_via_ytdlp(vid, out["url"])
            if s: segs, source, gen = s, "yt-dlp", None
        except Exception as e:
            out["ytdlp_error"] = repr(e)[:200]

    chunks = merge(segs) if segs else []
    if chunks:
        path = os.path.join(out_dir, f"{vid}.txt")
        with open(path, "w") as f:
            for c in chunks:
                f.write(f"[{int(round(c['t']))}s] {c['text']}\n")
        out["transcript_file"] = path
        out["duration_approx"] = int(round(chunks[-1]["t"]))
    out.update({"source": source, "lang": lang, "is_generated": gen, "n_segments": len(chunks)})
    print(json.dumps(out, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
