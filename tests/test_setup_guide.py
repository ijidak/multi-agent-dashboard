"""Follow SETUP.md in an empty home folder. Run it with: python3 -m unittest tests/test_setup_guide.py

The commands come from the guide itself, so a change there is tested here. Only one thing is different: git
gets the project from this folder, not from GitHub, so that the version being tested is the one that is used.
See architecture/adrs/0016-the-setup-guide-is-a-test.md
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_codex_hooks import approve  # noqa: E402
from test_skill import shells  # noqa: E402
from test_swimlanes import ROOT, swimlanes  # noqa: E402

GUIDE = (ROOT / "SETUP.md").read_text(encoding="utf-8")
ADDRESS = "https://github.com/ijidak/multi-agent-dashboard.git"
WINDOWS = os.name == "nt"
LOOK, SET_UP, TRY, OTHER_AGENT = "1. Look, without changing anything", "4. Set it up", "6. Try it", "Connect another agent"
BY_HAND, UPDATE, BACK_UP, MOVE = "Set it up by hand", "Update", "Back up", "Move the clone"
NEW_MACHINE, UNINSTALL = "Move the history to a new machine", "Uninstall"


def sections():
    """{heading: its own text, up to the next heading of any level}."""
    parts = re.split(r"^#{1,4} (.+)\n", re.sub(r"^( *```\w*\n)(.*?)(^ *```$)", hide, GUIDE, flags=re.M | re.S), flags=re.M)
    return {heading: text.replace("\0", "#") for heading, text in zip(parts[1::2], parts[2::2])}


def hide(block):
    return block[1] + block[2].replace("#", "\0") + block[3]  # a comment in an example isn't a heading


def examples(heading, language):
    return [textwrap.dedent(code) for code in
            re.findall(r"^ *```%s\n(.*?)^ *```$" % language, sections()[heading], re.M | re.S)]


def ways():
    """The shells to follow the guide in: (language, program)."""
    if not WINDOWS:
        return [("sh", "/bin/sh")] + [("sh", shell) for shell in ("/bin/bash", "/bin/zsh") if os.path.exists(shell)]
    return [("powershell", shell) for shell in ("powershell", "pwsh") if shutil.which(shell)] + [("sh", shells()["sh"])]


class Machine:
    """A home folder, and a shell in it. `agents` are the ones that have been used there."""

    def __init__(self, test, folder, way, agents=("claude", "codex")):
        self.test, self.folder, (self.language, self.shell) = test, folder, way
        self.home = folder / "Zoë Smith"
        self.home.mkdir(parents=True)
        self.claude, self.codex = self.home / ".claude", self.home / ".codex"
        for agent in agents:
            (self.home / ("." + agent)).mkdir()
        self.clone, self.data = self.home / "git" / "multi-agent-dashboard", self.home / "agent-swimlanes"
        self.make_origin()
        self.opened = folder / "opened.txt"
        browser = folder / "browser.py"
        browser.write_text("import sys, pathlib\npathlib.Path(sys.argv[1]).write_text(sys.argv[2])", encoding="utf-8")
        words = [Path(word).as_posix() for word in (sys.executable, browser, self.opened)]
        self.environment = {
            name: value for name, value in os.environ.items()
            if name not in ("SWIMLANES_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME", "CLAUDE_PROJECT_DIR")}
        self.environment.update({
            "HOME": str(self.home), "USERPROFILE": str(self.home), "PYTHONDONTWRITEBYTECODE": "1",
            "BROWSER": " ".join('"%s"' % word for word in words) + " %s", "CLAUDE_CODE_ENTRYPOINT": "cli",
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "url.{}.insteadOf".format(self.origin.as_posix()),
            "GIT_CONFIG_VALUE_0": ADDRESS})
        if not WINDOWS:  # so that the guide's python3 is the Python these tests run with
            python = folder / "bin" / "python3"
            python.parent.mkdir()
            python.write_text('#!/bin/sh\nexec "{}" "$@"\n'.format(sys.executable), encoding="utf-8")
            python.chmod(0o755)
            self.environment["PATH"] = "{}:{}".format(python.parent, self.environment["PATH"])

    def make_origin(self):
        """A repository with this folder's files, in place of the one on GitHub."""
        self.origin = self.folder / "origin"
        names = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                               check=True, stdout=subprocess.PIPE).stdout.decode("utf-8").split("\0")
        for name in filter(None, names):
            if (ROOT / name).is_file():
                (self.origin / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / name, self.origin / name)
        self.git("init", "-q")
        self.commit()

    def git(self, *arguments):
        subprocess.run(["git", "-C", str(self.origin), "-c", "user.name=Sam", "-c", "user.email=sam@example.com",
                        "-c", "commit.gpgsign=false", *arguments], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Change")

    def run(self, code, problems=0, check=True):
        """Run an example from the guide. `problems` is how many `doctor` should find in it."""
        if self.language == "powershell":
            code = "$ErrorActionPreference = 'Stop'\n" + code + "\nexit $LASTEXITCODE"
            command = [self.shell, "-NoProfile", "-NonInteractive", "-Command", code]
        else:
            if WINDOWS:
                code = code.replace("python3 ~", "py -3 ~")  # as the guide says for Git Bash
            command = [self.shell, "-c", ("set -e\n" if check else "") + code]
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                cwd=str(self.home), env=self.environment)
        output = result.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
        if check:
            self.test.assertEqual(result.returncode, 1 if problems else 0, code + "\n" + output)
            self.test.assertEqual(output.count("PROBLEM "), problems, output)
        return output

    def follow(self, heading, problems=0, check=True, add=""):
        """Run every example under a heading. `add` goes at the end of the `install` command."""
        output = ""
        for number, code in enumerate(examples(heading, self.language)):
            code = re.sub(r"(swimlanes\.py\"? install)$", lambda match: match[1] + add, code, flags=re.M)
            output += self.run(code, problems if re.search(r'swimlanes\.py"? doctor', code) else 0, check)
        return output

    def command(self, name):
        """A command from step 4, such as `doctor`."""
        code, = [code for code in examples(SET_UP, self.language) if re.search(r'swimlanes\.py"? ' + name, code)]
        return code

    def approve(self):
        approve(self.codex)  # what a person does in step 5. An agent never does this

    def files(self):
        """Every file in the home folder, except what PowerShell and Apple's Python put in it when they start."""
        found = {path.relative_to(self.home).as_posix(): path for path in self.home.rglob("*") if path.is_file()}
        return {name: path.read_bytes() for name, path in found.items() if name.split("/")[0] not in ("AppData", "Library")}

    def lanes(self, page=None):
        text = (page or self.data / "swimlanes.html").read_text(encoding="utf-8")
        body = re.search(r'<script type="application/x-ndjson" id="swimlane-data">(.*?)</script', text, re.S).group(1)
        return [json.loads(line) for line in body.split("\n") if line.strip()]

    def turn(self, agent, prompt, reply):
        """One turn: start the installed hooks as the agent does, and run the command they give it."""
        settings = json.loads((self.claude / "settings.json" if agent == "claude" else self.codex / "hooks.json")
                              .read_text(encoding="utf-8"))
        session = self.folder / "session.jsonl"
        session.write_text(json.dumps({"type": "session_meta", "payload": {
            "originator": "codex-tui", "source": "vscode", "thread_source": "user"}}) + "\n", encoding="utf-8")
        for name, fields in (("UserPromptSubmit", {"prompt": prompt}), ("Stop", {"last_assistant_message": reply})):
            handler = settings["hooks"][name][-1]["hooks"][0]
            command = [handler["command"], *handler["args"]] if agent == "claude" else \
                'cmd.exe /C "{}"'.format(handler["command"]) if WINDOWS else ["/bin/sh", "-lc", handler["command"]]
            event = dict(fields, hook_event_name=name, session_id=agent + "-1", transcript_path=str(session),
                         cwd=str(self.home))
            result = subprocess.run(command, input=json.dumps(event).encode("utf-8"), stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, cwd=str(self.home), env=self.environment)
            self.test.assertEqual((result.returncode, result.stderr), (0, b""), command)
            if name == "UserPromptSubmit":
                note = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
                self.run(next(line for line in note.split("\n") if " update " in line).replace(
                    "THIS PROMPT'S GOAL", prompt))


@unittest.skipUnless(shutil.which("git"), "needs git")
class FollowTests(unittest.TestCase):
    def machine(self, way, **settings):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.clean_up, folder)
        return Machine(self, Path(folder.name).resolve(), way, **settings)

    def clean_up(self, folder):
        for path in Path(folder.name).rglob("*"):  # git's files are read-only, and Windows won't delete those
            if WINDOWS and path.is_file():
                path.chmod(0o666)
        folder.cleanup()

    def test_from_an_empty_home_folder_to_uninstall(self):
        for way in ways():
            with self.subTest(shell=way[1]):
                self.follow_everything(self.machine(way))

    def follow_everything(self, machine):
        before = machine.files()
        look = machine.follow(LOOK, check=False)
        self.assertIn("git version", look)
        self.assertRegex(look, r"Python 3\.")
        self.assertIn(".codex", look)
        self.assertEqual(machine.files(), before)

        output = machine.follow(SET_UP, problems=1)
        self.assertIn("Your turns are recorded as: Sam", output)
        self.assertIn("Nothing is recorded until you approve the hooks", output)
        machine.approve()
        self.assertIn("Everything works", machine.run(machine.command("doctor")))

        for agent in ("claude", "codex"):
            machine.turn(agent, "Fix the login bug", "Fixed. Please try it.")
        lanes = machine.lanes()
        self.assertEqual([lane["sessions"][0]["surface"] for lane in lanes], ["Claude Code CLI", "Codex CLI"])
        for lane in lanes:
            self.assertEqual([(node["promptOrInstructions"], node["workCompleted"]) for node in lane["nodes"]],
                             [("Fix the login bug", ["WHAT YOU COMPLETED"]), ("Fixed. Please try it.", [])])
        self.assertIn("Fix the login bug", machine.follow(TRY))
        self.assertIn("agent-swimlanes/swimlanes.html", machine.opened.read_text(encoding="utf-8"))
        self.assertIn("Everything works", machine.run(machine.command("doctor")))

        self.check_another_agent(machine)
        self.check_update(machine)
        machine.follow(BACK_UP)
        backup, = (machine.home / "swimlanes-backups").glob("swimlanes-20??-??-??.html")
        self.assertEqual(machine.lanes(backup), machine.lanes())

        self.assertIn("has changed since you approved it", machine.follow(MOVE, problems=1))
        machine.approve()
        (machine.home / "multi-agent-dashboard").rename(machine.clone)
        machine.run(machine.command("install"))

        lanes = machine.lanes()
        output = machine.follow(UNINSTALL)
        self.assertIn("Removed the rule from", output)
        self.assertEqual(machine.lanes(), lanes)
        left = {name: text for name, text in machine.files().items() if ".backup-" not in name
                and name.startswith((".claude", ".codex", ".agents"))}
        self.assertNotIn("swimlane_hook", str(left))
        self.assertNotIn("writable_roots", str(left))
        self.assertFalse([name for name in left if "track-swimlanes" in name])

    def check_another_agent(self, machine):
        machine.follow(OTHER_AGENT)
        lane = machine.lanes()[-1]
        self.assertEqual(lane["sessions"], [{"agent": "Gemini", "surface": "Gemini CLI", "id": "SESSION"}])
        self.assertEqual([(node["goal"], node["promptOrInstructions"], node["workCompleted"]) for node in lane["nodes"]], [
            ("Fix the login bug", "Fix the login bug", ["Fixed the expired token check"]),
            ("Try logging in", "Fixed. Please try logging in.", [])])

    def check_update(self, machine):
        """A newer page and skill have to arrive, with the history as it was."""
        for name in ("starter/swimlanes.html", "skills/track-swimlanes/SKILL.md"):
            with open(machine.origin / name, "a", encoding="utf-8", newline="\n") as file:
                file.write("<!-- newer -->\n")
        machine.commit()
        lanes = machine.lanes()
        self.assertIn("Everything works", machine.follow(UPDATE))
        self.assertEqual(machine.lanes(), lanes)
        for path in (machine.data / "swimlanes.html", machine.claude / "skills" / "track-swimlanes" / "SKILL.md"):
            self.assertIn("<!-- newer -->", path.read_text(encoding="utf-8"))

    def test_saying_no_to_the_sandbox_change(self):
        self.assertIn("add `--keep-codex-sandbox`", sections()[SET_UP])
        machine = self.machine(ways()[0])
        machine.follow(SET_UP, problems=1, add=" --keep-codex-sandbox")
        self.assertFalse((machine.codex / "config.toml").exists())
        machine.approve()
        output = machine.run(machine.command("doctor"))
        self.assertIn("Optional: ", output)
        self.assertIn("Everything works", output)
        self.check_update(machine)
        machine.turn("codex", "Fix the login bug", "Fixed.")
        self.assertEqual(len(machine.lanes()), 1)
        self.assertNotIn("writable_roots", (machine.codex / "config.toml").read_text(encoding="utf-8"))

    def test_one_agent(self):
        for agent, other in (("claude", ".codex"), ("codex", ".claude")):
            machine = self.machine(ways()[0], agents=(agent,))
            self.assertIn("Skipped", machine.follow(SET_UP, problems=int(agent == "codex")))
            machine.approve()
            self.assertIn("Everything works", machine.run(machine.command("doctor")))
            self.assertFalse((machine.home / other).exists())

    def test_neither_agent(self):
        machine = self.machine(ways()[0], agents=())
        for code in examples(SET_UP, machine.language):
            if code != machine.command("install"):
                output = machine.run(code)
        self.assertIn("Everything works", output)
        self.check_another_agent(machine)
        self.assertEqual({name.split("/")[0] for name in machine.files()}, {"git", "agent-swimlanes"})

    def test_setting_it_up_by_hand(self):
        machine = self.machine(ways()[-1])
        clone, init, _, doctor = examples(SET_UP, machine.language)
        machine.run(clone)
        machine.run(init)
        machine.follow(BY_HAND)
        made = machine.home / "swimlanes-by-hand"
        self.assertEqual(sorted(path.name for path in made.iterdir()), ["hooks.json", "settings.json"])
        self.assertEqual(list(machine.claude.iterdir()) + list(machine.codex.iterdir()), [])

        entries = json.loads((made / "settings.json").read_text(encoding="utf-8"))
        python = entries["hooks"]["Stop"][0]["hooks"][0]["command"]
        shown, = examples(BY_HAND, "json")
        if not WINDOWS:
            shown = shown.replace("PYTHON", python).replace("CLONE", str(machine.clone))
            self.assertEqual(json.loads(shown), entries)
        for name, target in (("settings.json", machine.claude), ("hooks.json", machine.codex)):
            shutil.copy(made / name, target)
        toml, = examples(BY_HAND, "toml")
        (machine.codex / "config.toml").write_text(
            toml.replace('"/home/sam/agent-swimlanes"', json.dumps(str(machine.data), ensure_ascii=False)), encoding="utf-8")

        words = [python, "-3"] if WINDOWS else [python]
        for folder in (machine.claude, machine.home / ".agents"):
            path = folder / "skills" / "track-swimlanes" / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_bytes(self.filled("track-swimlanes/SKILL.md", swimlanes.command_start(words, machine.clone))
                             .encode("utf-8"))
        begin, end = re.search(r"^```\n(<!--.*)\n(<!--.*)\n```$", sections()[BY_HAND], re.M).groups()
        start = swimlanes.command_start(words, machine.clone) if WINDOWS else python + " ~/git/multi-agent-dashboard/swimlanes.py"
        for path in (machine.claude / "CLAUDE.md", machine.codex / "AGENTS.md"):
            path.write_text("{}\n{}{}\n".format(begin, self.filled("global-rule.md", start), end), encoding="utf-8")
        machine.approve()
        output = machine.run(doctor)
        self.assertIn("Everything works", output)
        self.assertNotIn("Optional", output)
        self.assertIn("already up to date", machine.run(machine.command("install")))
        machine.follow(UNINSTALL)
        self.assertNotIn("swimlane_hook", (machine.claude / "settings.json").read_text(encoding="utf-8"))

    def filled(self, name, start):
        text = (ROOT / "skills" / name).read_text(encoding="utf-8")
        self.assertIn("{{swimlanes}}", text)
        return text.replace("{{swimlanes}}", start)

    def test_moving_the_history_to_a_new_machine(self):
        way = ways()[0]
        old, new = self.machine(way), self.machine(way)
        for machine in (old, new):
            for code in examples(SET_UP, machine.language)[:2]:
                machine.run(code)
        old.follow(OTHER_AGENT)
        old.follow(BACK_UP)
        backup, = (old.home / "swimlanes-backups").iterdir()
        shutil.copy(backup, new.home / "swimlanes.html")
        check, move = examples(NEW_MACHINE, new.language)
        self.assertIn("No swimlanes", new.run(check))
        self.assertIn("Fix the login bug", new.run(move))
        self.assertEqual(new.lanes(), old.lanes())
        new.run(new.command("install"))
        new.turn("claude", "Carry on", "Done.")
        self.assertEqual(len(new.lanes()), 2)


class TextTests(unittest.TestCase):
    def test_every_example_is_for_both_kinds_of_shell_and_is_run_above(self):
        found = {heading: (len(examples(heading, "sh")), len(examples(heading, "powershell"))) for heading in sections()}
        self.assertEqual({heading: counts for heading, counts in found.items() if any(counts)}, {
            LOOK: (1, 1), SET_UP: (4, 4), TRY: (2, 2), OTHER_AGENT: (1, 1), BY_HAND: (1, 1), UPDATE: (1, 1), BACK_UP: (1, 1),
            MOVE: (1, 1), NEW_MACHINE: (2, 2), UNINSTALL: (1, 1)})

    def test_links_lead_somewhere(self):
        for name in ("SETUP.md", "README.md"):
            for file, place in re.findall(r"\]\((?!https?:)([^)#]*)(?:#([^)]*))?\)", (ROOT / name).read_text(encoding="utf-8")):
                target = ROOT / (file or name)
                self.assertTrue(target.exists(), (name, file))
                if place:
                    headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
                    self.assertIn(place, [re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-") for heading in headings])

    def test_the_permission_rule_is_valid_and_only_shown(self):
        rule, = examples("Known limits", "json")
        self.assertEqual(list(json.loads(rule)["permissions"]), ["allow"])
        self.assertIn("don't add it for them", re.sub(r"\s+", " ", sections()["Known limits"]))

    def test_messages_that_the_guide_quotes_are_real(self):
        source = re.sub(r"\"\s*\n\s*\"", "", (ROOT / "swimlanes.py").read_text(encoding="utf-8"))
        rows = re.findall(r"^\| (`(?:doctor|install|open)`.*?) \|", sections()["Common problems"], re.M)
        quotes = [quote for row in rows for quote in re.findall(r'"([^"]+)"', row)]
        self.assertGreater(len(quotes), 5)
        for quote in quotes:
            if not quote.startswith("Skipped"):  # the agent's name is filled in
                self.assertIn(quote, source)


if __name__ == "__main__":
    unittest.main()
