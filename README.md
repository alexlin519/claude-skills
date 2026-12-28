# Claude Code skills

**Ten tools you can install one at a time.** Find out which skills use the most tokens, catch broken references before sharing a skill, or check a quote against your own notes.

[Seven offline examples and English guide](GUIDE.md) · [中文说明](README.zh-CN.md) · [Individual downloads](https://github.com/alexlin519/claude-skills/releases/latest) · [Tests](https://github.com/alexlin519/claude-skills/actions/workflows/test.yml) · [MIT](LICENSE)

## Try the token report without sharing a chat

[Download skill-usage.zip](https://github.com/alexlin519/claude-skills/releases/latest/download/skill-usage.zip), unzip it, then run this from the folder containing `skill-usage/`. The example reads only seven synthetic log entries and needs Python 3.9+.

```sh
python3 skill-usage/usage.py --demo
```

```text
4 requests · 3,260 tokens including caches
Skill / turn            Calls      Input      Write       Read     Output
/review                     2        320      1,000      1,000        380
(subagent)                  1        300          0          0         50
/plan-sprint                1        120          0          0         90
Files: 1 · Duplicate IDs: 1 · Skipped: 0 · Unreadable files: 0
```

Two entries describe the same response. The tool keeps the latest counters, separates subagents and resets the skill label at the next user text turn. Attribution is approximate. Cache and output tokens have different costs.

## Pick a skill

[Try seven examples at once](GUIDE.md) with `python3 tour.py` from a clone. Each uses small synthetic inputs, including a made-up quote and a missing file. The guide includes a prompt for every skill.

| Instructions | What you get | Requirements | Get |
|---|---|---|---|
| [skill-usage](skills/skill-usage/SKILL.md) | Find the turns driving token use and separate cache reads from writes | Python 3.9+ | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/skill-usage.zip) |
| [skill-check](skills/skill-check/SKILL.md) | Catch missing resources, private home paths and mismatched names before sharing | Python 3.9+ | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/skill-check.zip) |
| [session-handoff](skills/session-handoff/SKILL.md) | Find one old conversation and recover the last decisions from local logs | Python, Claude Code logs | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/session-handoff.zip) |
| [obsidian-vault-index](skills/obsidian-vault-index/SKILL.md) | Find related notes and check that a quote actually appears in another file | Python, optional embeddings | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/obsidian-vault-index.zip) |
| [meeting-transcript](skills/meeting-transcript/SKILL.md) | Turn a recording into speaker-labelled notes and flag gaps for review | Apple Silicon, MLX, sherpa-onnx | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/meeting-transcript.zip) |
| [podcast-transcriber](skills/podcast-transcriber/SKILL.md) | Transcribe episodes already downloaded in Apple Podcasts | macOS, whisper.cpp | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/podcast-transcriber.zip) |
| [youtube-notes](skills/youtube-notes/SKILL.md) | Turn available captions into notes with clickable timestamps | Python, YouTube access | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/youtube-notes.zip) |
| [mouse-spaces](skills/mouse-spaces/SKILL.md) | Switch desktops with the middle button of a regular mouse | macOS, Swift, Accessibility | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/mouse-spaces.zip) |
| [mac-cleanup](skills/mac-cleanup/SKILL.md) | Measure disk use before moving selected items to the Trash | macOS, Bash | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/mac-cleanup.zip) |
| [sleep-timer](skills/sleep-timer/SKILL.md) | Schedule sleep and look for confirmation in the system log | macOS, pmset | [ZIP](https://github.com/alexlin519/claude-skills/releases/latest/download/sleep-timer.zip) |

**Switching from Claude Code to Codex?** [Agent Handoff](https://github.com/alexlin519/agent-handoff) shares an explicit, versioned note across tools. The session-handoff skill above reads Claude Code's existing local logs.

## Install just one

Inspect the linked instructions and source, then move the extracted skill folder under `~/.claude/skills/`. Keep any existing folder of the same name. Or use the installer from a clone.

```sh
git clone https://github.com/alexlin519/claude-skills.git
cd claude-skills
python3 kit.py list
python3 kit.py install skill-usage
```

The installer copies only listed files, refuses to overwrite a skill and never installs dependencies. Review the individual setup steps, then start Claude Code and type `/skill-usage`. Try “Show my token usage for the past seven days. Keep prompts out of the report.”

For the same report without Claude Code, run `python3 skills/skill-usage/usage.py --root "$HOME/.claude/projects" --days 7` from the clone.

## What leaves the machine?

- The two diagnostic scripts use only the Python standard library and make no network requests. Skill names and file paths can still be sensitive. Running a script through an AI client can send its output to that client's model.
- Transcription and embeddings may download models. YouTube notes requests public metadata and captions. Model weights and third-party tools come separately under their own terms.
- Invoke `/mouse-spaces`, `/mac-cleanup` and `/sleep-timer` explicitly. Review permissions and intended changes first. Mouse Spaces can set up a login agent, cleanup can move files to Trash and the sleep timer can interrupt work.

## How the tools are built

I use a short skill to describe the decisions, then put repeatable checks in code. For example, a model can suggest a related note, but [the quote checker](skills/obsidian-vault-index/vault_index.py) requires the actual words to occur in a different file.

Run `python3 -m unittest discover -s tests -v`, `python3 skills/skill-check/check.py skills` and `python3 kit.py pack dist` to test and build a fresh set of ZIPs. The tests use synthetic inputs. Hardware permissions, third-party models and online caption availability require separate checks.

[Report an issue](https://github.com/alexlin519/claude-skills/issues) with the skill name, OS, command and a small synthetic example. Keep logs, recordings and vault contents private.
