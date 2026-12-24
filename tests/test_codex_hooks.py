"""Tests for recording Codex. Run them with: python3 -m unittest discover -s tests

The sample events and session lines have the fields that Codex 0.179 and 0.180 wrote in real terminal
sessions, cut down. The tests use temporary folders and never touch ~/.codex or ~/agent-swimlanes.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

try:
    import tomllib
except ImportError:  # Python 3.10 or earlier
    tomllib = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_swimlanes  # noqa: E402
from test_swimlanes import ROOT, SCRIPT, swimlanes  # noqa: E402

CODEX = swimlanes.HOOK_AGENTS["codex"]
IDE = "# Context from my IDE setup:\n\n## Active file: src/lib.rs\n\n## Open tabs:\n- lib.rs: src/lib.rs\n\n"


def approve(codex, *events):
    """Write what Codex writes to config.toml when the person approves the hooks in /hooks."""
    hooks, config = codex / "hooks.json", codex / "config.toml"
    if not hooks.exists():
        return
    lines = []
    for event, groups in json.loads(hooks.read_text(encoding="utf-8")).get("hooks", {}).items():
        for number, group in enumerate(groups):
            if event in (events or CODEX.events):
                text = json.dumps({"event_name": CODEX.events[event], "hooks": [{"async": False, **group["hooks"][0]}]},
                                  ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                lines += ["", "[hooks.state.{}]".format(json.dumps("{}:{}:{}:0".format(hooks, CODEX.events[event], number))),
                          'trusted_hash = "sha256:{}"'.format(swimlanes.hashlib.sha256(text.encode("utf-8")).hexdigest())]
    before = config.read_text(encoding="utf-8") if config.exists() else ""
    before = re.sub(r"\n?\[hooks\.state\..*\ntrusted_hash.*\n", "", before)
    config.write_text(before + "\n".join(lines) + "\n", encoding="utf-8")


class CodexTestCase(test_swimlanes.TestCase):
    def setUp(self):
        super().setUp()
        self.folder = self.home.parent
        self.codex = self.user_home / ".codex"
        self.codex.mkdir()
        self.hooks, self.config = self.codex / "hooks.json", self.codex / "config.toml"
        self.session = self.folder / "session.jsonl"
        self.write_session()

    def write_session(self, originator="codex-tui", source="vscode", thread_source="user"):
        self.session.write_text(json.dumps({"type": "session_meta", "payload": {
            "id": "s1", "originator": originator, "source": source, "thread_source": thread_source,
            "base_instructions": {"text": "x" * 20000}}}) + "\n{}\n", encoding="utf-8")

    def event(self, name, **fields):
        return {"session_id": "s1", "turn_id": "t1", "transcript_path": str(self.session), "cwd": str(self.folder),
                "hook_event_name": name, "model": "gpt", "permission_mode": "default", **fields}

    def hook(self, name, **fields):
        output = self.run_command("hook", "codex", stdin=json.dumps(self.event(name, **fields)))
        return json.loads(output)["hookSpecificOutput"]["additionalContext"] if output else None

    def send(self, prompt="Fix the login bug", **fields):
        return self.hook("UserPromptSubmit", prompt=prompt, **fields)

    def stop(self, reply="Fixed. Please try it.", **fields):
        self.assertIsNone(self.hook("Stop", last_assistant_message=reply, stop_hook_active=False, **fields))

    def texts(self):
        return [node["promptOrInstructions"] for lane in self.lanes() for node in lane["nodes"]]

    def log(self):
        path = self.home / "hook-problems.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""


class TurnTests(CodexTestCase):
    def test_records_a_turn(self):
        note = self.send()
        self.stop()
        lane, = self.lanes()
        self.assertEqual(lane["sessions"], [{"agent": "Codex", "surface": "Codex CLI", "id": "s1"}])
        prompt, reply = lane["nodes"]
        self.assertEqual((prompt["actor"], prompt["promptOrInstructions"]), ("Codex", "Fix the login bug"))
        self.assertEqual((reply["actor"], reply["promptOrInstructions"]), ("Sam", "Fixed. Please try it."))
        self.assertEqual(prompt["startDirectory"], str(self.folder))
        self.assertIn("update --session s1", note)
        self.assert_consistent()
        self.assertEqual(self.log(), "")

    def test_each_app_has_its_own_surface(self):
        for originator, surface in (("Codex Desktop", "Codex Desktop"), ("codex_vscode", "Codex VS Code"),
                                    ("something_new", None)):
            self.write_session(originator)
            self.send(session_id=originator)
            self.assertEqual(self.lanes()[-1]["sessions"][0]["surface"], surface)

    def test_a_session_file_that_cannot_be_read_still_records_the_turn(self):
        self.session.unlink()
        self.assertTrue(self.send("One"))
        self.stop("First")
        for number, line in enumerate((b"", b"not JSON", b"[]", b"{}", b'{"payload": 3}', b'{"payload": null}', b"\xff\xfe\n")):
            self.session.write_bytes(line)
            self.assertTrue(self.send("Prompt {}".format(number)), line)
        self.assertTrue(self.send("A folder", transcript_path=str(self.folder)))
        self.assertEqual(self.lanes()[0]["sessions"], [{"agent": "Codex", "surface": None, "id": "s1"}])
        self.assertEqual((len(self.texts()), self.log()), (10, ""))

    def test_the_surface_is_added_once_it_is_known(self):
        self.assertTrue(self.send(transcript_path="missing"))
        self.send("And now a filter")
        self.assertEqual([item["surface"] for item in self.lanes()[0]["sessions"]], [None, "Codex CLI"])

    def test_sessions_that_nobody_types_in_are_skipped(self):
        for fields in ({"originator": "codex_exec", "source": "exec"}, {"source": "mcp"},
                       {"source": {"subagent": "review"}, "thread_source": "subagent"},
                       {"source": {"subagent": {"other": "guardian"}}, "thread_source": "guardian_review"},
                       {"source": {"subagent": "review"}, "thread_source": None},
                       {"thread_source": "automation"}):
            self.write_session(**fields)
            self.assertIsNone(self.send(), fields)
            self.stop()
        self.write_session()
        self.assertIsNone(self.send(agent_id="a1", agent_type="default"))
        self.assertIsNone(self.send(transcript_path=None))  # what `codex exec --ephemeral` sends
        self.assertEqual((self.lanes(), self.log()), ([], ""))

    def test_a_review_leaves_the_session_as_it_was(self):
        self.send()
        self.stop()
        main, self.session = self.session, self.folder / "review.jsonl"
        self.write_session(source={"subagent": "review"}, thread_source="subagent")
        self.assertIsNone(self.send("Review the current code changes and provide prioritized findings."))
        self.session = main
        self.send("Thanks")
        self.assertEqual(self.texts(), ["Fix the login bug", "Fixed. Please try it.", "Thanks"])

    def test_an_unknown_kind_of_thread_is_skipped_and_logged(self):
        self.write_session(thread_source="something_new")
        self.assertIsNone(self.send("a private thing"))
        self.assertEqual(self.lanes(), [])
        self.assertIn("something_new", self.log())
        self.assertNotIn("private", self.log())

    def test_a_side_chat_and_an_older_session_are_recorded(self):
        for number, thread in enumerate(("tui_side_chat", None)):
            self.write_session(thread_source=thread)
            self.assertTrue(self.send(session_id=str(number)))

    def test_only_what_the_person_typed_is_kept(self):
        self.send(IDE + "## My request for Codex:\nExplain this\n\n## Why:\nI forgot")
        self.send("\n# Files mentioned by the user:\n\n## a.png: ~/a.png\n\n## My request:\nWhat is it?\n")
        self.send("## Referenced chats with Codex:\nThese are live.\n[]\n## My request for Codex:\nCarry on")
        self.send("# My notes\n\n## My request:\nKeep all of this")
        self.send("# Files mentioned by the user:\n\n## a.png: ~/a.png\n\n## My request:\n")
        self.send("")
        self.assertEqual(self.texts(), ["Explain this\n\n## Why:\nI forgot", "What is it?", "Carry on",
                                        "# My notes\n\n## My request:\nKeep all of this", "[Attached: file]", "[Attached: file]"])

    def test_marking_a_swimlane_done_is_not_recorded(self):
        self.assertIsNone(self.send("Mark this swimlane done: 2026-01-31-09-30-00-fix\n\nUse the skill."))
        self.stop("Marked done.")
        self.assertEqual((self.lanes(), self.log()), ([], ""))


class ConfigTests(CodexTestCase):
    """The edits to config.toml, which has to keep everything the person wrote."""

    def check(self, before, after=None):
        """Add the folder, add it again and remove it."""
        folder = os.path.realpath(self.home)
        added = swimlanes.with_writable_folder(before)
        self.assertIn(folder, swimlanes.toml_strings(added[slice(*swimlanes.writable_list(added))]))
        self.assertEqual(swimlanes.with_writable_folder(added), added)
        self.assertEqual(swimlanes.without_writable_folder(added), before if after is None else after)
        if tomllib:
            old, new = tomllib.loads(before), tomllib.loads(added)
            self.assertIn(folder, new["sandbox_workspace_write"]["writable_roots"])
            kept = [root for root in new["sandbox_workspace_write"].pop("writable_roots") if root != folder]
            self.assertEqual(kept, old.get("sandbox_workspace_write", {}).pop("writable_roots", []))
            self.assertEqual({key: value for key, value in new.items() if value or key in old}, old)
        return added

    def test_the_folder_is_added_and_removed(self):
        table = "[sandbox_workspace_write]"
        for before in (
                "", 'model = "x"\n', 'model = "x"\n\n[tui]\nnotifications = true\n', 'model = "x"\r\n\r\n[tui]\r\na = 1\r\n',
                table + "\nnetwork_access = true\n\n[tui]\na = 1\n", table + " # mine\nnetwork_access = true",
                table + '\nwritable_roots = ["/one"]\n', "[a]\nb = 1\n" + table + "\nwritable_roots = [\"/one\", '/t]wo']\nc = 1\n",
                table + '\nwritable_roots = [\n  "/one", # the "first" ]\n  "/two",\n]\n\n[tui]\na = 1\n',
                '[projects."/a]b"]\ntrust_level = "trusted"\n\n[[things]]\nname = "[x]"\n'):
            with self.subTest(before=before):
                self.check(before)
        self.check('model = "x"', 'model = "x"\n')
        self.check(table + "\nwritable_roots = []\n[tui]\n", "[tui]\n")

    def test_the_folder_may_already_be_there(self):
        self.assertEqual(swimlanes.with_writable_folder("default_permissions = ':danger-full-access'\n"),
                         "default_permissions = ':danger-full-access'\n")
        text = 'default_permissions = "mine"\n[permissions.mine.filesystem]\n{} = "write"\n'.format(json.dumps(str(self.home)))
        self.assertEqual(swimlanes.with_writable_folder(text), text)

    def test_what_is_not_understood_is_not_changed(self):
        for text in ('default_permissions = "mine"\n', 'sandbox_workspace_write.network_access = true\n',
                     "sandbox_workspace_write = {}\n", "[sandbox_workspace_write]\nwritable_roots = 3\n"):
            with self.assertRaises(swimlanes.Problem):
                swimlanes.with_writable_folder(text)
            self.assertEqual(swimlanes.without_writable_folder(text), text)


class InstallTests(CodexTestCase):
    """These run the real command from a copy of the clone in a folder with a space and an accent."""

    def setUp(self):
        super().setUp()
        self.clone = self.folder / "my clone"
        self.clone.mkdir()
        shutil.copy(SCRIPT, self.clone)
        shutil.copytree(ROOT / "skills", self.clone / "skills")

    def swimlanes(self, *arguments, fails=False):
        result = subprocess.run([sys.executable, str(self.clone / "swimlanes.py"), *arguments, "--hooks-only"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output = (result.stdout + result.stderr).decode("utf-8")
        self.assertEqual(result.returncode, 1 if fails else 0, output)
        return output

    def handler(self, event="Stop"):
        return json.loads(self.hooks.read_text(encoding="utf-8"))["hooks"][event][-1]["hooks"][0]

    def shells(self):
        """How Codex 0.179 starts a hook: build_command() in codex-rs/hooks/src/engine/command_runner.rs."""
        if os.name != "nt":
            return [lambda line, shell=shell: [shell, "-lc", line] for shell in ("/bin/sh", "/bin/bash", "/bin/zsh")
                    if os.path.exists(shell)]
        after = "\nif ($?) { exit 0 }\nif ($LASTEXITCODE) { exit $LASTEXITCODE }\nexit 1"
        return [lambda line: 'cmd.exe /C "{}"'.format(line)] + [
            lambda line, shell=shell: [shell, "-NoProfile", "-Command", line + after]
            for shell in ("powershell", "pwsh") if shutil.which(shell)]

    def test_the_installed_hooks_record_a_turn_in_every_shell(self):
        self.swimlanes("install")
        shells = self.shells()
        for number, start in enumerate(shells):
            for name, fields in (("UserPromptSubmit", {"prompt": "Añade un filtro 日本"}),
                                 ("Stop", {"last_assistant_message": "Hecho ✓"})):
                event = self.event(name, session_id=str(number), **fields)
                command = start(self.handler(name)["command"])
                result = subprocess.run(command, input=json.dumps(event, ensure_ascii=False).encode("utf-8"),
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(self.folder))
                self.assertEqual((result.returncode, result.stderr), (0, b""), command)
                if name == "Stop":
                    self.assertEqual(result.stdout.strip(), b"")
                else:
                    self.assertIn("my clone", json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.texts(), ["Añade un filtro 日本", "Hecho ✓"] * len(shells))
        shutil.rmtree(self.clone)  # exit code 2 would make Codex refuse the prompt
        for start in shells:
            self.assertEqual(subprocess.run(start(self.handler()["command"]), input=b"{}").returncode, 0)

    def test_install_and_uninstall(self):
        mine = {"hooks": [{"type": "command", "command": "say done"}]}
        before = {"description": "Mine", "hooks": {"Stop": [mine], "PreToolUse": [mine]}}
        self.hooks.write_text(json.dumps(before), encoding="utf-8")
        self.config.write_text('model = "gpt"\n\n[tui]\nnotifications = true\n', encoding="utf-8")
        original = self.config.read_bytes()
        output = self.swimlanes("install")
        self.assertIn("open /hooks and trust both", output)
        self.assertNotIn("is now recorded", output)
        self.assertIn("Skipped Claude Code", output)
        self.assertFalse((self.user_home / ".claude").exists())
        self.assertEqual(json.loads(self.hooks.read_text(encoding="utf-8"))["hooks"]["Stop"][0], mine)
        for path, text in ((self.hooks, json.dumps(before).encode()), (self.config, original)):
            backup, = self.codex.glob(path.name + ".backup-*")
            self.assertEqual(backup.read_bytes(), text)
        installed = self.hooks.read_bytes(), self.config.read_bytes()
        self.assertIn("Already installed", self.swimlanes("install"))
        self.assertEqual((self.hooks.read_bytes(), self.config.read_bytes()), installed)
        self.swimlanes("uninstall")
        self.assertEqual(json.loads(self.hooks.read_text(encoding="utf-8")), before)
        self.assertEqual(self.config.read_bytes(), original)

    def test_both_agents_or_one(self):
        settings = self.user_home / ".claude" / "settings.json"
        settings.parent.mkdir()
        self.swimlanes("install", "--agent", "codex")
        self.assertTrue(self.hooks.exists() and not settings.exists())
        self.swimlanes("install")
        self.assertTrue(settings.exists())
        output = self.swimlanes("doctor", fails=True)
        for expected in ("Claude Code: 1 Stop hook(s)", "Codex: 1 Stop hook(s)", "1 problem(s) found"):
            self.assertIn(expected, output)
        self.assertNotIn("Codex", self.swimlanes("doctor", "--agent", "claude"))
        self.swimlanes("uninstall")
        self.assertEqual([json.loads(path.read_text(encoding="utf-8")) for path in (settings, self.hooks)], [{}, {}])

    def test_a_problem_with_one_agent_changes_neither(self):
        (self.user_home / ".claude").mkdir()
        self.hooks.write_text("{broken", encoding="utf-8")
        self.assertIn(str(self.hooks), self.swimlanes("install", fails=True))
        self.assertEqual(list((self.user_home / ".claude").iterdir()), [])
        self.assertEqual(self.hooks.read_text(encoding="utf-8"), "{broken")

    def test_no_agent_at_all_is_not_an_error(self):
        self.codex.rmdir()
        output = self.swimlanes("install")
        self.assertIn("Skipped Claude Code", output)
        self.assertIn("Skipped Codex", output)
        self.assertIn("Skipped Codex", self.swimlanes("doctor"))
        self.assertFalse(self.codex.exists())

    def test_another_codex_home(self):
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(self.folder / "other")}):
            (self.folder / "other").mkdir()
            self.swimlanes("install")
        self.assertTrue((self.folder / "other" / "hooks.json").exists() and (self.folder / "other" / "config.toml").exists())
        self.assertEqual(list(self.codex.iterdir()), [])

    def test_doctor_says_whether_the_hooks_are_approved(self):
        self.swimlanes("install")
        output = self.swimlanes("doctor", fails=True)
        self.assertIn("the UserPromptSubmit hook isn't approved yet and the Stop hook isn't approved yet", output)
        approve(self.codex, "UserPromptSubmit")
        self.assertIn("approve the hooks: the Stop hook isn't approved yet. In", self.swimlanes("doctor", fails=True))
        approve(self.codex)
        self.assertIn("Everything works", self.swimlanes("doctor"))
        self.assertIn("Every prompt you send in Codex is now recorded", self.swimlanes("install"))
        approved = self.config.read_text(encoding="utf-8")
        self.config.write_text(approved + "enabled = false\n", encoding="utf-8")
        self.assertIn("hook is turned off", self.swimlanes("doctor", fails=True))
        self.config.write_text(approved, encoding="utf-8")
        self.clone = self.clone.rename(self.folder / "moved")
        self.swimlanes("install")
        self.assertIn("has changed since you approved it", self.swimlanes("doctor", fails=True))

    def test_approval_matches_what_codex_writes(self):
        # Codex 0.179 wrote these two hashes for this command.
        command = "/usr/bin/python3 -c 'pass # swimlane_hook Zoë'"
        group = {"hooks": [{"type": "command", "command": command, "timeout": 10}]}
        settings = {"hooks": {"UserPromptSubmit": [group], "Stop": [group]}}
        self.config.write_text("".join('[hooks.state.{}]\ntrusted_hash = "sha256:{}"\n\n'.format(
            json.dumps("{}:{}:0:0".format(self.hooks, event)), digest) for event, digest in (
                ("user_prompt_submit", "fe16bfa2ba6b39e775228b09194217f886df91ea701c9d65496251360331338c"),
                ("stop", "69926d07fb1174598cf9ec0ac5a210477fa6597bead41dca2139d313396c7649"))), encoding="utf-8")
        for event in ("UserPromptSubmit", "Stop"):
            self.assertIsNone(CODEX.approval(self.hooks, settings, event))

    def test_doctor_reports_hooks_that_are_off(self):
        self.swimlanes("install")
        approve(self.codex)
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text("[features]\nhooks = false\n\n" + text, encoding="utf-8")
        output = self.swimlanes("doctor", fails=True)
        for expected in ("Hooks are turned off under [features]", "1 problem(s) found"):
            self.assertIn(expected, output)

    def test_the_person_can_say_no_to_the_sandbox_change(self):
        for original in (None, b'model = "gpt"\n\n[tui]\nnotifications = true\n'):
            with self.subTest(original=original):
                if original:
                    self.config.write_bytes(original)
                output = self.swimlanes("install", "--keep-codex-sandbox")
                self.assertIn("Optional: commands in Codex's sandbox can't write to", output)
                self.assertEqual(self.config.read_bytes() if self.config.exists() else None, original)
                self.assertEqual(list(self.codex.glob("config.toml.backup-*")), [])
                approve(self.codex)
                approved = self.config.read_bytes()
                output = self.swimlanes("doctor")  # fails if there is a problem
                self.assertIn("Everything works", output)
                self.assertRegex(output, r"(?m)^-  .*Optional: .* has to ask you before .*--open-codex-sandbox")
                # Updating or moving the clone means installing again, which must not undo the choice.
                for arguments in ((), ("--keep-codex-sandbox",)):
                    self.assertIn("Every prompt you send in Codex is now recorded", self.swimlanes("install", *arguments))
                self.clone = self.clone.rename(self.folder / "moved {}".format(bool(original)))
                self.assertIn("Installed in", self.swimlanes("install"))
                self.assertEqual(self.config.read_bytes(), approved)
                self.assertIn(self.clone.name, self.handler()["command"])
                self.swimlanes("uninstall")
                self.assertEqual(self.config.read_bytes(), approved)
                self.config.unlink()

    def test_the_person_can_change_their_mind_about_the_sandbox(self):
        self.swimlanes("install", "--keep-codex-sandbox")
        approve(self.codex)
        self.assertIn("Added the data folder", self.swimlanes("install", "--open-codex-sandbox"))
        self.assertIn("Commands in the sandbox can write to", self.swimlanes("doctor"))
        allowed = self.config.read_bytes()
        self.assertIn("already in the writable folders", self.swimlanes("install", "--keep-codex-sandbox"))
        self.assertEqual(self.config.read_bytes(), allowed)
        self.swimlanes("uninstall")
        self.swimlanes("install", "--keep-codex-sandbox")
        output = self.swimlanes("doctor")  # the approval still counts, because the hooks are the same
        self.assertIn("Optional: ", output)
        self.assertIn("You have approved the hooks", output)

    def test_both_sandbox_choices_at_once_change_nothing(self):
        self.assertIn("not both", self.swimlanes("install", "--keep-codex-sandbox", "--open-codex-sandbox", fails=True))
        self.assertEqual(list(self.codex.iterdir()), [])

    def test_permission_profiles_are_left_to_the_person(self):
        self.config.write_text('default_permissions = "mine"\n', encoding="utf-8")
        self.assertIn("[permissions.NAME.filesystem]", self.swimlanes("install"))
        self.assertTrue(self.hooks.exists())
        self.assertEqual(self.config.read_text(encoding="utf-8"), 'default_permissions = "mine"\n')
        approve(self.codex)
        self.assertIn("[permissions.NAME.filesystem]", self.swimlanes("doctor"))


if __name__ == "__main__":
    unittest.main()
