#!/usr/bin/env python3
"""Check a skill folder or collection for portability issues without running any skill."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import unquote

LINK = re.compile(r"\[[^]]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+\"[^\"]*\")?\)")
CODE = re.compile(r"`((?:scripts|reference|references|actions|assets|examples)/[^`\n ]+)`")
LOCAL = re.compile(r"(?<!\w)(?:/Users/[^/\s]+/|/home/[^/\s]+/|[A-Za-z]:\\Users\\[^\\\s]+\\)")
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def fields(lines):
    """Read simple top-level scalars, including indented block descriptions."""
    if not lines or lines[0].strip() != "---":
        return {}
    try:
        boundary = lines.index("---", 1)
    except ValueError:
        return {}
    result = {}
    for i, line in enumerate(lines[1:boundary], 1):
        key, colon, value = line.partition(":")
        if not colon or key not in ("description", "name"):
            continue
        value = value.strip()
        if value in ("|", ">", "|-", ">-", "|+", ">+"):
            block = []
            for rest in lines[i + 1:boundary]:
                if rest and not rest[0].isspace():
                    break
                block.append(rest.strip())
            value = " ".join(block)
        result[key] = value.strip("'\" ")
    return result


def check(folder, max_lines):
    doc = folder / "SKILL.md"
    if doc.is_symlink() or not doc.is_file():
        return ["SKILL.md is missing or linked"]
    try:
        lines = doc.read_text(encoding="utf-8-sig").splitlines()
    except (UnicodeError, OSError):
        return ["cannot read SKILL.md as UTF-8"]
    info, errors = fields(lines), []
    name = info.get("name", "")
    if not NAME.fullmatch(name) or len(name) > 64 or name != folder.name:
        errors.append("name must match the folder and use a lowercase slug up to 64 characters")
    if not 1 <= len(info.get("description", "")) <= 1024:
        errors.append("provide a description of 1–1024 characters")
    if len(lines) > max_lines:
        errors.append(f"{len(lines)} lines exceed the local budget of {max_lines}")
    for i, line in enumerate(lines, 1):
        if LOCAL.search(line):
            errors.append(f"line {i} has a machine-specific home path")
        targets = [a or b for a, b in LINK.findall(line)] + CODE.findall(line)
        for url in dict.fromkeys(targets):
            if re.match(r"^[a-zA-Z][\w+.-]*:", url) or url.startswith(("#", "//")):
                continue
            ref = unquote(re.split("[?#]", url)[0])
            if not ref:
                continue
            try:
                target = (folder / ref).resolve()
                target.relative_to(folder.resolve())
                if not target.exists():
                    errors.append(f"line {i} points to a missing file: {ref!r}")
            except (ValueError, OSError, RuntimeError):
                errors.append(f"line {i} has a path outside the skill or an invalid path")
    return errors


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path, help="one skill folder or a parent containing skills")
    p.add_argument("--max-lines", type=int, default=250, help="personal review budget (default 250)")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    root = args.path.expanduser()
    if not root.is_dir() or root.is_symlink() or args.max_lines <= 0:
        p.error("use a real directory and a positive line budget")
    folders = [root] if (root / "SKILL.md").is_file() else sorted(
        d for d in root.iterdir() if not d.name.startswith((".", "_"))
        and not d.is_symlink() and d.is_dir() and (d / "SKILL.md").exists())
    if not folders:
        p.error("no SKILL.md found here or one level down")
    findings = [{"skill": d.name, "issue": issue} for d in folders for issue in check(d, args.max_lines)]
    if args.json:
        print(json.dumps({"checked": len(folders), "findings": findings}, ensure_ascii=False))
    else:
        for item in findings:
            print("{skill}: {issue}".format(**item))
        print(f"{len(folders)} skills checked · {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
