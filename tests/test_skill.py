"""Tests for the skill, the rule, and how `install` gives them to each agent.

Everything happens in a temporary home folder. The commands in the skill are really run, in a real shell.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_git_details  # noqa: E402
from test_codex_hooks import approve  # noqa: E402
from test_swimlanes import ROOT, SCRIPT, swimlanes  # noqa: E402

BEGIN, END = "<!-- swimlanes:begin", "<!-- swimlanes:end -->"
LINKS = unittest.skipIf(os.name == "nt", "Windows needs extra permission to make a link")


class SkillTestCase(test_git_details.TestCase):
    """A clone and a home folder in which both agents have been used."""

    def setUp(self):
        super().setUp()
        self.clone = self.root / "my clone"
        self.clone.mkdir()
        shutil.copy(SCRIPT, self.clone)
        shutil.copytree(ROOT / "skills", self.clone / "skills")
        self.claude, self.codex = self.user_home / ".claude", self.user_home / ".codex"
        self.claude.mkdir()
        self.codex.mkdir()
        self.claude_md, self.agents_md = self.claude / "CLAUDE.md", self.codex / "AGENTS.md"
        self.skills = [self.user_home / folder / "skills" / "track-swimlanes" / "SKILL.md"
                       for folder in (".claude", ".agents")]

    def swimlanes(self, *arguments, fails=False):
        if arguments[0] == "doctor":
            approve(self.codex)  # the person's own step in Codex, which test_codex_hooks.py covers
        result = subprocess.run([sys.executable, str(self.clone / "swimlanes.py"), *arguments],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output = (result.stdout + result.stderr).decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(result.returncode, 1 if fails else 0, output)
        return output

    def files(self, backups=False):
        """Every file in the home folder, with its exact contents."""
        return {path.relative_to(self.user_home).as_posix(): path.read_bytes()
                for path in self.user_home.rglob("*") if path.is_file() and (backups or ".backup-" not in path.name)}

    def rules(self, path):
        return path.read_text(encoding="utf-8").count(BEGIN) if path.exists() else 0

    def link(self, path, target):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)


class InstallTests(SkillTestCase):
    @unittest.skipIf(os.name == "nt", "Windows keeps the full path")
    def test_the_rule_has_no_path_that_belongs_to_one_machine(self):
        moved = self.user_home / "src" / "dashboard"
        moved.parent.mkdir()
        self.clone = self.clone.rename(moved)
        self.swimlanes("install")
        rule = self.agents_md.read_text(encoding="utf-8")
        self.assertIn(" ~/src/dashboard/swimlanes.py", rule)
        self.assertNotIn(str(self.user_home), rule)
        self.assertIn(str(moved / "swimlanes.py"), self.skills[0].read_text(encoding="utf-8"))
        self.assertIn("Everything works", self.swimlanes("doctor"))

    def test_both_agents_get_both(self):
        output = self.swimlanes("install")
        for path in (*self.skills, self.claude_md, self.agents_md, self.claude / "settings.json"):
            self.assertTrue(path.exists(), path)
            self.assertIn(str(path), output)
        self.assertEqual(self.skills[0].read_bytes(), self.skills[1].read_bytes())
        for path in (self.skills[0], self.claude_md, self.agents_md):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("{{", text)
            self.assertIn("my clone/swimlanes.py", text)
            self.assertNotIn(b"\r", path.read_bytes())
        self.assertEqual((self.rules(self.claude_md), self.rules(self.agents_md)), (1, 1))
        self.assertIn("Everything works", self.swimlanes("doctor"))

    def test_installing_again_changes_nothing(self):
        self.claude_md.write_text("Be kind.\n", encoding="utf-8")
        self.swimlanes("install")
        before = self.files(backups=True)
        self.assertIn("already up to date", self.swimlanes("install"))
        self.assertEqual(self.files(backups=True), before)

    def test_everything_outside_the_block_is_kept(self):
        for text in ("Be kind.\n", "Be kind.", "Be kind.\n\n\n", "# Títulо 日本\r\n\r\nBe kind.\r\n", "\ufeffBe kind.\n", ""):
            with self.subTest(text=text):
                original = text.encode("utf-8")
                self.claude_md.write_bytes(original)
                self.swimlanes("install")
                installed = self.claude_md.read_bytes()
                self.assertTrue(installed.startswith(original))
                self.assertEqual(installed.count(b"\r\n"), installed.count(b"\n") if b"\r\n" in original else 0)
                backups = list(self.claude.glob("CLAUDE.md.backup-*"))
                self.assertIn(original, [path.read_bytes() for path in backups])
                self.swimlanes("uninstall")
                self.assertEqual(self.claude_md.read_bytes(), original)
                for path in backups:
                    path.unlink()

    def test_text_added_after_the_block_is_kept(self):
        self.agents_md.write_text("Before.\n", encoding="utf-8")
        self.swimlanes("install")
        with open(self.agents_md, "a", encoding="utf-8", newline="\n") as file:
            file.write("\nAfter.\n")
        rule = self.clone / "skills" / "global-rule.md"
        rule.write_text("A newer rule.\n", encoding="utf-8")
        self.assertIn("Updated the rule in: " + str(self.agents_md), self.swimlanes("install"))
        text = self.agents_md.read_text(encoding="utf-8")
        self.assertRegex(text, r"\ABefore\.\n\n<!-- swimlanes:begin.*\nA newer rule\.\n<!-- swimlanes:end -->\n\nAfter\.\n\Z")
        self.swimlanes("uninstall")
        self.assertEqual(self.agents_md.read_text(encoding="utf-8").split(), ["Before.", "After."])

    def test_an_agent_that_is_not_used_here_is_skipped(self):
        self.codex.rmdir()
        self.assertIn("Skipped Codex", self.swimlanes("install"))
        self.assertFalse(self.codex.exists() or self.skills[1].exists())
        self.assertIn("Everything works", self.swimlanes("doctor"))
        self.swimlanes("install", "--agent", "codex")
        self.assertTrue(self.agents_md.exists() and self.skills[1].exists())

    def test_only_the_hooks(self):
        self.swimlanes("install", "--hooks-only")
        self.assertEqual(set(self.files()), {".claude/settings.json", ".codex/hooks.json", ".codex/config.toml"})
        self.assertIn("Everything works", self.swimlanes("doctor", "--hooks-only"))
        self.assertIn("The skill is missing from", self.swimlanes("doctor", fails=True))
        self.swimlanes("install")
        self.swimlanes("uninstall", "--hooks-only")
        self.assertEqual(json.loads((self.claude / "settings.json").read_text(encoding="utf-8")), {})
        self.assertTrue(self.rules(self.claude_md) and self.skills[0].exists())

    def test_other_folders_can_be_chosen(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.root / "one"), "CODEX_HOME": str(self.root / "two")}):
            (self.root / "one").mkdir()
            (self.root / "two").mkdir()
            self.swimlanes("install")
        self.assertEqual([self.rules(self.root / "one" / "CLAUDE.md"), self.rules(self.root / "two" / "AGENTS.md")], [1, 1])
        self.assertTrue((self.root / "one" / "skills" / "track-swimlanes" / "SKILL.md").exists())
        self.assertFalse(self.claude_md.exists() or self.agents_md.exists())

    def test_codex_reads_its_override_file_first(self):
        override = self.codex / "AGENTS.override.md"
        override.write_text(" \n", encoding="utf-8")
        self.swimlanes("install")
        self.assertEqual((self.rules(override), self.rules(self.agents_md)), (0, 1))
        override.write_text("Only for today.\n", encoding="utf-8")
        self.assertIn(str(override), self.swimlanes("doctor", fails=True))
        self.swimlanes("install")
        self.assertEqual((self.rules(override), self.rules(self.agents_md)), (1, 0))

    def test_uninstall_removes_both(self):
        self.assertIn("are not installed", self.swimlanes("uninstall"))
        self.assertEqual(self.files(), {})
        self.swimlanes("install")
        other = self.skills[1].with_name("notes.txt")
        other.write_text("Mine", encoding="utf-8")
        output = self.swimlanes("uninstall")
        self.assertIn("Removed the skill: " + str(self.skills[0]), output)
        self.assertIn("Removed the rule from: " + str(self.agents_md), output)
        self.assertEqual(self.files(), {".claude/settings.json": b"{}\n", ".claude/CLAUDE.md": b"", ".codex/AGENTS.md": b"",
                                        ".codex/hooks.json": b"{}\n", ".codex/config.toml": b"",
                                        ".agents/skills/track-swimlanes/notes.txt": b"Mine"})
        self.assertFalse(self.skills[0].parent.exists())
        self.assertIn("are not installed", self.swimlanes("uninstall"))


class ImportTests(SkillTestCase):
    """CLAUDE.md can import Codex's file. Claude Code should still get the rule only once."""

    def check_once(self):
        self.swimlanes("install")
        self.assertEqual((self.rules(self.claude_md), self.rules(self.agents_md)), (0, 1))
        self.assertIn("Everything works", self.swimlanes("doctor"))

    def test_every_form_of_import(self):
        forms = ("@~/.codex/AGENTS.md", "@../.codex/AGENTS.md", "@" + self.agents_md.as_posix().replace(" ", "\\ "),
                 "Shared rules: @~/.codex/AGENTS.md and more", "```\nx\n```\n@~/.codex/AGENTS.md\n`y`")
        for form in forms:
            for exists in (True, False):
                with self.subTest(form=form, exists=exists):
                    text = "# Mine\n\n{}\n".format(form)
                    self.claude_md.write_bytes(text.encode("utf-8"))
                    self.agents_md.write_text("Be kind.\n", encoding="utf-8")
                    if not exists:
                        self.agents_md.unlink()
                    self.check_once()
                    self.assertEqual(self.claude_md.read_bytes(), text.encode("utf-8"))
                    self.swimlanes("uninstall")

    def test_an_import_through_other_files(self):
        shared = self.claude / "my notes" / "shared.md"
        shared.parent.mkdir()
        shared.write_text("@../../.codex/AGENTS.md @../CLAUDE.md @picture.png @missing.md", encoding="utf-8")
        (shared.parent / "picture.png").write_bytes(b"\x89PNG\xff")
        self.claude_md.write_text("@my\\ notes/shared.md\n", encoding="utf-8")
        self.check_once()

    def test_what_only_looks_like_an_import(self):
        for text in ("Edit `@~/.codex/AGENTS.md` there", "```\n@~/.codex/AGENTS.md\n```", "<!-- @~/.codex/AGENTS.md -->",
                     "me@~/.codex/AGENTS.md", "Read ~/.codex/AGENTS.md"):
            with self.subTest(text=text):
                self.claude_md.write_text(text + "\n", encoding="utf-8")
                self.swimlanes("install")
                self.assertEqual((self.rules(self.claude_md), self.rules(self.agents_md)), (1, 1))
                self.swimlanes("uninstall")

    def test_an_import_that_is_added_later(self):
        self.swimlanes("install")
        text = self.claude_md.read_text(encoding="utf-8")
        self.claude_md.write_text("@~/.codex/AGENTS.md\n\n" + text, encoding="utf-8")
        self.assertIn(str(self.claude_md), self.swimlanes("doctor", fails=True))
        self.check_once()

    def test_a_rule_that_was_moved_to_an_imported_file_is_updated_there(self):
        self.swimlanes("install", "--agent", "claude")
        shared = self.claude_md.rename(self.claude / "shared.md")
        self.claude_md.write_text("@shared.md\n", encoding="utf-8")
        self.swimlanes("install", "--agent", "claude")
        self.assertEqual((self.rules(self.claude_md), self.rules(shared), self.rules(self.agents_md)), (0, 1, 0))

    def test_uninstalling_one_agent_leaves_the_other(self):
        self.claude_md.write_text("@~/.codex/AGENTS.md\n", encoding="utf-8")
        self.agents_md.write_text("Be kind.\n", encoding="utf-8")
        self.swimlanes("install")
        self.assertIn("Claude Code still reads the rule in", self.swimlanes("uninstall", "--agent", "claude"))
        self.assertEqual([path.exists() for path in self.skills], [False, True])
        self.swimlanes("install")
        self.swimlanes("uninstall", "--agent", "codex")
        self.assertEqual([path.exists() for path in self.skills], [True, False])
        self.assertEqual((self.rules(self.claude_md), self.rules(self.agents_md)), (1, 0))
        self.swimlanes("uninstall")
        self.assertEqual(self.claude_md.read_text(encoding="utf-8"), "@~/.codex/AGENTS.md\n")


@LINKS
class LinkTests(SkillTestCase):
    def test_a_link_into_another_repo_that_is_also_imported(self):
        """Codex's file is a link to a file in some repo, and Claude Code imports the link."""
        real = self.root / "dotfiles" / "agents" / "everyone.md"
        real.parent.mkdir(parents=True)
        real.write_text("# Everyone\n\nBe kind.\n", encoding="utf-8")
        real.chmod(0o644)
        self.link(self.agents_md, real)
        self.claude_md.write_text("@~/.codex/AGENTS.md\n\nOnly for Claude.\n", encoding="utf-8")
        before = self.files()
        output = self.swimlanes("install")
        self.assertIn("(a link to {})".format(real), output)
        self.assertIn("Claude Code reads the rule in " + str(self.agents_md), output)
        self.assertTrue(self.agents_md.is_symlink())
        self.assertEqual((self.rules(real), self.rules(self.claude_md)), (1, 0))
        self.assertEqual(real.stat().st_mode & 0o777, 0o644)
        self.assertEqual(os.listdir(real.parent), ["everyone.md"])  # the backup isn't in the repo
        self.assertEqual(len(list(self.codex.glob("AGENTS.md.backup-*"))), 1)
        self.assertIn("already up to date", self.swimlanes("install"))
        self.assertIn("Everything works", self.swimlanes("doctor"))
        self.swimlanes("uninstall")
        self.assertTrue(self.agents_md.is_symlink())
        after = self.files()
        self.assertEqual({name: after[name] for name in before}, before)

    def test_one_file_that_is_a_link_to_the_other(self):
        self.agents_md.write_text("Be kind.\n", encoding="utf-8")
        self.link(self.claude_md, self.agents_md)
        self.swimlanes("install")
        self.assertTrue(self.claude_md.is_symlink())
        self.assertEqual(self.rules(self.agents_md), 1)
        self.swimlanes("uninstall")
        self.assertEqual(self.agents_md.read_text(encoding="utf-8"), "Be kind.\n")

    def test_a_link_to_a_file_that_does_not_exist_yet(self):
        real = self.root / "dotfiles" / "agents.md"
        self.link(self.agents_md, real)
        self.claude_md.write_text("@~/.codex/AGENTS.md\n", encoding="utf-8")
        self.swimlanes("install")
        self.assertEqual((self.rules(real), self.rules(self.claude_md)), (1, 0))

    def test_skill_folders_that_are_one_folder(self):
        self.skills[1].parent.parent.mkdir(parents=True)
        self.link(self.claude / "skills", self.user_home / ".agents" / "skills")
        self.assertEqual(self.swimlanes("install").count("Added the skill"), 1)
        self.assertIn("already up to date", self.swimlanes("install"))
        self.swimlanes("uninstall", "--agent", "claude")
        self.assertTrue(self.skills[1].exists())  # Codex still uses it
        self.assertEqual(self.swimlanes("uninstall").count("Removed the skill"), 1)

    def test_a_link_to_the_clone_is_not_written_through(self):
        source = self.clone / "skills" / "track-swimlanes"
        before = (source / "SKILL.md").read_bytes()
        self.link(self.skills[0].parent, source)
        self.assertIn("Move it away", self.swimlanes("install", fails=True))
        self.swimlanes("uninstall")
        self.assertEqual((source / "SKILL.md").read_bytes(), before)


class ProblemTests(SkillTestCase):
    def test_nothing_changes_if_something_is_in_the_way(self):
        def write(path, content):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        for path, content, message in (
                (self.skills[0], b"---\nname: track-swimlanes\n---\nMy own skill", "Move it away"),
                (self.claude_md, BEGIN.encode() + b" -->\nHalf a block", "without its partner"),
                (self.agents_md, END.encode(), "without its partner"),
                (self.agents_md, (BEGIN + " -->\nMine\n" + BEGIN + " -->\n" + END).encode(), "without its partner"),
                (self.agents_md, b"\xff\xfeB\x00", "isn't valid UTF-8")):
            with self.subTest(path=path.name, content=content):
                write(path, content)
                before = self.files(backups=True)
                self.assertIn(message, self.swimlanes("install", fails=True))
                self.assertIn(message, self.swimlanes("doctor", fails=True))
                self.assertEqual(self.files(backups=True), before)
                path.unlink()
        write(self.skills[0], b"My own skill")
        self.swimlanes("uninstall")
        self.assertEqual(self.skills[0].read_bytes(), b"My own skill")

    def test_the_marks_can_be_mentioned_in_a_sentence(self):
        text = "The block from `{} -->` to `{}` is generated.\n".format(BEGIN, END)
        self.claude_md.write_text(text, encoding="utf-8")
        self.swimlanes("install")
        self.swimlanes("uninstall")
        self.assertEqual(self.claude_md.read_text(encoding="utf-8"), text)

    def test_doctor_reports_what_is_out_of_date(self):
        self.swimlanes("install")
        with open(self.clone / "skills" / "track-swimlanes" / "SKILL.md", "a", encoding="utf-8") as file:
            file.write("\nSomething new.\n")
        output = self.swimlanes("doctor", fails=True)
        for path in self.skills:
            self.assertIn("The skill is out of date in {}. Run: swimlanes.py install".format(path), output)
        self.clone = self.clone.rename(self.root / "moved")
        self.assertIn("The rule is out of date in " + str(self.agents_md), self.swimlanes("doctor", fails=True))
        self.swimlanes("install")
        self.assertIn("moved/swimlanes.py", self.agents_md.read_text(encoding="utf-8"))
        self.assertIn("Everything works", self.swimlanes("doctor"))

    def test_a_clone_without_the_skill_is_reported(self):
        shutil.rmtree(self.clone / "skills")
        self.assertIn("The clone has no", self.swimlanes("install", fails=True))
        self.assertEqual(self.files(), {})
        self.swimlanes("install", "--hooks-only")


def shells():
    """The shells to run the skill's examples in: {language: command}."""
    found = {"sh": shutil.which("sh")}
    if os.name == "nt":  # `bash` on the PATH can be the Linux one, so use the one that comes with git
        git = Path(shutil.which("git") or "git").resolve()
        found["sh"] = next((str(folder / "bin" / "bash.exe") for folder in git.parents
                            if (folder / "bin" / "bash.exe").is_file()), None)
    found["powershell"] = shutil.which("powershell") or shutil.which("pwsh")
    return found


@unittest.skipUnless(shutil.which("git"), "needs git")
class TextTests(SkillTestCase):
    """What the skill and the rule say, as installed."""

    def setUp(self):
        super().setUp()
        self.swimlanes("install")
        self.skill = self.skills[0].read_text(encoding="utf-8")
        self.rule = swimlanes.RULE_BLOCK.search(self.agents_md.read_text(encoding="utf-8")).group()
        self.count = 0

    def run_example(self, language, code):
        """Run an example in a session with a prompt, a reply and a second prompt. Returns the session's id."""
        self.count += 1
        session = "session-{}".format(self.count)
        self.prompt("Goal {}".format(self.count), session)
        self.handoff("Reply", session)
        self.prompt("Follow-up", session)
        name = self.lanes()[-1]["swimlaneName"]
        for word, value in (("SESSION", session), ("NAME", name), ("HASH", self.hash),
                            ("REPO_FOLDER", '"{}"'.format(self.repo.as_posix()))):
            code = re.sub(r"\b{}\b".format(word), lambda match: value, code)
        command = [shells()[language], "-c", code]
        if language == "powershell":
            command[1:] = ["-NoProfile", "-NonInteractive", "-Command", code]
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=str(self.root))
        self.assertEqual((result.returncode, result.stderr), (0, b""), code)
        return session

    def make_repo(self):
        self.repo = self.root / "a shop"
        self.repo.mkdir()

        def git(*arguments):
            return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Sam", "-c", "user.email=sam@example.com",
                                   "-c", "commit.gpgsign=false", *arguments], check=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL).stdout.decode().strip()
        git("init")
        git("commit", "--allow-empty", "-m", "Start")
        self.hash = git("rev-parse", "HEAD")

    def test_every_command_works(self):
        self.make_repo()
        self.answers({test_git_details.PR: test_git_details.OPEN})
        opened = self.root / "opened.txt"
        browser = self.root / "browser.py"
        browser.write_text("import sys, pathlib\npathlib.Path(sys.argv[1]).write_text(sys.argv[2])", encoding="utf-8")
        words = [Path(word).as_posix() for word in (sys.executable, browser, opened)]
        self.start(mock.patch.dict(os.environ, {"BROWSER": " ".join('"%s"' % word for word in words) + " %s"}))
        examples = [(language, textwrap.dedent(code)) for language, code in
                    re.findall(r"^ *```(\w+)\n(.*?)^ *```$", self.skill, re.M | re.S)]
        start = re.search(r"Its command is `([^`]+)`", self.rule).group(1)
        examples += [("sh", code) for code in re.findall("`({} [^`]+)`".format(re.escape(start)), self.rule)]
        self.assertGreater(len(examples), 15)
        self.assertEqual({language for language, _ in examples}, {"sh", "powershell"})
        commands, stored = set(), []
        for language, code in examples:
            if not shells()[language]:
                print("\nNo {} here, so its example wasn't run".format(language), file=sys.stderr)
                continue
            session = self.run_example(language, code)
            commands.update(re.findall(r"swimlanes\.py[\"']? ([a-z-]+)", code))
            if "--stdin" in code:
                stored += [node for lane in self.lanes() for node in lane["nodes"] if lane["sessions"][0]["id"] == session][-1:]
        self.assertEqual(commands, {"update", "refresh", "new-lane", "show", "done", "reopen", "list", "open", "prompt",
                                    "handoff", "--help"})
        for node in stored:
            self.assertEqual((node["goal"], node["workCompleted"]), ('Fix the "expired" error', ["Kept `$HOME` as typed"]))
        self.assertTrue(stored)
        nodes = [node for lane in self.lanes() for node in lane["nodes"]]
        self.assertEqual([node["commits"][0]["hash"] for node in nodes if node["commits"]], [self.hash])
        self.assertEqual([node["prs"][0]["branch"] for node in nodes if node["prs"]], ["fix"])
        self.assertIn("THE PROMPT", [node["promptOrInstructions"] for node in nodes])
        self.assertIn("YOUR REPLY", [node["promptOrInstructions"] for node in nodes])
        self.assertEqual([lane["status"] for lane in self.lanes()].count("done"), 2)  # the skill's and the rule's
        self.assert_consistent()

    def test_a_turn_that_no_prompt_started_keeps_the_goal(self):
        self.update(goal="Check the release")
        self.handoff("Started them.")
        section = self.skill.split("### A turn that no prompt started")[1].split("###")[0]
        code = re.search(r"```sh\n(.*?)```", section, re.S).group(1)
        self.assertNotIn("goal", code)
        self.update(workCompleted=["The full test run passed"])
        self.assertEqual([(node["goal"], node["workCompleted"]) for node in self.nodes()],
                         [("Check the release", ["The full test run passed"]), ("Started them.", [])])

    def test_the_skill_can_be_loaded(self):
        head = re.match(r"---\nname: track-swimlanes\ndescription: (.+)\n---\n", self.skill)
        self.assertTrue(head)
        self.assertLessEqual(len(head.group(1)), 1024)
        self.assertNotIn(": ", head.group(1))  # would need quoting in YAML
        self.assertLess(len(self.skill.split("\n")), 300)

    def test_the_rule_is_short(self):
        self.assertLessEqual(len([line for line in self.rule.split("\n")[1:-1] if line.strip()]), 10)
        self.assertNotIn("@", self.rule)  # Claude Code would take it for an import

    def test_the_done_prompt_names_this_skill(self):
        page = (ROOT / "starter" / "swimlanes.html").read_text(encoding="utf-8")
        self.assertIn(swimlanes.DONE_LINE + "${name}\n\nUse your track-swimlanes skill", page)
        for text in (self.skill, self.rule):
            self.assertIn(swimlanes.DONE_LINE.strip(), text)

    def test_the_examples_are_not_for_this_machine(self):
        for path in (ROOT / "skills").rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            self.assertIn(swimlanes.COMMAND_MARK, text)
            self.assertNotRegex(text, r"/Users/|/home/|C:\\")


if __name__ == "__main__":
    unittest.main()
