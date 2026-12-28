#!/usr/bin/env python3
"""Summarize Claude Code token counters locally. No prompt text in reports."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

NAME = r"[\w][\w:.-]{0,95}"
COMMAND = re.compile(r"<command-name>/?(" + NAME + r")</command-name>")
BUILTINS = set("clear compact model config resume usage status fast help exit login memory mcp "
               "permissions sandbox copy context cost rename effort plugin hooks agents doctor "
               "export rc workflows tasks reload-plugins add-dir remote-control".split())
KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def counts(usage):
    values = [usage.get(key, 0) for key in KEYS]
    if not values[1] and isinstance(usage.get("cache_creation"), dict):
        detail = usage["cache_creation"]
        values[1] = sum(detail.get(k, 0) for k in
                        ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens"))
    if any(type(v) is not int or v < 0 for v in values):
        raise ValueError("invalid usage")
    return values


def label_for_turn(content, previous):
    if isinstance(content, str):
        text = content
    else:
        blocks = [b for b in content or [] if isinstance(b, dict)]
        if not any(b.get("type") == "text" for b in blocks):
            return previous
        text = " ".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
    match = COMMAND.search(text)
    if match and match[1] not in BUILTINS:
        return "/" + match[1]
    return "(other)"


def summarize(root, days=None, now=None):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days) if days else None
    messages, stats = {}, Counter(files=0, skipped=0, duplicates=0, unreadable=0)
    for path in sorted(root.rglob("*.jsonl")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            stream = path.open("rb")
        except OSError:
            stats["unreadable"] += 1
            continue
        stats["files"] += 1
        current = defaultdict(lambda: "(other)")
        with stream:
            for line in stream:
                try:
                    event = json.loads(line)
                    msg = event.get("message") or {}
                    side = bool(event.get("isSidechain")) or "subagents" in path.parts
                    key = (event.get("sessionId"), side)
                    content = msg.get("content")
                    if event.get("type") == "user" and not event.get("isMeta"):
                        current[key] = label_for_turn(content, current[key])
                    if event.get("type") != "assistant":
                        continue
                    if isinstance(content, list):
                        for block in content:
                            if (isinstance(block, dict) and block.get("type") == "tool_use"
                                    and block.get("name") == "Skill"):
                                name = (block.get("input") or {}).get("skill", "")
                                if re.fullmatch(NAME, name):
                                    current[key] = "/" + name
                    usage = msg.get("usage")
                    if not usage:
                        continue
                    mid = msg["id"]
                    if not isinstance(mid, str) or not mid or not isinstance(usage, dict):
                        raise ValueError("missing fields")
                    stamp = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
                    if not stamp.tzinfo:
                        raise ValueError("missing timezone")
                    if cutoff and not cutoff <= stamp <= now:
                        continue
                    row = (stamp, "(subagent)" if side else current[key], counts(usage))
                    if mid in messages:
                        stats["duplicates"] += 1
                        if messages[mid][0] > stamp:
                            continue
                    messages[mid] = row
                except (ValueError, KeyError, AttributeError, TypeError, OverflowError):
                    stats["skipped"] += 1
    totals = defaultdict(Counter)
    for _, label, values in messages.values():
        totals[label].update(dict(zip(KEYS, values)))
        totals[label].update(requests=1, tokens=sum(values))
    order = sorted(totals, key=lambda k: (-totals[k]["tokens"], k))
    return dict(stats, requests=len(messages), tokens=sum(v["tokens"] for v in totals.values()),
                groups=[dict(skill=k, **totals[k]) for k in order])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root", type=Path, help="directory of local JSONL logs")
    source.add_argument("--demo", action="store_true", help="use only the bundled synthetic example")
    parser.add_argument("--days", type=int, help="trailing days, default all dates")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.days is not None and not 1 <= args.days <= 36500:
        parser.error("choose 1–36500 days")
    if args.days and args.demo:
        parser.error("the demo uses fixed dates, omit --days")
    root = Path(__file__).parent / "examples" if args.demo else args.root.expanduser()
    if not root.is_dir() or root.is_symlink():
        parser.error("choose a real directory")
    report = summarize(root, args.days)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"{report['requests']} requests · {report['tokens']:,} tokens including caches")
        print(f"{'Skill / turn':<22} {'Calls':>6} {'Input':>10} {'Write':>10} {'Read':>10} {'Output':>10}")
        for row in report["groups"]:
            print(f"{row['skill']:<22} {row['requests']:>6}" +
                  "".join(f" {row[k]:>10,}" for k in KEYS))
        print("Files: {files} · Duplicate IDs: {duplicates} · Skipped: {skipped} · "
              "Unreadable files: {unreadable}".format(**report))


if __name__ == "__main__":
    main()
