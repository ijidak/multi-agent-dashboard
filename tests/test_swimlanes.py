"""Tests for swimlanes.py. Run them with: python3 -m unittest discover -s tests

Every test gets its own temporary data folder. None of them touch ~/agent-swimlanes.
"""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import swimlanes  # noqa: E402

SCRIPT = ROOT / "swimlanes.py"
NODE_FIELDS = ["swimlaneName", "name", "goal", "promptOrInstructions", "timestamp", "parent", "actor",
               "workCompleted", "startDirectory", "directoriesTouched", "repositoriesTouched", "commits", "prs"]
LANE_FIELDS = ["schemaVersion", "swimlaneName", "status", "doneAt", "sessions", "nodes"]


class TestCase(unittest.TestCase):
    """A temporary data folder and a clock that moves forward one minute for every change."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # The space and the accent check that such paths work.
        self.home = Path(folder.name) / "Zoë's data" / "agent-swimlanes"
        # A home folder of their own, so that no test can reach the person's ~/.claude, ~/.codex or ~/.agents.
        self.user_home = Path(folder.name) / "home"
        self.user_home.mkdir()
        self.start(mock.patch.dict(os.environ, {
            "SWIMLANES_HOME": str(self.home), "HOME": str(self.user_home), "USERPROFILE": str(self.user_home),
            "PYTHONDONTWRITEBYTECODE": "1"}))  # Apple's Python keeps its cache in the home folder
        for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
            os.environ.pop(name, None)
        self.start(mock.patch.object(swimlanes, "now", self.tick))
        self.clock = datetime(2026, 1, 31, 9, 30, 0, tzinfo=timezone(timedelta(hours=-8)))
        self.run_command("init", "--name", "Sam")

    def start(self, patch):
        patch.start()
        self.addCleanup(patch.stop)

    def tick(self):
        moment = self.clock
        self.clock += timedelta(minutes=1)
        return moment.isoformat(timespec="milliseconds")

    def run_command(self, *arguments, stdin=None, fails=False):
        """Run a command in this process and return what it printed."""
        out, err = io.StringIO(), io.StringIO()
        source = mock.Mock(buffer=io.BytesIO((stdin or "").encode("utf-8")))
        source.isatty.return_value = stdin is None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "stdin", source):
            code = swimlanes.main(list(arguments))
        self.assertEqual(code, 1 if fails else 0, err.getvalue())
        return err.getvalue() if fails else out.getvalue()

    def prompt(self, text="Fix the login bug", session="s1", agent="Claude", surface="Claude Code CLI"):
        return self.run_command("prompt", "--agent", agent, "--session", session, "--surface", surface,
                                "--start-dir", str(self.home), stdin=text)

    def handoff(self, text="Fixed. Please try it.", session="s1"):
        return self.run_command("handoff", "--session", session, stdin=text)

    def update(self, session="s1", **fields):
        return self.run_command("update", "--session", session, "--stdin", stdin=json.dumps(fields))

    def page(self):
        return (self.home / "swimlanes.html").read_bytes().decode("utf-8")

    def lanes(self):
        """Read the data as the dashboard does, without any of the code being tested."""
        body = re.search(r'<script type="application/x-ndjson" id="swimlane-data">(.*?)</script', self.page(), re.S)
        return [json.loads(line) for line in body.group(1).split("\n") if line.strip()]

    def nodes(self):
        """The nodes of the only swimlane."""
        lane, = self.lanes()
        return lane["nodes"]

    def assert_consistent(self):
        """Check what must be true of any data, whatever happened to it."""
        lanes = self.lanes()
        names = [node["name"] for lane in lanes for node in lane["nodes"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(lanes), len({lane["swimlaneName"] for lane in lanes}))
        for lane in lanes:
            self.assertEqual(list(lane), LANE_FIELDS)
            seen = [None]
            for number, node in enumerate(lane["nodes"]):
                self.assertEqual(list(node), NODE_FIELDS)
                self.assertEqual(node["swimlaneName"], lane["swimlaneName"])
                self.assertIn(node["parent"], seen[1:] if number else [None])
                seen.append(node["name"])
            times = [datetime.fromisoformat(node["timestamp"]) for node in lane["nodes"]]
            self.assertEqual(times, sorted(times))


class InitTests(TestCase):
    def test_creates_a_page_with_empty_data(self):
        self.assertEqual(self.lanes(), [])
        settings = re.search(r'id="swimlane-settings">(.*?)</script', self.page(), re.S).group(1)
        self.assertEqual(json.loads(settings), {"schemaVersion": 1, "userName": "Sam"})
        self.assertEqual(self.run_command("path").strip(), str(self.home / "swimlanes.html"))

    @unittest.skipIf(os.name == "nt", "Windows uses the user profile's own permissions")
    def test_data_is_private(self):
        self.prompt()
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.home / "swimlanes.html").stat().st_mode & 0o777, 0o600)

    def test_running_it_again_keeps_the_history(self):
        self.prompt()
        before = self.page()
        self.assertIn("Already set up", self.run_command("init"))
        self.assertEqual(self.page(), before)

    def test_running_it_again_with_a_name_renames_the_person(self):
        self.prompt()
        self.handoff()
        self.run_command("init", "--name", "Alex")
        self.assertEqual([n["actor"] for n in self.nodes()], ["Claude", "Alex"])
        self.run_command("init", "--name", "claude", fails=True)
        self.assertEqual([n["actor"] for n in self.nodes()], ["Claude", "Alex"])

    def test_default_name(self):
        def git(output):
            return mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout=output))
        with git("Zoë Example\n".encode("utf-8")):
            self.assertEqual(swimlanes.default_user_name(), "Zoë")
        with git(b""):
            self.assertEqual(swimlanes.default_user_name(), "User")
        with mock.patch.object(subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(swimlanes.default_user_name(), "User")

    def test_uses_the_starter_page_when_there_is_one(self):
        starter = self.home / "starter.html"
        starter.write_text(swimlanes.BUILT_IN_PAGE.replace("<h1>", "<h1>Starter "), encoding="utf-8")
        (self.home / "swimlanes.html").unlink()
        with mock.patch.object(swimlanes, "STARTER_PAGE", starter):
            self.run_command("init", "--name", "Sam")
        self.prompt()
        self.assertIn("<h1>Starter ", self.page())
        self.assertEqual(len(self.lanes()), 1)

    def test_other_commands_ask_for_init_first(self):
        (self.home / "swimlanes.html").unlink()
        self.assertIn("swimlanes.py init", self.run_command("done", "x", fails=True))
        with mock.patch.dict(os.environ, {"SWIMLANES_HOME": str(self.home / "missing")}):
            self.assertIn("swimlanes.py init", self.run_command("done", "x", fails=True))
            self.assertIn("swimlanes.py init", self.run_command("list", fails=True))


class RuleTests(TestCase):
    """The rules in docs/data-format.md."""

    def test_rule_1_a_prompt_creates_a_node_for_the_agent(self):
        self.prompt("Fix the login bug")
        lane, = self.lanes()
        self.assertEqual(lane, {
            "schemaVersion": 1, "swimlaneName": "2026-01-31-09-31-00-fix-the-login-bug",
            "status": "active", "doneAt": None,
            "sessions": [{"agent": "Claude", "surface": "Claude Code CLI", "id": "s1"}],
            "nodes": [{
                "swimlaneName": "2026-01-31-09-31-00-fix-the-login-bug",
                "name": "2026-01-31-09-31-00-fix-the-login-bug", "goal": "Fix the login bug",
                "promptOrInstructions": "Fix the login bug", "timestamp": "2026-01-31T09:31:00.000-08:00",
                "parent": None, "actor": "Claude", "workCompleted": [], "startDirectory": str(self.home),
                "directoriesTouched": [], "repositoriesTouched": [], "commits": [], "prs": []}]})

    def test_rule_2_a_reply_creates_a_node_for_the_person(self):
        self.prompt()
        self.handoff("Fixed.")
        self.assertEqual([n["actor"] for n in self.nodes()], ["Claude", "Sam"])
        self.assertEqual(self.nodes()[1]["promptOrInstructions"], "Fixed.")

    def test_rule_2_a_later_reply_is_added_below_the_first(self):
        self.prompt()
        self.handoff("Still working on it.")
        first = self.nodes()[1]
        self.handoff("Now it is fixed.")
        self.assertEqual(len(self.nodes()), 2)
        last = self.nodes()[1]
        self.assertEqual(last["promptOrInstructions"], "Still working on it.\n\n---\n\nNow it is fixed.")
        self.assertEqual((last["goal"], last["name"]), (first["goal"], first["name"]))
        self.handoff("Now it is fixed.")  # the same reply again, as when a pending change is applied twice
        self.assertEqual(self.nodes()[1], last)
        self.update(replyGoal="Try it")
        self.handoff("Try it.\n\n---\n\nThen tell me.")
        self.assertEqual(self.nodes()[1]["goal"], "Try it")
        self.assertTrue(self.nodes()[1]["name"].endswith("-try-it"))
        self.assertEqual(last["timestamp"], first["timestamp"])
        self.assert_consistent()

    def test_rule_3_only_prompts_and_replies_create_nodes(self):
        self.prompt()
        for number in range(3):
            self.update(workCompleted=["Step {}".format(number)])
        self.assertEqual(len(self.nodes()), 1)

    def test_rule_4_the_parent_is_the_newest_node(self):
        for number in range(3):
            self.prompt("Prompt {}".format(number))
            self.handoff("Reply {}".format(number))
        nodes = self.nodes()
        self.assertEqual([n["parent"] for n in nodes], [None] + [n["name"] for n in nodes[:-1]])

    def test_rule_4_an_agent_can_name_an_earlier_parent(self):
        for number in range(3):
            self.prompt("Prompt {}".format(number))
        self.update(parent="1")
        self.assertEqual(self.nodes()[2]["parent"], self.nodes()[0]["name"])
        self.update(parent=self.nodes()[1]["name"])
        self.assertEqual(self.nodes()[2]["parent"], self.nodes()[1]["name"])
        for wrong in ("3", "0", "no-such-node"):
            message = self.run_command("update", "--session", "s1", "--parent", wrong, fails=True)
            self.assertIn("not an earlier node", message)
        self.assert_consistent()

    def test_rule_5_each_session_has_its_own_swimlane(self):
        self.prompt("One", session="s1")
        self.prompt("Two", session="s2", agent="Codex", surface="Codex Desktop")
        self.prompt("Three", session="s1")
        self.assertEqual([len(lane["nodes"]) for lane in self.lanes()], [2, 1])

    def test_rule_5_a_prompt_after_done_starts_a_new_swimlane(self):
        self.prompt("One")
        self.run_command("done", self.lanes()[0]["swimlaneName"])
        self.handoff("That is finished.")  # the reply belongs to the turn that was marked done
        self.prompt("Two")
        self.handoff("Second reply.")
        one, two = self.lanes()
        self.assertEqual((one["status"], two["status"]), ("done", "active"))
        self.assertEqual([len(one["nodes"]), len(two["nodes"])], [2, 2])

    def test_rule_5_uses_the_newest_swimlane_even_when_an_older_one_is_reopened(self):
        self.prompt("One")
        first = self.lanes()[0]["swimlaneName"]
        self.run_command("done", first)
        self.prompt("Two")
        self.run_command("reopen", first)
        self.prompt("Three")
        self.assertEqual([len(lane["nodes"]) for lane in self.lanes()], [1, 2])

    def test_rule_6_the_done_prompt_and_its_replies_are_not_recorded(self):
        self.prompt("One", session="s1")
        self.prompt("Two", session="s2")
        self.handoff("Two is finished.", session="s2")
        before = self.lanes()
        name = before[0]["swimlaneName"]
        for session in ("s2", "s3"):  # a session with a swimlane, and one without
            self.prompt("Mark this swimlane done: {}\n\nThen confirm.".format(name), session=session)
            self.update(session=session, goal="Mark it done", workCompleted=["Marked it done"])
            self.run_command("new-lane", "--session", session)
            self.handoff("Marked it done.", session=session)
            self.handoff("Marked it done, again.", session=session)
        self.assertEqual(self.lanes(), before)
        self.prompt("Now three", session="s2")
        self.handoff("Three is finished.", session="s2")
        self.assertEqual(len(self.lanes()[1]["nodes"]), 4)

    def test_names(self):
        def name(goal):
            return swimlanes.build_name("2026-01-31T09:31:05.123-08:00", goal)
        self.assertEqual(name("Don't break: API_v2 / Café!"), "2026-01-31-09-31-05-dont-break-api-v2-cafe")
        self.assertEqual(name("ログインを直す"), "2026-01-31-09-31-05-untitled")
        self.assertLessEqual(len(name("word " * 50)), 100)
        self.assertRegex(name("x" * 500), r"^[a-z0-9-]+$")

    def test_a_taken_name_gets_a_number(self):
        with mock.patch.object(swimlanes, "now", return_value="2026-01-31T09:31:00.000-08:00"):
            for session in ("s1", "s2", "s3"):
                self.prompt("Same goal", session=session)
        self.assertEqual([lane["swimlaneName"][19:] for lane in self.lanes()],
                         ["-same-goal", "-same-goal-2", "-same-goal-3"])
        self.assert_consistent()

    def test_provisional_goal_is_the_first_12_words(self):
        self.prompt("one two three four\nfive six seven eight nine ten eleven twelve thirteen")
        self.assertEqual(self.nodes()[0]["goal"], "one two three four five six seven eight nine ten eleven twelve")

    def test_first_real_goal_renames_and_later_ones_do_not(self):
        self.prompt("hey can you look at this thing")
        self.handoff("Sure.")
        self.prompt("thanks, and the other thing")
        self.update(goal="Fix the footer")
        name = self.nodes()[2]["name"]
        self.assertTrue(name.endswith("-fix-the-footer"))
        self.update(goal="Fix the page footer")
        self.assertEqual(self.nodes()[2]["name"], name)
        self.assertEqual(self.nodes()[2]["goal"], "Fix the page footer")
        self.assert_consistent()

    def test_naming_the_root_renames_the_swimlane_and_every_reference(self):
        self.prompt("hey can you look at this thing")
        self.handoff("Sure.")
        old = self.lanes()[0]["swimlaneName"]
        self.update(goal="Fix the login bug")
        lane, = self.lanes()
        self.assertEqual(lane["swimlaneName"], "2026-01-31-09-31-00-fix-the-login-bug")
        self.assertEqual(lane["nodes"][1]["parent"], lane["nodes"][0]["name"])
        self.assert_consistent()
        # A page opened before the rename still copies the old name.
        self.assertIn(lane["swimlaneName"], self.run_command("done", old, fails=True))


class CommandTests(TestCase):
    def test_update_fills_in_every_field(self):
        self.prompt()
        commit = {"hash": "a" * 40, "repo": "acme/shop", "branch": "main", "pushedToOrigin": True, "pr": None}
        pr = {"url": "https://example.com/acme/shop/pull/1", "repo": "acme/shop", "branch": "fix",
              "merged": False, "dateCreated": "2026-01-31T10:00:00-08:00"}
        self.update(goal="Fix login", workCompleted=["Fixed it"], directoriesTouched=[str(self.home)],
                    repositoriesTouched=["acme/shop"], commits=[commit], prs=[pr])
        node, = self.nodes()
        self.assertEqual((node["goal"], node["workCompleted"], node["directoriesTouched"],
                          node["repositoriesTouched"], node["commits"], node["prs"]),
                         ("Fix login", ["Fixed it"], [str(self.home)], ["acme/shop"], [commit], [pr]))

    def test_update_with_options_adds_without_repeating(self):
        self.prompt()
        self.run_command("update", "--session", "s1", "--work", "One", "--commit", "abc", "--pr", "https://e.com/1",
                         "--dir", str(self.home), "--repo", "acme/shop")
        self.run_command("update", "--session", "s1", "--work", "One", "--work", "Two", "--stdin",
                         stdin='{"commits": [{"hash": "abc", "branch": "main"}], "prs": "https://e.com/1"}')
        node, = self.nodes()
        self.assertEqual(node["workCompleted"], ["One", "Two"])
        self.assertEqual(node["commits"], [
            {"hash": "abc", "repo": None, "branch": "main", "pushedToOrigin": None, "pr": None}])
        self.assertEqual(node["prs"], [
            {"url": "https://e.com/1", "repo": None, "branch": None, "merged": None, "dateCreated": None}])

    def test_update_after_the_reply_still_fills_in_the_prompt(self):
        self.prompt()
        self.handoff()
        self.update(workCompleted=["Fixed it"])
        self.assertEqual([n["workCompleted"] for n in self.nodes()], [["Fixed it"], []])

    def test_wrong_updates_change_nothing(self):
        self.prompt()
        before = self.page()
        for wrong in ("not json", "[]", "{}", '{"gaol": "x"}', '{"goal": 5}', '{"workCompleted": [5]}',
                      '{"commits": [{"branch": "main"}]}', '{"commits": [{"hash": "a", "sha": "b"}]}',
                      '{"prs": [{"url": "u", "merged": "yes"}]}'):
            with self.subTest(wrong):
                self.run_command("update", "--session", "s1", "--stdin", stdin=wrong, fails=True)
        self.assertIn("Record its prompt first",
                      self.run_command("update", "--session", "unknown", "--goal", "x", fails=True))
        self.assertEqual(self.page(), before)

    def test_reply_goal_is_used_by_the_reply_that_follows(self):
        self.prompt()
        self.update(goal="Fix the login bug", replyGoal="Try logging in")
        self.assertEqual(len(self.nodes()), 1)
        self.handoff("Fixed. Please try it.")
        self.assertEqual(self.nodes()[1]["goal"], "Try logging in")
        self.assertTrue(self.nodes()[1]["name"].endswith("-try-logging-in"))
        self.handoff("Fixed, and tested too.")
        self.assertEqual(self.nodes()[1]["goal"], "Try logging in")
        self.prompt("Next")
        self.handoff("Second reply")
        self.assertEqual(self.nodes()[3]["goal"], "Second reply")

    def test_reply_goal_is_forgotten_if_the_reply_never_comes(self):
        self.prompt()
        self.update(replyGoal="Try logging in")
        self.prompt("Wait, stop")
        self.handoff("Stopped")
        self.assertEqual(self.nodes()[2]["goal"], "Stopped")

    def test_new_lane_moves_the_current_prompt(self):
        self.prompt("Fix the login bug")
        self.handoff("Fixed.")
        self.prompt("Plan the holiday party")
        self.assertIn("Moved to new swimlane", self.run_command("new-lane", "--session", "s1"))
        self.update(goal="Plan a party")
        self.handoff("Here is a plan.")
        old, new = self.lanes()
        self.assertEqual([len(old["nodes"]), len(new["nodes"])], [2, 2])
        self.assertTrue(new["swimlaneName"].endswith("-plan-a-party"))
        self.assertEqual(new["sessions"], old["sessions"])
        self.assert_consistent()

    def test_new_lane_takes_the_reply_along(self):
        self.prompt("One")
        self.prompt("Two")
        self.handoff("Two is finished.")
        self.run_command("new-lane", "--session", "s1")
        self.assertEqual([len(lane["nodes"]) for lane in self.lanes()], [1, 2])
        self.assert_consistent()

    def test_new_lane_does_nothing_for_the_first_prompt(self):
        self.prompt()
        before = self.page()
        self.assertIn("Nothing to move", self.run_command("new-lane", "--session", "s1"))
        self.assertEqual(self.page(), before)

    def test_done_and_reopen(self):
        self.prompt()
        name = self.lanes()[0]["swimlaneName"]
        self.run_command("done", name)
        lane = self.lanes()[0]
        self.assertEqual((lane["status"], lane["doneAt"]), ("done", "2026-01-31T09:32:00.000-08:00"))
        self.assertIn("Already done", self.run_command("done", name))
        self.assertEqual(self.lanes()[0], lane)
        self.run_command("reopen", name)
        self.assertEqual((self.lanes()[0]["status"], self.lanes()[0]["doneAt"]), ("active", None))
        self.assertIn("list --all", self.run_command("done", "nothing", fails=True))

    def link(self, session="s1"):
        return (self.home / "links" / (session + ".html")).read_text(encoding="utf-8")

    def test_each_session_has_a_link_to_its_current_swimlane(self):
        self.prompt()
        self.update(goal="Repair the token check")
        name = self.lanes()[0]["swimlaneName"]
        self.assertIn("<title>{}</title>".format(name), self.link())
        self.assertIn("../swimlanes.html#{}".format(name), self.link())
        self.prompt("Draw a logo")
        self.run_command("new-lane", "--session", "s1")
        self.assertIn("draw-a-logo</title>", self.link())
        self.prompt("Water the plants", session="s2")
        self.assertIn("draw-a-logo</title>", self.link())
        self.assertIn("water-the-plants</title>", self.link("s2"))

    def test_a_link_never_leaves_its_folder_and_never_stops_a_save(self):
        self.prompt(session="../../outside")
        self.assertFalse((self.home / "links").exists())
        (self.home / "links").write_text("in the way", encoding="utf-8")
        self.prompt("Recorded anyway", session="s2")
        self.assertEqual(len(self.lanes()), 2)

    def test_old_links_are_removed(self):
        with mock.patch.object(swimlanes, "LINKS_KEPT", 2):
            for number in range(4):
                self.prompt(session="s{}".format(number))
                os.utime(self.home / "links" / "s{}.html".format(number), (number + 1, number + 1))
        self.assertEqual(sorted(file.name for file in (self.home / "links").iterdir()), ["s2.html", "s3.html"])

    def test_a_session_can_change_surface(self):
        self.prompt("One")
        self.prompt("Two", surface="Claude Code Desktop")
        self.prompt("Three", surface="Claude Code Desktop")
        self.assertEqual([s["surface"] for s in self.lanes()[0]["sessions"]],
                         ["Claude Code CLI", "Claude Code Desktop"])

    def test_list(self):
        self.assertIn("No swimlanes", self.run_command("list"))
        for number in range(3):
            self.prompt("Goal {}".format(number), session="s{}".format(number))
        self.handoff(session="s2")
        self.run_command("done", self.lanes()[0]["swimlaneName"])
        lines = self.run_command("list").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("[waiting on Sam]  Goal 2", lines[0])
        self.assertIn("[waiting on Claude]  Goal 1", lines[1])
        self.assertIn("[done]  Goal 0", self.run_command("list", "--done"))
        self.assertIn("2 more", self.run_command("list", "--all", "--limit", "1"))
        rows = json.loads(self.run_command("list", "--all", "--json"))
        self.assertEqual([row["goal"] for row in rows], ["Goal 2", "Goal 1", "Goal 0"])
        self.assertEqual(rows[0]["waitingOn"], "Sam")

    def test_show(self):
        self.prompt("One\nmore text")
        self.update(goal="First", workCompleted=["Did it"], commits=["abc"], prs=["https://e.com/1"])
        self.prompt("Two")
        self.prompt("Three")
        self.update(parent="1")
        name = self.lanes()[0]["swimlaneName"]
        text = self.run_command("show", name)
        for expected in ("1. 2026-01-31 09:31  Claude: First", "   - Did it", "   commit abc",
                         "   PR https://e.com/1", "3. 2026-01-31 09:34  Claude: Three  (under 1)"):
            self.assertIn(expected, text)
        self.assertNotIn("more text", text)
        self.assertIn("   | more text", self.run_command("show", "--session", "s1", "--text"))
        self.assertEqual(json.loads(self.run_command("show", name, "--json")), self.lanes()[0])
        self.run_command("show", fails=True)

    def test_empty_text_is_refused(self):
        self.assertIn("empty", self.run_command("prompt", "--agent", "A", "--session", "s", stdin=" \n", fails=True))
        self.assertIn("Nothing was given", self.run_command("handoff", "--session", "s", fails=True))

    def test_agent_and_person_cannot_share_a_name(self):
        self.assertIn("told apart", self.run_command("prompt", "--agent", "Sam", "--session", "s", stdin="Hi", fails=True))

    def test_every_command_has_help_with_examples(self):
        for name in swimlanes.COMMANDS:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                swimlanes.main([name, "--help"])
            self.assertIn("swimlanes.py " + name, out.getvalue().partition("\nexamples:\n")[2])


class TextTests(TestCase):
    def test_a_closing_script_tag_cannot_end_the_data(self):
        text = "Why does </script><script>alert(1)</script> or <!-- <SCRIPT break \\</script> my page?"
        self.prompt(text)
        self.update(goal="Explain </script>", workCompleted=["Escaped </script>"])
        self.handoff("Because of </script>")
        node = self.nodes()[0]
        self.assertEqual((node["promptOrInstructions"], node["goal"]), (text, "Explain </script>"))
        start, end = swimlanes.tag_span(self.page(), "swimlane-data")
        self.assertNotIn("<", self.page()[start:end])

    def test_a_name_with_a_closing_script_tag(self):
        self.run_command("init", "--name", "</script>")
        self.prompt()
        self.handoff()
        self.assertEqual(self.nodes()[1]["actor"], "</script>")

    def test_text_that_looks_like_the_data_tags(self):
        self.prompt('<script type="application/x-ndjson" id="swimlane-data">\n{}\n</script>')
        self.prompt("Next")
        self.assertEqual(len(self.nodes()), 2)

    def test_non_english_text(self):
        text = "ログインを直して 🎉 – Привет, עולם\u2028line\u2029paragraph\x85 \"quotes\" \\ tab\t`$HOME` %PATH%"
        self.prompt(text)
        self.handoff("完了")
        self.assertEqual([n["promptOrInstructions"] for n in self.nodes()], [text, "完了"])
        self.assertIn("ログインを直して", self.run_command("list"))

    def test_a_long_text_without_spaces_gets_a_short_goal(self):
        self.prompt("直" * 5000)
        self.assertLessEqual(len(self.nodes()[0]["goal"]), 120)

    def test_text_that_utf8_cannot_hold(self):
        self.run_command("prompt", "--agent", "Claude", "--session", "s1", "--text", "bad \udcff byte")
        self.assertEqual(self.nodes()[0]["promptOrInstructions"], "bad ? byte")

    def test_line_endings_and_byte_order_mark_from_windows_shells(self):
        self.prompt("\ufeffone\r\n  two\r\n")
        self.assertEqual(self.nodes()[0]["promptOrInstructions"], "one\n  two")

    # Built from pieces, so that secret scanners don't mistake these made-up values for real ones.
    SECRETS = [
        "sk-" + "ant-api03-" + "Ab1_" * 10,
        "sk-" + "proj-" + "Ab1x" * 10,
        "sk_" + "live_" + "Ab1x" * 6,
        "gh" + "p_" + "Ab1x" * 9,
        "github" + "_pat_" + "Ab1x" * 15,
        "AKIA" + "ABCD1234EFGH5678",
        "AIza" + "Ab1xC" * 7,
        "xoxb" + "-1234567890-" + "Ab1x" * 5,
        "eyJ" + "hbGciOiJIUzI1NiJ9" + ".eyJ" + "zdWIiOiIxMjM0In0" + ".Ab1x_Ab1x",
        "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIAb1x\nAb1x==\n-----END RSA " + "PRIVATE KEY-----",
        "-----BEGIN " + "PRIVATE KEY-----\nMIIAb1x cut short",
    ]

    def test_credentials_are_redacted_everywhere(self):
        for secret in self.SECRETS:
            with self.subTest(secret[:12]):
                self.assertEqual(swimlanes.clean("Use " + secret), "Use [redacted]")
        secret = self.SECRETS[0]
        self.prompt("Use {} please".format(secret))
        self.update(goal="Use " + secret, workCompleted=["Used " + secret], replyGoal="Revoke " + secret)
        self.assertNotIn(secret, (self.home / "session-notes.json").read_text(encoding="utf-8"))
        self.handoff("I used " + secret)
        self.assertNotIn(secret, self.page())
        self.assertNotIn(secret[-20:].lower().replace("_", "-"), self.page())
        self.assertEqual(self.nodes()[0]["promptOrInstructions"], "Use [redacted] please")

    def test_labelled_credentials_keep_their_label(self):
        for text, expected in (
                ("Authorization: Bearer " + "Ab1x" * 8, "Authorization: Bearer [redacted]"),
                ("AWS_SECRET_ACCESS_KEY=" + "Ab1/" * 10, "AWS_SECRET_ACCESS_KEY=[redacted]"),
                ('{"api_key": "' + "Ab1x" * 6 + '"}', '{"api_key": "[redacted]"}'),
                ("postgres://admin:hunter2@db.example.com/shop", "postgres://admin:[redacted]@db.example.com/shop")):
            self.assertEqual(swimlanes.clean(text), expected)

    def test_ordinary_text_is_not_redacted(self):
        for text in ("commit " + "0123456789abcdef" * 2 + "01234567", "session 4f1c2d3e-0000-4000-8000-123456789abc",
                     "token = getTokenFromRequest2(request)", "api_key: process.env.OPENAI_API_KEY_2",
                     "The secret: be kind to everyone you meet", "sk-learn-pipelines-for-model-training",
                     "http://localhost:3000/a@b", "-----BEGIN PUBLIC KEY-----"):
            self.assertEqual(swimlanes.clean(text), text)


class SafetyTests(TestCase):
    """Damage, crashes, the lock and the pending folder."""

    HOLD_THE_LOCK = ("import swimlanes, sys\n"
                     "with swimlanes.write_lock('update', 'Codex', 'other-session'):\n"
                     "    print('ready', flush=True); sys.stdin.read()")

    def background(self, code):
        """Start Python code in another process and wait until it prints a line."""
        process = subprocess.Popen([sys.executable, "-c", code], cwd=str(ROOT), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE)
        def stop():
            process.kill()
            process.communicate()
        self.addCleanup(stop)
        self.assertEqual(process.stdout.readline().strip(), b"ready")
        return process, stop

    def test_the_lock_message_says_who_holds_it(self):
        process, stop = self.background(self.HOLD_THE_LOCK)
        with mock.patch.object(swimlanes, "LOCK_ATTEMPT_SECONDS", 0.2):
            started = time.monotonic()
            message = self.run_command("prompt", "--agent", "Claude", "--session", "s1", stdin="Hi", fails=True)
        self.assertGreaterEqual(time.monotonic() - started, 0.6)
        self.assertEqual(message.count("Waiting for the write lock"), 2)
        final = message.splitlines()[-1]
        for expected in ("NOT SAVED", "`update` (Codex, session other-session, process {}".format(process.pid),
                         "Tried 3 time(s)", "Report this problem to the person"):
            self.assertIn(expected, final)
        self.assertEqual(self.lanes(), [])
        self.assertEqual(self.run_command("list").strip(), "No swimlanes to list.")  # reading needs no lock
        stop()  # the operating system frees a killed process's lock
        self.prompt()
        self.assertEqual(len(self.lanes()), 1)

    def test_lock_timing_follows_the_design(self):
        self.assertEqual((swimlanes.LOCK_ATTEMPTS, swimlanes.LOCK_ATTEMPT_SECONDS, swimlanes.QUICK_LOCK_SECONDS),
                         (3, 10, 2))

    def test_the_lock_is_taken_as_soon_as_it_is_free(self):
        _, stop = self.background(self.HOLD_THE_LOCK)
        timer = threading.Timer(0.3, stop)
        timer.start()
        self.addCleanup(timer.join)
        started = time.monotonic()
        self.prompt()
        self.assertLess(time.monotonic() - started, 5)

    def test_quick_changes_wait_in_the_pending_folder(self):
        _, stop = self.background(self.HOLD_THE_LOCK)
        with mock.patch.object(swimlanes, "QUICK_LOCK_SECONDS", 0.1):
            for command in (("prompt", "--agent", "Claude"), ("handoff",)):
                self.assertIn("pending/", self.run_command(
                    *command, "--session", "s1", "--quick", stdin="Hello ログ " + TextTests.SECRETS[0]))
        files = list((self.home / "pending").iterdir())
        self.assertEqual(len(files), 2)
        for file in files:
            self.assertNotIn(TextTests.SECRETS[0], file.read_text(encoding="utf-8"))
        self.assertEqual(self.lanes(), [])
        self.assertIn("waiting on Sam", self.run_command("list"))  # reading includes them
        self.assertEqual(len(list((self.home / "pending").iterdir())), 2)
        stop()
        self.prompt("Next")
        self.assertEqual([n["promptOrInstructions"] for n in self.nodes()],
                         ["Hello ログ [redacted]", "Hello ログ [redacted]", "Next"])
        self.assertEqual(self.nodes()[0]["timestamp"], "2026-01-31T09:31:00.000-08:00")
        self.assertEqual(list((self.home / "pending").iterdir()), [])
        self.assert_consistent()

    def test_applying_pending_changes_twice_is_harmless(self):
        fields = dict(type="prompt", at=self.tick(), session="s1", agent="Claude", surface=None,
                      startDirectory="/x", text="Hello there")
        reply = dict(type="handoff", at=self.tick(), session="s1", text="Hi")
        for repeat in range(2):
            swimlanes.save_pending(fields)
            swimlanes.save_pending(reply)
            self.run_command("init", "--name", "Sam")
            self.assertEqual(len(self.nodes()), 2)
        swimlanes.save_pending(fields)
        self.update(goal="Say hello")
        self.assertEqual([n["goal"] for n in self.nodes()], ["Say hello", "Hi"])

    def test_a_bad_pending_change_is_set_aside(self):
        folder = self.home / "pending"
        folder.mkdir()
        for name, text in (("1", "not json"), ("2", '{"type":"unknown"}'), ("3", "[]"), ("4", '{"type":"handoff"}'),
                           ("5", encode_change(session="nobody"))):
            (folder / (name + ".json")).write_text(text, encoding="utf-8")
        self.run_command("list")
        self.prompt()
        self.assertEqual(len(self.nodes()), 1)
        self.assertEqual(sorted(file.name for file in folder.iterdir()), [n + ".failed" for n in "12345"])

    def test_a_reply_held_up_behind_the_next_prompt_goes_before_it(self):
        self.prompt("One")
        late = dict(type="handoff", at=self.tick(), session="s1", text="Reply one")
        self.prompt("Two")
        swimlanes.save_pending(late)
        self.handoff("Reply two")
        nodes = self.nodes()
        self.assertEqual([n["promptOrInstructions"] for n in nodes], ["One", "Reply one", "Two", "Reply two"])
        self.assertEqual([n["parent"] for n in nodes], [None] + [n["name"] for n in nodes[:-1]])

    def write_and_stop(self, when):
        """A process that records a prompt but stops partway through saving, and is then killed."""
        code = ("import os, sys, time, swimlanes\n"
                "real = os.replace\n"
                "def stop(source, target):\n"
                "    if 'after' == {!r}: real(source, target)\n"
                "    print('ready', flush=True); time.sleep(60)\n"
                "swimlanes.os.replace = stop\n"
                "swimlanes.main(['prompt', '--agent', 'Claude', '--session', 'killed', '--text', 'Killed'])\n"
                ).format(when)
        _, stop = self.background(code)
        stop()

    def test_a_writer_killed_before_the_swap_changes_nothing(self):
        self.prompt("One")
        before = self.page()
        self.write_and_stop("before")
        self.assertEqual(self.page(), before)
        self.assertEqual(len(list(self.home.glob("*.tmp"))), 1)
        self.prompt("Two")
        self.assertEqual(len(self.nodes()), 2)
        self.assertEqual(list(self.home.glob("*.tmp")), [])

    def test_a_writer_killed_after_the_swap_does_not_repeat_pending_changes(self):
        swimlanes.save_pending(json.loads(encode_change(type="prompt", at=self.tick(), text="Waiting")))
        self.write_and_stop("after")
        self.assertEqual(len(list((self.home / "pending").iterdir())), 1)
        self.prompt("Two", session="s2")
        self.assertEqual(sorted(lane["nodes"][0]["goal"] for lane in self.lanes()), ["Killed", "Two", "Waiting"])
        self.assertEqual(list((self.home / "pending").iterdir()), [])

    def run_together(self, commands):
        processes = [subprocess.Popen([sys.executable, str(SCRIPT)] + command, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) for command in commands]
        try:
            for process in processes:
                error = process.communicate("Prompt from {}".format(process.pid).encode(), timeout=120)[1]
                self.assertEqual(process.returncode, 0, error)
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
        return {"Prompt from {}".format(process.pid) for process in processes}

    def test_20_processes_writing_at_once_lose_nothing(self):
        sent = self.run_together([["prompt", "--agent", "Claude", "--session", "s{}".format(number)]
                                  for number in range(20)])
        self.assertEqual(len(self.lanes()), 20)
        self.assertEqual({lane["nodes"][0]["promptOrInstructions"] for lane in self.lanes()}, sent)
        self.assert_consistent()

    def test_20_processes_writing_to_one_swimlane_lose_nothing(self):
        sent = self.run_together([["prompt", "--agent", "Claude", "--session", "same"] for _ in range(20)])
        self.assertEqual({node["promptOrInstructions"] for node in self.nodes()}, sent)
        self.assertEqual(len(self.nodes()), 20)
        self.assert_consistent()

    def test_a_failed_write_changes_nothing(self):
        self.prompt()
        before = self.page()
        with mock.patch.object(swimlanes.os, "fsync", side_effect=OSError("disk full")):
            self.assertIn("disk full", self.run_command("handoff", "--session", "s1", stdin="Hi", fails=True))
        self.assertEqual(self.page(), before)
        self.assertEqual(list(self.home.glob("*.tmp")), [])

    def test_retries_while_another_program_has_the_file_open(self):
        calls = mock.Mock(side_effect=[PermissionError, PermissionError, "opened"])
        with mock.patch.object(swimlanes, "WINDOWS", True):
            self.assertEqual(swimlanes.patiently(calls), "opened")
        with mock.patch.object(swimlanes, "WINDOWS", False), self.assertRaises(PermissionError):
            swimlanes.patiently(mock.Mock(side_effect=PermissionError))

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to replace an open file")
    def test_windows_waits_for_a_program_that_has_the_page_open(self):
        file = open(self.home / "swimlanes.html", encoding="utf-8")
        timer = threading.Timer(0.5, file.close)
        timer.start()
        self.addCleanup(timer.join)
        started = time.monotonic()
        self.prompt()
        self.assertGreater(time.monotonic() - started, 0.3)
        self.assertEqual(len(self.lanes()), 1)

    def test_a_damaged_swimlane_is_kept_and_skipped(self):
        self.prompt("One")
        path = self.home / "swimlanes.html"
        damaged = '{"swimlaneName":"damaged","sessions":[{"id":"s1"'
        page = self.page().replace('id="swimlane-data">\n', 'id="swimlane-data">\n' + damaged + "\n")
        path.write_bytes(page.encode("utf-8"))
        self.prompt("Two")
        self.assertIn("One", self.run_command("list"))
        self.assertIn(damaged + "\n", self.page())
        self.assertIn('"promptOrInstructions":"Two"', self.page())

    def test_a_damaged_page_is_never_overwritten(self):
        path = self.home / "swimlanes.html"
        good = self.page()
        for name, page in (("no data tag", good.replace("swimlane-data\">", "other\">")),
                           ("two data tags", good + '<script id="swimlane-data"></script>'),
                           ("bad settings", good.replace('"schemaVersion":1', '"schemaVersion"')),
                           ("newer format", good.replace('"schemaVersion":1', '"schemaVersion":2')),
                           ("empty file", "")):
            with self.subTest(name):
                self.assertNotEqual(page, good)
                path.write_bytes(page.encode("utf-8"))
                self.run_command("prompt", "--agent", "Claude", "--session", "s", stdin="Hi", fails=True)
                self.assertEqual(self.page(), page)

    def test_a_large_history_is_still_fast(self):
        node = {"goal": "g", "promptOrInstructions": "word " * 400, "actor": "Claude", "parent": None}
        lines = [swimlanes.encode({"schemaVersion": 1, "swimlaneName": "lane-{}".format(n), "status": "active",
                                   "doneAt": None, "sessions": [{"agent": "Claude", "surface": None, "id": "x"}],
                                   "nodes": [dict(node, name="node-{}-{}".format(n, m),
                                                  timestamp="2026-01-01T00:00:00+00:00") for m in range(40)]})
                 for n in range(500)]
        page = swimlanes.fill_page(self.page(), {"schemaVersion": 1, "userName": "Sam"}, lines)
        (self.home / "swimlanes.html").write_bytes(page.encode("utf-8"))
        started = time.monotonic()
        self.prompt()
        seconds = time.monotonic() - started
        print("one write to {} MB took {:.2f} s".format(len(page) // 10 ** 6, seconds), file=sys.stderr)
        self.assertLess(seconds, 5)  # the target is 1 second; test machines can be slow
        self.assertEqual(len(self.lanes()), 501)


def encode_change(**fields):
    return json.dumps(dict(dict(type="handoff", at="2026-01-31T09:30:00.000-08:00", session="s1", agent="Claude",
                                surface=None, startDirectory="/x", text="Hi"), **fields))


class ProcessTests(TestCase):
    """The command as an agent runs it: another process, real pipes, any code page."""

    def test_a_whole_turn(self):
        environment = dict(os.environ, PYTHONIOENCODING="ascii")

        def run(*arguments, stdin=""):
            return subprocess.run([sys.executable, str(SCRIPT)] + list(arguments), input=stdin.encode("utf-8"),
                                  env=environment, stdout=subprocess.PIPE, check=True).stdout.decode("utf-8")
        text = "It's \"quoted\" `code` $HOME %PATH% 直す\n\n  </script>"
        run("prompt", "--agent", "Codex", "--session", "p1", stdin=text)
        run("update", "--session", "p1", "--goal", "直す the page", "--reply-goal", "Check it")
        run("handoff", "--session", "p1", stdin="完了")
        self.assertEqual([n["promptOrInstructions"] for n in self.nodes()], [text, "完了"])
        self.assertEqual([n["goal"] for n in self.nodes()], ["直す the page", "Check it"])
        self.assertIn("直す the page", run("list"))


if __name__ == "__main__":
    unittest.main()
