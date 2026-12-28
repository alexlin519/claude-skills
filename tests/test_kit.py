import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import kit

SKILLS = kit.ROOT / "skills"
CHECK = SKILLS / "skill-check/check.py"
USAGE = SKILLS / "skill-usage/usage.py"


class SkillTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)

    def call(self, *args, code=0):
        result = subprocess.run([sys.executable, *args], cwd=self.dest, text=True,
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_zip_install_parity(self):
        all_skills = {p.parent.name for p in SKILLS.glob("*/SKILL.md")}
        self.assertEqual(all_skills, set(kit.SKILLS))
        for name in kit.SKILLS:
            dest = kit.install(name, self.dest)
            with zipfile.ZipFile(io.BytesIO(kit.archive(name))) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(set(z.namelist()), {name + "/" + k for k in kit.files(name)})
                for member in z.namelist():
                    self.assertEqual((self.dest / member).read_bytes(), z.read(member))
                self.assertTrue((dest / "LICENSE").is_file())
        self.assertEqual(json.loads(self.call(CHECK, self.dest, "--json"))["findings"], [])

    def test_installer_refuses_overwrite(self):
        dst = kit.install("skill-check", self.dest)
        (dst / "SKILL.md").write_text("my changes")
        self.call(kit.ROOT / "kit.py", "install", "skill-check", "--dest", self.dest, code=1)
        self.assertEqual((dst / "SKILL.md").read_text(), "my changes")

    def test_demo_deduplicates_updates(self):
        folder = kit.install("skill-usage", self.dest)
        data = json.loads(self.call(folder / "usage.py", "--demo", "--json"))
        self.assertEqual((data["requests"], data["tokens"], data["duplicates"]), (4, 3260, 1))
        self.assertEqual([g["skill"] for g in data["groups"]], ["/review", "(subagent)", "/plan-sprint"])
        self.assertEqual(data["groups"][0]["tokens"], 320 + 1000 + 1000 + 380)
        self.assertNotIn("Plan the next sprint", str(data))

    def test_new_turn_and_malformed_lines(self):
        def event(mid):
            return {"type": "assistant", "timestamp": "2025-03-03T08:00:00+08:00",
                    "message": {"id": mid, "usage": {"cache_creation": {"ephemeral_1h_input_tokens": 5}}}}
        items = [{"type": "user", "message": {"content": "<command-name>/one</command-name>"}},
                 event("a"), {"type": "user", "message": {"content": "private prompt"}}, event("b")]
        (self.dest / "private.jsonl").write_text("\n".join(map(json.dumps, items)) + "\n{broken\n")
        result = json.loads(self.call(USAGE, "--root", self.dest, "--json"))
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["tokens"], 10)
        self.assertEqual({g["skill"] for g in result["groups"]}, {"/one", "(other)"})
        self.assertNotIn("private", str(result))

    def test_empty_skill_collection_is_not_a_pass(self):
        self.call(CHECK, self.dest, code=2)

    def test_skill_paths_and_budget(self):
        test = self.dest / "sample"
        test.mkdir()
        (test / "SKILL.md").write_text("---\nname: sample\ndescription: >\n  test\n---\n"
                                       "[missing](gone.md)\n[outside](../file)\n")
        issues = json.loads(self.call(CHECK, test, "--max-lines", "6", "--json", code=1))
        self.assertEqual(len(issues["findings"]), 3)

    def test_quote_must_exist_in_another_note(self):
        script = SKILLS / "obsidian-vault-index/vault_index.py"
        (self.dest / "log.md").write_text("One real sentence.")
        note = self.dest / "review.md"
        note.write_text("[[^^One real sentence.]]\n[[^^A made-up sentence.]]")
        result = json.loads(self.call(script, "verify", "--vault", self.dest, "--file", note, code=1))
        self.assertEqual([x["status"] for x in result["results"]], ["ok", "FABRICATED"])

    def test_invalid_skill_name_and_local_path(self):
        test = self.dest / "sample"
        test.mkdir()
        (test / "SKILL.md").write_text("---\nname: other\ndescription: test\n---\n/home/demo/work")
        issues = json.loads(self.call(CHECK, test, "--json", code=1))
        self.assertEqual(len(issues["findings"]), 2)

    def test_no_implicit_log_access(self):
        self.call(USAGE, code=2)
        self.call(USAGE, "--days", "-1", "--root", self.dest, code=2)
