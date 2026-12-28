# Try a skill

[All downloads and setup](README.md#pick-a-skill) · [中文](README.zh-CN.md)

Run seven small examples with Python 3.9+ from the repository root. They use synthetic inputs, take no API key and need no Claude Code installation. The three tools that change macOS behavior are left out.

```sh
git clone https://github.com/alexlin519/claude-skills.git
cd claude-skills
python3 tour.py
```

```text
Usage       4 requests, 1 duplicate ID, 3,260 tokens including cache
Skill check line 5 points to a missing file: 'missing.md'
Quotes      Monday verified, Tuesday flagged
Session     Use a read-only connection.
Transcript  post grass → ⟨Postgres⟩, correction marked
Podcasts    1 of 3 queued after excluding a trailer and a completed episode
Captions    3 cues grouped into highlights at 2s and 23s
```

[The tour](tour.py) calls the real scripts on small examples. It checks text processing, selection and validation. It skips recording, speech recognition, account access, downloads and system changes.

## Working with coding agents

### [skill-usage](skills/skill-usage)

> Show my last seven days of token usage by skill. Separate cache reads, cache writes and subagents. Keep message text private.

The command reads local JSONL logs and groups requests by the last skill invoked during each turn. A new user text turn clears the association. Run `python3 skills/skill-usage/usage.py --demo --json` for a machine-readable example. An unusually high read count can mean you're carrying a long context across many short requests.

### [skill-check](skills/skill-check)

> Check the skills in this folder for broken local links and personal paths. List issues without editing anything.

Run `python3 skills/skill-check/check.py skills` to scan this collection. In the demo, a Markdown link points to a guide the author forgot to include. The checker returns exit code 1 so it can run in CI. It covers simple front matter and relative links. Review scripts and permissions separately.

### [session-handoff](skills/session-handoff)

> Find the session where we discussed pagination. Show me the final decision and where to continue.

The helper reads local Claude Code logs. A search returns matching sessions and previews. Open one by ID to recover user turns and final text replies. Keep recovered content private and check decisions against the current files before acting.

## Research and recordings

### [obsidian-vault-index](skills/obsidian-vault-index)

> Compare this note to my vault, propose three related notes and check the quoted evidence.

Run `python3 skills/obsidian-vault-index/vault_index.py build --vault "/path/to/vault" --lexical` for keyword search without downloading a model. For semantic search install `sentence-transformers` and `numpy` and build without `--lexical`. The index lives in `.vault_index/` inside the vault. A citation such as `[[^^The launch is on Monday.]]` must appear in another source file. The verification step checks exact text, not its interpretation.

### [meeting-transcript](skills/meeting-transcript)

> Transcribe this English interview with two speakers. Mark uncertain speaker changes and list any gaps before producing the final draft.

Use an Apple Silicon Mac, FFmpeg, `mlx-whisper`, `sherpa-onnx` and NumPy. The [model setup commands](skills/meeting-transcript/SKILL.md) download segmentation and speaker models separately. Obtain permission to process the recording. The script creates a transcript next to the audio and a private temporary working folder. Keep that folder until you finish corrections. The [example glossary](skills/meeting-transcript/examples/fixes.tsv) illustrates how transcription changes stay visible.

### [podcast-transcriber](skills/podcast-transcriber)

> List downloaded episodes first. Transcribe only the episode I choose.

Requires macOS, Apple Podcasts, FFmpeg, whisper.cpp and a local Whisper model. The [setup steps](skills/podcast-transcriber/SKILL.md) include the default model path. The queue skips episodes under ten minutes and previously processed items. Transcripts go under `~/Downloads/播客文字稿/`. The helper keeps a separate progress file under `~/.podcast-transcriber/`.

### [youtube-notes](skills/youtube-notes)

> Use the available captions to make a short Markdown note with five timestamped highlights. Tell me if there are no captions.

Install `youtube-transcript-api` and `yt-dlp` in the Python environment used by Claude Code. The script contacts YouTube and groups adjacent captions. The note links back to the source time. Review auto-caption errors before using a quotation.

## Mac controls

Use the named slash command explicitly. Check the proposed action and permissions before proceeding.

### [mouse-spaces](skills/mouse-spaces)

> /mouse-spaces Show me which gestures and login items this would install before making any changes.

The optional setup compiles a Swift app with Xcode Command Line Tools. It can install a LaunchAgent and needs Accessibility access to handle gestures. Edit `mouse-spaces.json` to tune sensitivity. The helper also has `status` and `uninstall` commands.

### [mac-cleanup](skills/mac-cleanup)

> /mac-cleanup Show what is using disk space. Scan only, and wait for me to choose any files.

The scan can expose private filenames. Review each item and use the original app for managed libraries. Move only explicitly selected files to the Trash. Emptying the Trash is a separate decision.

### [sleep-timer](skills/sleep-timer)

> /sleep-timer Check whether this Mac can sleep in 45 minutes. Tell me if a running task might be interrupted.

The script requests system sleep and checks the power log. Review active work first. Use `touch ~/.claude/night_sleep.cancel` after arming to prevent the next attempt. An already issued sleep request cannot be recalled by that file.
