"""Tests for the hooks and their installer. Run them with: python3 -m unittest discover -s tests

The sample events have the fields that Claude Code 2.1.358 sent in a real terminal session. The tests
use temporary data, settings and transcripts, and never touch ~/.claude or ~/agent-swimlanes.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from datetime import timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_swimlanes  # noqa: E402
from test_swimlanes import SCRIPT, swimlanes  # noqa: E402

DONE_PROMPT = "Mark this swimlane done: 2026-01-31-09-30-00-fix\n\nUse the track-swimlanes skill."
NOTICE = """<task-notification>
<task-id>bq1d4v687</task-id>
<status>completed</status>
<summary>Background command "Run the tests" completed (exit code 0)</summary>
</task-notification>"""


class HookTestCase(test_swimlanes.TestCase):
    def setUp(self):
        super().setUp()
        self.folder = self.home.parent
        self.settings = self.folder / "claude settings" / "settings.json"
        self.transcript = self.folder / "transcript.jsonl"
        self.start(mock.patch.dict(os.environ, {
            "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_PROJECT_DIR": str(self.folder),
            "CLAUDE_CONFIG_DIR": str(self.settings.parent)}))

    def hook(self, name, session="s1", **fields):
        """Send an event to the hook and return what it adds to Claude's context."""
        event = {"session_id": session, "transcript_path": str(self.transcript), "cwd": str(self.folder / "deeper"),
                 "prompt_id": "p1", "permission_mode": "default", "hook_event_name": name, **fields}
        output = self.run_command("hook", "claude", stdin=json.dumps(event))
        if not output:
            return None
        output = json.loads(output)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], name)
        return output["additionalContext"]

    def send(self, prompt="Fix the login bug", **fields):
        return self.hook("UserPromptSubmit", prompt=prompt, **fields)

    def stop(self, reply="Fixed. Please try it.", **fields):
        fields = {"stop_hook_active": False, "background_tasks": [], "session_crons": [], **fields}
        self.assertIsNone(self.hook("Stop", last_assistant_message=reply, **fields))

    def texts(self):
        return [node["promptOrInstructions"] for lane in self.lanes() for node in lane["nodes"]]

    def log(self):
        path = self.home / "hook-problems.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""


class TurnTests(HookTestCase):
    def test_records_a_turn(self):
        self.send()
        self.stop()
        lane, = self.lanes()
        self.assertEqual(lane["sessions"], [{"agent": "Claude", "surface": "Claude Code CLI", "id": "s1"}])
        prompt, reply = lane["nodes"]
        self.assertEqual((prompt["actor"], prompt["promptOrInstructions"]), ("Claude", "Fix the login bug"))
        self.assertEqual((reply["actor"], reply["promptOrInstructions"]), ("Sam", "Fixed. Please try it."))
        self.assertEqual(prompt["startDirectory"], str(self.folder))  # not where Claude has moved to
        self.assert_consistent()
        self.assertEqual(self.log(), "")

    def test_the_note_is_short_and_its_command_works(self):
        session = "0f8fad5b-d9cb-469f-a165-70867728950e"
        note = self.send(session=session)
        self.assertLess(len(note.split()), 80)
        self.assertIn("new-lane --session " + session, note)
        line = next(line for line in note.split("\n") if " update " in line)
        shell = {"shell": True} if os.name != "nt" else {}
        subprocess.run(line, check=True, stdout=subprocess.DEVNULL, **shell)
        self.stop(session=session)
        prompt, reply = self.nodes()
        self.assertEqual((prompt["goal"], prompt["workCompleted"]), ("THIS PROMPT'S GOAL", ["WHAT YOU COMPLETED"]))
        self.assertEqual(reply["goal"], "WHAT THE PERSON DOES NEXT")

    def test_each_app_has_its_own_surface(self):
        for number, (entrypoint, surface) in enumerate({
                "cli": "Claude Code CLI", "claude-desktop": "Claude Code Desktop",
                "claude-vscode": "Claude Code VS Code"}.items()):
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": entrypoint}):
                self.send(session=str(number))
            self.assertEqual(self.lanes()[-1]["sessions"][0]["surface"], surface)

    def test_scripts_are_skipped(self):
        for entrypoint in ("sdk-cli", "sdk-ts"):
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": entrypoint}):
                self.assertIsNone(self.send())
                self.stop()
        self.assertEqual((self.lanes(), self.log()), ([], ""))

    def test_an_unknown_app_is_skipped_and_logged(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "something-new"}):
            self.assertIsNone(self.send())
        self.assertEqual(self.lanes(), [])
        self.assertIn("something-new", self.log())

    def test_sub_agents_are_skipped(self):
        self.send()
        self.stop()
        self.assertIsNone(self.send("Look around", agent_id="a1", agent_type="Explore"))
        self.stop("Looked around", agent_id="a1", agent_type="Explore")
        self.hook("SubagentStop", last_assistant_message="Looked around", agent_id="a1", agent_type="Explore")
        self.assertEqual(self.texts(), ["Fix the login bug", "Fixed. Please try it."])
        self.send("Thanks", agent_type="reviewer")  # `claude --agent reviewer` is a main session
        self.assertEqual(self.texts()[-1], "Thanks")

    def test_prompts_the_person_did_not_type_are_skipped(self):
        self.send()
        self.stop("Started the tests.")
        for prompt in (NOTICE, '<agent-message from="a1">\n[Subagent hand-back] Done.\n</agent-message>',
                       'Another Claude session sent a message:\n<cross-session-message from="x">\nHi\n'
                       '</cross-session-message>',
                       "<system-reminder>\nSomething changed.\n</system-reminder>", "", "  \n"):
            self.assertIsNone(self.send(prompt, prompt_id="p2"))
        self.stop("The tests passed.", prompt_id="p2")
        # Claude finished twice without a new prompt, so the newer reply is added below the older one.
        self.assertEqual(self.texts(), ["Fix the login bug", "Started the tests.\n\n---\n\nThe tests passed."])

    def test_a_continued_turn_keeps_every_reply(self):
        self.send()
        self.stop("Done.")
        self.stop("Done, and the tests pass.", stop_hook_active=True)
        self.assertEqual(self.texts(), ["Fix the login bug", "Done.\n\n---\n\nDone, and the tests pass."])

    def test_a_reply_without_a_prompt_or_without_text_is_skipped(self):
        self.stop("From before the hooks were installed")
        self.send()
        self.stop("")
        self.stop(None)
        self.assertEqual((self.texts(), self.log()), (["Fix the login bug"], ""))

    def test_what_the_app_adds_around_a_prompt_is_removed(self):
        self.send('\n\n<pasted_content id="f223">\nTraceback:\n  KeyError\n</pasted_content id="f223">\nWhat is <b>?')
        self.send("<ide_opened_file>The user opened a.py</ide_opened_file>\n"
                  "<ide_selection>Lines 1 to 2:\nx = 1</ide_selection>\nExplain this")
        self.send("", attachments=[{"type": "image", "media_type": "image/png"}])
        self.assertEqual(self.texts(), ["Traceback:\n  KeyError\nWhat is <b>?", "Explain this", "[Attached: image]"])


class MarkDoneTests(HookTestCase):
    def test_marking_a_swimlane_done_is_not_recorded(self):
        pasted = '\n\n<pasted_content id="f223">\n{}\n</pasted_content id="f223">\n'.format(DONE_PROMPT)
        for number, prompt in enumerate((DONE_PROMPT, "\n" + DONE_PROMPT, pasted)):
            self.assertIsNone(self.send(prompt, session=str(number)))
            self.stop("Marked done.", session=str(number))
        self.assertEqual((self.lanes(), self.log()), ([], ""))

    def test_the_session_carries_on_afterwards(self):
        self.send()
        self.stop()
        self.send(DONE_PROMPT)
        self.stop("Marked done.")
        self.assertTrue(self.send("Now add a filter"))
        self.stop("Added.")
        self.assertEqual(self.texts(), ["Fix the login bug", "Fixed. Please try it.", "Now add a filter", "Added."])


class TranscriptTests(HookTestCase):
    """What the hook reads from Claude Code's transcript. Entries are cut down from real ones."""

    def moment(self):
        """The time now, as a transcript writes it."""
        return swimlanes.when(self.tick()).astimezone(timezone.utc).isoformat(timespec="milliseconds")[:-6] + "Z"

    def write(self, *entries):
        with open(self.transcript, "a", encoding="utf-8", newline="\n") as file:
            for entry in entries:
                file.write((entry if isinstance(entry, str) else json.dumps(entry, separators=(",", ":"))) + "\n")

    def queue(self, prompt):
        """The person sends a prompt while Claude is working. The hook runs at once, for the turn in progress."""
        self.send(prompt, prompt_id="p1")
        self.write({"type": "queue-operation", "operation": "enqueue", "timestamp": self.moment(), "content": prompt})

    def begin(self, prompt="Write a story"):
        self.write({"type": "user", "promptId": "p0", "message": {"content": "Earlier"}},
                   {"type": "queue-operation", "operation": "enqueue", "timestamp": self.moment(), "content": "Old"},
                   {"type": "user", "promptId": "p1", "message": {"content": prompt}}, '{"promptId" not JSON')
        self.send(prompt)

    def test_a_reply_goes_before_a_prompt_that_waited_for_the_next_turn(self):
        self.begin()
        self.queue("Now say kiwi")
        self.queue("Now say plum")
        self.stop("Once upon a time")
        self.write({"type": "queue-operation", "operation": "dequeue", "timestamp": self.moment()},
                   {"type": "user", "promptId": "p2", "message": {"content": "Now say kiwi"}})
        self.stop("Kiwi, plum", prompt_id="p2")
        self.assertEqual(self.texts(), ["Write a story", "Once upon a time", "Now say kiwi", "Now say plum",
                                        "Kiwi, plum"])
        self.assert_consistent()

    def test_a_reply_goes_after_a_prompt_that_was_read_during_the_turn(self):
        self.begin()
        self.queue("Make it short")
        self.write({"type": "queue-operation", "operation": "enqueue", "timestamp": self.moment(), "content": NOTICE},
                   {"type": "queue-operation", "operation": "remove", "timestamp": self.moment(),
                    "content": "Make it short", "reason": "absorbed_mid_turn"})
        self.stop("The end")
        self.assertEqual(self.texts(), ["Write a story", "Make it short", "The end"])

    def test_the_reply_is_kept_when_the_waiting_prompt_marks_a_swimlane_done(self):
        self.begin()
        self.queue(DONE_PROMPT)
        self.stop("Once upon a time")
        self.stop("Marked done.", prompt_id="p2")
        self.assertEqual(self.texts(), ["Write a story", "Once upon a time"])

    def test_scheduled_prompts_are_skipped(self):
        self.send("Check the build every hour")
        self.stop("Scheduled.")
        with mock.patch.object(self, "clock", self.clock - timedelta(seconds=10)):
            fired = self.moment()
        self.write({"type": "system", "subtype": "scheduled_task_fire", "timestamp": fired, "prompt": "check the build"})
        with mock.patch.object(swimlanes, "now", lambda: self.clock.isoformat()):
            self.assertIsNone(self.send("check the build"))
        self.clock += timedelta(hours=1)
        self.assertTrue(self.send("check the build"))  # typed by the person this time
        self.assertEqual(self.texts(), ["Check the build every hour", "Scheduled.", "check the build"])

    def test_a_damaged_transcript_changes_nothing(self):
        self.write("[]", "{", '{"type":"queue-operation","operation":"enqueue"}',
                   '{"subtype":"scheduled_task_fire","prompt":"Fix the login bug","timestamp":7}')
        self.send()
        self.stop()
        self.assertEqual((self.texts(), self.log()), (["Fix the login bug", "Fixed. Please try it."], ""))


class NeverInTheWayTests(HookTestCase):
    def test_problems_are_logged_without_the_prompt(self):
        page = self.home / "swimlanes.html"
        page.write_text("damaged", encoding="utf-8")
        self.assertIsNone(self.send("a private thing"))
        self.assertIn("is damaged", self.log())
        self.assertNotIn("private", self.log())
        for bad in ("", "not JSON", "[]", '{"hook_event_name": "Stop"}'):
            self.assertEqual(self.run_command("hook", "claude", stdin=bad), "")
        self.assertEqual(len(self.log().splitlines()), 5)

    def test_nothing_happens_without_a_data_folder(self):
        shutil.rmtree(self.home)
        self.assertIsNone(self.send())
        self.stop()
        self.assertFalse(self.home.exists())

    def test_the_log_stays_small(self):
        with mock.patch.object(swimlanes, "HOOK_LOG_BYTES", 5000):
            for number in range(300):
                swimlanes.log_hook_problem("Problem {}".format(number))
        self.assertLess(len(self.log().splitlines()), 200)
        self.assertIn("Problem 299", self.log())

    def test_a_busy_file_delays_the_hook_only_briefly(self):
        with mock.patch.object(swimlanes, "QUICK_LOCK_SECONDS", 0.1), swimlanes.write_lock("another agent"):
            self.assertTrue(self.send())
            self.assertIsNone(self.send(DONE_PROMPT, session="s2"))
            self.stop()
        self.assertEqual(self.lanes(), [])
        self.send("Another", session="s3")
        self.assertEqual(self.texts(), ["Fix the login bug", "Fixed. Please try it.", "Another"])
        self.assertEqual(self.log(), "")


class InstallTests(HookTestCase):
    """These run the real command from a copy of the clone in a folder with a space and an accent."""

    def setUp(self):
        super().setUp()
        self.clone = self.folder / "my clone"
        self.clone.mkdir()
        shutil.copy(SCRIPT, self.clone)
        shutil.copytree(SCRIPT.parent / "skills", self.clone / "skills")
        self.settings.parent.mkdir()

    def swimlanes(self, *arguments, fails=False, script=None):
        result = subprocess.run([sys.executable, str(script or self.clone / "swimlanes.py"), *arguments],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output = (result.stdout + result.stderr).decode("utf-8")
        self.assertEqual(result.returncode, 1 if fails else 0, output)
        return output

    def write_settings(self, settings):
        self.settings.write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")

    def read_settings(self):
        return json.loads(self.settings.read_text(encoding="utf-8"))

    def backups(self):
        return sorted(self.settings.parent.glob("settings.json.backup-*"))

    def handler(self, event="UserPromptSubmit"):
        return self.read_settings()["hooks"][event][-1]["hooks"][0]

    def run_hook(self, event):
        """Start the installed hook as Claude Code does: no shell, from another folder."""
        handler = self.handler(event["hook_event_name"])
        return subprocess.run([handler["command"], *handler["args"]], input=json.dumps(event).encode("utf-8"),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(self.folder))

    def test_the_installed_hooks_record_a_turn(self):
        self.assertIn("Installed", self.swimlanes("install"))
        self.assertEqual(self.backups(), [])  # there was no file to copy
        began = time.monotonic()
        result = self.run_hook({"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "Añade un filtro 日本"})
        print("\nThe prompt hook took {:.2f} seconds".format(time.monotonic() - began), file=sys.stderr)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        note = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("my clone", note)
        self.assertNotIn("\\", note.replace("'\"'\"'", ""))
        result = self.run_hook({"hook_event_name": "Stop", "session_id": "s1", "last_assistant_message": "Hecho ✓"})
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
        self.assertEqual(self.texts(), ["Añade un filtro 日本", "Hecho ✓"])

    def test_paths_are_absolute(self):
        self.swimlanes("install")
        handler = self.handler()
        self.assertTrue(os.path.isabs(handler["command"]), handler)
        self.assertIn(str(self.clone.resolve()), handler["args"])

    def test_everything_else_in_the_settings_is_kept(self):
        mine = {"hooks": [{"type": "command", "command": "say 'Añadido'", "async": True}]}
        before = {"model": "opus", "hooks": {"Stop": [mine, {"matcher": "x"}], "PreToolUse": [dict(mine, matcher="Bash")]},
                  "env": {"NAME": "日本"}}
        self.write_settings(before)
        original = self.settings.read_bytes()
        self.swimlanes("install")
        after = self.read_settings()
        self.assertEqual(list(after), list(before))
        self.assertEqual(after["hooks"]["Stop"][:2], before["hooks"]["Stop"])
        self.assertEqual(after["hooks"]["PreToolUse"], before["hooks"]["PreToolUse"])
        backup, = self.backups()
        self.assertEqual(backup.read_bytes(), original)
        self.swimlanes("uninstall")
        self.assertEqual(self.read_settings(), before)
        self.assertEqual(len(self.backups()), 2)

    def test_installing_again_changes_nothing(self):
        self.write_settings({"model": "opus"})
        self.swimlanes("install")
        installed = self.settings.read_bytes()
        self.assertIn("Already installed", self.swimlanes("install"))
        self.assertEqual(self.settings.read_bytes(), installed)
        self.assertEqual(len(self.backups()), 1)

    def test_installing_from_a_moved_clone_replaces_the_old_hooks(self):
        self.swimlanes("install")
        moved = self.clone.rename(self.folder / "moved")
        self.assertIn("The clone is no longer at", self.swimlanes("doctor", fails=True, script=moved / "swimlanes.py"))
        self.swimlanes("install", script=moved / "swimlanes.py")
        self.assertEqual([len(groups) for groups in self.read_settings()["hooks"].values()], [1, 1])
        self.assertIn("Everything works", self.swimlanes("doctor", script=moved / "swimlanes.py"))

    def test_a_missing_clone_blocks_nothing(self):
        # Exit code 2 would make Claude Code refuse the prompt.
        self.swimlanes("install")
        shutil.rmtree(self.clone)
        result = self.run_hook({"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "Hello"})
        self.assertEqual((result.returncode, result.stdout), (0, b""))

    def test_uninstalling_twice_is_harmless(self):
        self.assertIn("Not installed", self.swimlanes("uninstall"))
        self.assertFalse(self.settings.exists())
        self.swimlanes("install")
        self.swimlanes("uninstall")
        self.assertEqual(self.read_settings(), {})
        self.assertIn("Not installed", self.swimlanes("uninstall"))

    def test_settings_that_are_not_understood_are_left_alone(self):
        for text in ("{broken", "[]", '{"hooks": []}', '{"hooks": {"Stop": {}}}', '{"hooks": {"Stop": [{"hooks": 1}]}}'):
            self.settings.write_text(text, encoding="utf-8")
            for command in ("install", "uninstall", "doctor"):
                self.assertIn(str(self.settings), self.swimlanes(command, fails=True))
            self.assertEqual(self.settings.read_text(encoding="utf-8"), text)
        self.assertEqual(self.backups(), [])

    @unittest.skipIf(os.name == "nt", "Windows needs extra permission to make a link")
    def test_a_linked_settings_file_stays_a_link(self):
        real = self.folder / "dotfiles.json"
        real.write_text("{}", encoding="utf-8")
        real.chmod(0o644)
        self.settings.symlink_to(real)
        self.swimlanes("install")
        self.assertTrue(self.settings.is_symlink())
        self.assertIn("hooks", json.loads(real.read_text(encoding="utf-8")))
        self.assertEqual(real.stat().st_mode & 0o777, 0o644)

    def test_another_settings_file_can_be_named(self):
        other = self.folder / "other" / "settings.json"
        self.swimlanes("install", "--settings", str(other))
        self.assertTrue(other.exists())
        self.assertFalse(self.settings.exists())

    def test_install_needs_init_first(self):
        shutil.rmtree(self.home)
        self.assertIn("swimlanes.py init", self.swimlanes("install", fails=True))
        self.assertFalse(self.settings.exists())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_a_worktree_installs_the_main_clone(self):
        def git(*arguments):
            subprocess.run(["git", "-C", str(self.clone), "-c", "user.name=Sam", "-c", "user.email=sam@example.com",
                            "-c", "commit.gpgsign=false", *arguments], check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        git("init")
        git("add", ".")
        git("commit", "-m", "Start")
        worktree = self.folder / "worktree"
        git("worktree", "add", str(worktree))
        self.swimlanes("install", script=worktree / "swimlanes.py")
        arguments = self.handler()["args"]
        clone = arguments[arguments.index(swimlanes.HOOK_LAUNCHER) + 1]
        self.assertTrue(os.path.samefile(clone, self.clone), clone)
        # An older main clone that doesn't know about hooks is reported, not installed.
        self.swimlanes("uninstall")
        (self.clone / "swimlanes.py").write_text("", encoding="utf-8")
        self.assertIn("can't run hooks", self.swimlanes("install", fails=True, script=worktree / "swimlanes.py"))
        self.assertEqual(self.read_settings(), {})


class DoctorTests(InstallTests):
    # Only the tests below, not the inherited ones.
    for name in [name for name in dir(InstallTests) if name.startswith("test_")]:
        locals()[name] = None
    del name

    def test_reports_what_is_wrong(self):
        self.assertIn("0 Stop hook(s)", self.swimlanes("doctor", fails=True))
        self.swimlanes("install")
        self.assertIn("Everything works", self.swimlanes("doctor"))
        settings = self.read_settings()
        settings["disableAllHooks"] = True
        for groups in settings["hooks"].values():
            groups[0]["hooks"][0]["command"] = str(self.folder / "old python")
        self.write_settings(settings)
        with mock.patch.object(swimlanes, "now", lambda: "2000-01-01T00:00:00.000+00:00"):
            swimlanes.log_hook_problem("Too old to matter")
        self.start(mock.patch.object(swimlanes, "now", lambda: swimlanes.datetime.now().astimezone().isoformat()))
        output = self.swimlanes("doctor", fails=True)
        for expected in ("Python is no longer at", "disableAllHooks is on", "2 problem(s) found"):
            self.assertIn(expected, output)
        swimlanes.log_hook_problem("Something odd")
        (self.home / "pending").mkdir(exist_ok=True)
        (self.home / "pending" / "x.failed").write_text("{}", encoding="utf-8")
        output = self.swimlanes("doctor", fails=True)
        for expected in ("1 hook problem(s)", "Something odd", "1 change(s) could not be applied", "4 problem(s) found"):
            self.assertIn(expected, output)


if __name__ == "__main__":
    unittest.main()
