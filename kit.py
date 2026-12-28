#!/usr/bin/env python3
"""List, copy or package exactly the reviewed files. No downloads or post-install code."""
import argparse
import io
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
SKILLS = {
    "skill-usage": "usage.py examples/demo.jsonl",
    "skill-check": "check.py",
    "session-handoff": "old_session.py",
    "obsidian-vault-index": "vault_index.py",
    "meeting-transcript": "run.sh assemble.py diarize.py polish.py transcribe.py examples/fixes.tsv",
    "podcast-transcriber": "podcast.py",
    "youtube-notes": "fetch_youtube.py",
    "mouse-spaces": "mouse-spaces.sh mouse-spaces.swift mouse-spaces.json",
    "mac-cleanup": "scan.sh trash.sh",
    "sleep-timer": "night_sleep.sh",
}


def files(name):
    folder = ROOT / "skills" / name
    paths = {"LICENSE": ROOT / "LICENSE", "SKILL.md": folder / "SKILL.md"}
    paths.update({item: folder / item for item in SKILLS[name].split()})
    output = {}
    for item, path in paths.items():
        if path.is_symlink() or path.resolve() != path or not path.is_file():
            raise ValueError(f"not a regular local asset: {name}/{item}")
        output[item] = path.read_bytes()
    return output


def install(name, dest):
    content = files(name)
    folder = dest / name
    folder.mkdir(parents=True, exist_ok=False)
    for item, data in content.items():
        target = folder / item
        target.parent.mkdir(exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
        if target.suffix == ".sh":
            target.chmod(0o755)
    return folder


def archive(name):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        for item, data in files(name).items():
            info = zipfile.ZipInfo(f"{name}/{item}", (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if item.endswith(".sh") else 0o100644) << 16
            package.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    copy = commands.add_parser("install", help="copy one skill, refusing existing destinations")
    copy.add_argument("name", choices=SKILLS)
    copy.add_argument("--dest", type=Path, default=Path.home() / ".claude" / "skills")
    pack = commands.add_parser("pack", help="build one ZIP per skill in a fresh folder")
    pack.add_argument("dest", type=Path)
    args = cli.parse_args()
    try:
        if args.action == "list":
            print("\n".join(SKILLS))
        elif args.action == "install":
            print("Installed", install(args.name, args.dest.expanduser()))
        else:
            out = args.dest.expanduser()
            out.mkdir(parents=True, exist_ok=False)
            for name in SKILLS:
                with (out / f"{name}.zip").open("xb") as stream:
                    stream.write(archive(name))
            print(f"{len(SKILLS)} archives in {out}")
    except (OSError, ValueError) as exc:
        cli.exit(1, f"kit: {exc}\n")


if __name__ == "__main__":
    main()
