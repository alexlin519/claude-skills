---
name: skill-check
description: Check an agent skill or collection before sharing. Find broken local references, mismatched names, oversized instructions and machine-specific home paths. 检查技能目录、断链和本机路径。
---

# Skill check

Use the bundled `check.py` with Python 3.9+. Scan only the requested skill or collection. Never run code contained in a skill being inspected.

1. Run `python3 check.py "/path/to/skills"`. Add `--json` to parse findings. Exit status 0 means no findings, 1 means review findings, and 2 means a usage error.
2. Report affected skills and the smallest fix for each issue. Keep personal paths out of shared reports. Only edit files when requested.
3. If making repairs, re-run the same check and report remaining findings.

The default 250-line budget is adjustable with `--max-lines`. The checker reads a single SKILL.md or one level of non-hidden child skills containing that file. It skips linked child directories and folders beginning with an underscore. It handles simple front matter, inline Markdown links and backticked resource paths. It does not parse full YAML or Markdown, check remote links, inspect executable code or certify a skill as safe.
