#!/usr/bin/env python3
"""Exercise seven skills with synthetic data and a temporary home. No network or models."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

SKILLS = Path(__file__).resolve().parent / "skills"


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def tour(root):
    def run(script, *args, code=0):
        process = subprocess.run([sys.executable, "-I", "-B", SKILLS / script, *args],
                                 cwd=root, env=dict(os.environ, HOME=str(root)),
                                 text=True, capture_output=True, timeout=20)
        require(process.returncode == code, f"{script}: {process.stderr}")
        return process.stdout

    data = json.loads(run("skill-usage/usage.py", "--demo", "--json"))
    require(data["requests"] == 4 and data["tokens"] == 3260, "counter mismatch")
    print(f"Usage       {data['requests']} requests, {data['duplicates']} duplicate ID, "
          f"{data['tokens']:,} tokens including cache")

    check = root / "test-skill"
    check.mkdir()
    doc = "---\nname: test-skill\ndescription: Demo\n---\nRead [the guide](missing.md)."
    (check / "SKILL.md").write_text(doc)
    audit = json.loads(run("skill-check/check.py", check, "--json", code=1))
    issue = audit["findings"][0]["issue"]
    require("missing.md" in issue, "missing guide went undetected")
    print("Skill check", issue)

    vault = root / "vault"
    vault.mkdir()
    (vault / "notes.md").write_text("The launch is on Monday.")
    draft = vault / "draft.md"
    draft.write_text("[[^^The launch is on Monday.]]\n[[^^The launch is on Tuesday.]]")
    quotes = json.loads(run("obsidian-vault-index/vault_index.py", "verify", "--vault", vault,
                            "--file", draft, code=1))
    require(quotes["verified"] == quotes["fabricated"] == 1, "quote mismatch")
    print("Quotes      Monday verified, Tuesday flagged")

    # A fake project tree for the session reader, never the user's actual home.
    logs = root / ".claude/projects/sample"
    logs.mkdir(parents=True)
    events = [
        {"type": "user", "message": {"content": "What did we decide?"}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "noise"}]}},
        {"type": "assistant", "message": {"content": "Use a read-only connection."}},
    ]
    (logs / "example.jsonl").write_text("\n".join(map(json.dumps, events)))
    session = run("session-handoff/old_session.py", "show", "example")
    answer = events[-1]["message"]["content"]
    require(answer in session and "noise" not in session, "session extraction failed")
    print("Session    ", answer)

    raw = {"total": 3, "segments": [{"start": 0, "end": 3, "text": "We use post grass."}]}
    (root / "raw.json").write_text(json.dumps(raw))
    (root / "speakers.json").write_text(json.dumps([{"start": 0, "end": 3, "speaker": "S0"}]))
    fixes = SKILLS / "meeting-transcript/examples/fixes.tsv"
    run("meeting-transcript/polish.py", root, "--title=Demo", f"--fixes={fixes}")
    text = (root / "readthrough.md").read_text()
    require("⟨Postgres⟩" in text and "S0" in text, "glossary correction failed")
    print("Transcript  post grass → ⟨Postgres⟩, correction marked")

    podcast = runpy.run_path(str(SKILLS / "podcast-transcriber/podcast.py"))
    episodes = [{"uuid": "short", "dur": 120}, {"uuid": "done", "dur": 920},
                {"uuid": "new", "dur": 1000}]
    queue = podcast["todo"](episodes, {"done": {"status": "done"}})
    require(queue == episodes[-1:], "episode selection failed")
    print("Podcasts    1 of 3 queued after excluding a trailer and a completed episode")

    yt = runpy.run_path(str(SKILLS / "youtube-notes/fetch_youtube.py"))
    clips = [{"text": word, "start": start, "duration": 1}
             for start, word in [(2, "Chapter"), (3, "one."), (23, "Next.")]]
    highlights = yt["merge"](clips)
    require([c["t"] for c in highlights] == [2, 23], "cue grouping failed")
    print("Captions    3 cues grouped into highlights at 2s and 23s")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        tour(Path(tmp))
