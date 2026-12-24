"""Tests for the commands around the live page: upgrade-page, open and export, and init's page.

Every test uses its own temporary data folder. No test opens a real browser window.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import test_swimlanes
from test_swimlanes import ROOT, SCRIPT, swimlanes

DATA = re.compile(r'<script type="application/x-ndjson" id="swimlane-data">\n(.*?)</script>', re.S)
SETTINGS = re.compile(r'<script type="application/json" id="swimlane-settings">\n(.*?)</script>', re.S)


class TestCase(test_swimlanes.TestCase):
    def path(self, name="swimlanes.html"):
        return self.home / name

    def data(self, page=None):
        """Exactly what is inside both data tags."""
        page = page or self.page()
        return SETTINGS.search(page).group(1), DATA.search(page).group(1)

    def use_older_design(self):
        """Put the data in an older page, as if the clone had been updated since."""
        older = swimlanes.STARTER_PAGE.read_text(encoding="utf-8").replace("<title>Swimlanes", "<title>Older")
        settings, lines = self.data()
        page = swimlanes.fill_page(older, json.loads(settings), lines.split("\n")[:-1])
        self.path().write_bytes(page.encode("utf-8"))
        return page

    def files(self):
        return sorted(item.name for item in self.home.iterdir())


class InitTests(TestCase):
    def test_the_live_page_is_the_starting_page(self):
        starter = swimlanes.STARTER_PAGE.read_text(encoding="utf-8")
        self.assertIn('id="swimlane-app"', starter)
        self.assertEqual(self.page(), starter.replace('"userName":"User"', '"userName":"Sam"'))


class UpgradeTests(TestCase):
    def setUp(self):
        super().setUp()
        self.prompt('Zoë\'s </script> "quotes" \\ 直す \u2028 \x1c <b>\n\n🙂')
        self.handoff()
        self.prompt("Another one", session="s2")
        # A damaged line, and one with spacing and an extra field that this command wouldn't write itself.
        extra = '{"broken": 1\n{ "schemaVersion": 1,  "swimlaneName":"by-hand", "later": [1.50, "\\u00e9"] }\n'
        page = self.page().replace('id="swimlane-data">\n', 'id="swimlane-data">\n' + extra)
        self.path().write_bytes(page.replace('"userName":"Sam"', '"userName":"Sam","later":true').encode("utf-8"))

    def test_the_design_changes_and_the_data_stays_identical(self):
        older = self.use_older_design()
        self.assertIn("Upgraded", self.run_command("upgrade-page"))
        self.assertIn("<title>Swimlanes", self.page())
        self.assertEqual(self.data(), self.data(older))
        self.assertEqual(swimlanes.design(self.page()),
                         swimlanes.design(swimlanes.STARTER_PAGE.read_text(encoding="utf-8")))
        self.assertEqual(self.path("swimlanes.backup.html").read_bytes(), older.encode("utf-8"))
        self.prompt("Still working")
        self.assertIn("Still working", self.page())

    def test_there_is_one_backup_and_it_is_the_page_before_the_last_upgrade(self):
        self.use_older_design()
        self.run_command("upgrade-page")
        self.prompt("After the first upgrade")
        older = self.use_older_design()
        self.run_command("upgrade-page")
        self.assertEqual(self.path("swimlanes.backup.html").read_bytes(), older.encode("utf-8"))
        before = self.page()
        self.assertIn("Already the newest design", self.run_command("upgrade-page"))
        self.assertEqual(self.page(), before)
        self.assertEqual(self.path("swimlanes.backup.html").read_bytes(), older.encode("utf-8"))
        self.assertEqual([name for name in self.files() if "swimlanes." in name],
                         ["swimlanes.backup.html", "swimlanes.html", "swimlanes.lock"])

    @unittest.skipIf(os.name == "nt", "Windows uses the user profile's own permissions")
    def test_the_backup_is_private(self):
        self.use_older_design()
        self.run_command("upgrade-page")
        self.assertEqual(self.path("swimlanes.backup.html").stat().st_mode & 0o777, 0o600)

    def test_a_failed_upgrade_changes_nothing(self):
        older = self.use_older_design()
        with mock.patch.object(swimlanes, "STARTER_PAGE", self.path("missing.html")):
            self.assertIn("Nothing was changed", self.run_command("upgrade-page", fails=True))
        with mock.patch.object(swimlanes.os, "fsync", side_effect=OSError("disk full")):
            self.assertIn("disk full", self.run_command("upgrade-page", fails=True))
        self.assertEqual(self.page(), older)
        damaged = older.replace('id="swimlane-data"', 'id="other"')
        self.path().write_bytes(damaged.encode("utf-8"))
        self.run_command("upgrade-page", fails=True)
        self.assertEqual(self.page(), damaged)
        self.assertNotIn("swimlanes.backup.html", self.files())

    def test_updates_made_during_an_upgrade_are_not_lost(self):
        self.use_older_design()
        before = self.data()[1]
        started = []

        def record(*options):
            process = subprocess.Popen([sys.executable, str(SCRIPT), "prompt", "--agent", "Codex", *options],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.addCleanup(process.communicate)
            started.append(process)
            return process

        real = swimlanes.replace_file

        def replace_slowly(path, text):
            real(path, text)
            if path.name == "swimlanes.backup.html":  # the old page is read, and the new one isn't saved yet
                record("--session", "waits", "--text", "Waited for the lock")
                hook = record("--session", "hook", "--text", "Left in pending", "--quick")
                self.assertEqual(hook.wait(60), 0)

        with mock.patch.object(swimlanes, "replace_file", replace_slowly):
            self.run_command("upgrade-page")
        self.assertEqual(started[0].wait(60), 0)
        self.run_command("done", swimlanes.read_store().session_lanes("waits")[0].name)  # any later write
        self.assertIn("<title>Swimlanes", self.page())
        after = self.data()[1]
        self.assertTrue(after.startswith(before))
        self.assertEqual(sorted(json.loads(line)["nodes"][0]["promptOrInstructions"]
                                for line in after[len(before):].splitlines()),
                         ["Left in pending", "Waited for the lock"])
        self.assertEqual(list(self.path("pending").iterdir()), [])

    def test_agents_writing_through_many_upgrades_lose_nothing(self):
        self.use_older_design()
        older = self.path("older.html")
        older.write_bytes(self.path().read_bytes())
        upgrade = ("import swimlanes, sys, pathlib\n"
                   "swimlanes.STARTER_PAGE = pathlib.Path(sys.argv[1])\n"
                   "sys.exit(swimlanes.main(['upgrade-page']))")
        commands = []
        for number in range(12):
            commands.append([str(SCRIPT), "prompt", "--agent", "Claude", "--session", "many", "--text", "P%d" % number])
            design = older if number % 2 else swimlanes.STARTER_PAGE
            if number % 3 == 0:
                commands.append(["-c", upgrade, str(design)])
        processes = [subprocess.Popen([sys.executable] + command, cwd=str(ROOT), stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) for command in commands]
        for process in processes:
            error = process.communicate(timeout=120)[1]
            self.assertEqual(process.returncode, 0, error)
        lane = next(json.loads(line) for line in self.data()[1].splitlines() if '"id":"many"' in line)
        self.assertEqual({node["promptOrInstructions"] for node in lane["nodes"]}, {"P%d" % n for n in range(12)})


class OpenTests(TestCase):
    def test_it_starts_the_default_browser_with_the_page(self):
        address = self.path().as_uri()
        with mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
            os.environ.pop("BROWSER", None)
            with mock.patch.object(swimlanes, "browser_command", return_value=["a browser", "-x"]), \
                    mock.patch.object(swimlanes.subprocess, "Popen") as started:
                started.return_value.wait.return_value = 0
                self.assertIn(str(self.path()), self.run_command("open"))
                self.assertEqual(started.call_args[0][0], ["a browser", "-x", address])
            for command in (None, [str(self.path("missing"))]):
                with mock.patch.object(swimlanes, "browser_command", return_value=command), \
                        mock.patch.object(swimlanes.webbrowser, "open", return_value=True) as opened:
                    self.run_command("open")
                    opened.assert_called_once_with(address)

    def test_it_says_where_the_page_is_if_no_browser_starts(self):
        with mock.patch.object(swimlanes, "browser_command", return_value=None), \
                mock.patch.object(swimlanes.webbrowser, "open", return_value=False):
            self.assertIn(str(self.path()), self.run_command("open", fails=True))
        self.path().unlink()
        self.assertIn("swimlanes.py init", self.run_command("open", fails=True))

    def test_the_chosen_browser_really_gets_the_page(self):
        """Runs the command for real, with a stand-in browser that writes down what it was given."""
        note = self.path("opened.txt")
        browser = self.path("browser.py")
        browser.write_text("import sys, pathlib\n"
                           "pathlib.Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')", encoding="utf-8")
        words = [Path(word).as_posix() for word in (sys.executable, browser, note)]
        environment = dict(os.environ, BROWSER=" ".join('"%s"' % word for word in words) + " %s")
        subprocess.run([sys.executable, str(SCRIPT), "open"], env=environment, check=True, stdout=subprocess.DEVNULL)
        for _ in range(100):
            if note.exists() and note.read_text(encoding="utf-8"):
                break
            time.sleep(0.1)
        self.assertEqual(note.read_text(encoding="utf-8"), self.path().as_uri())

    @unittest.skipUnless(sys.platform == "darwin" or os.name == "nt", "Linux leaves this to webbrowser")
    def test_the_default_browser_can_be_found(self):
        command = swimlanes.browser_command()
        print("default browser: {}".format(command), file=sys.stderr)
        if sys.platform == "darwin":
            self.assertRegex(command[-1], r"\.app$")
        if command:  # a new Windows account may not have chosen one yet
            self.assertTrue(os.path.exists(command[-1]))


class ExportTests(TestCase):
    def setUp(self):
        super().setUp()
        self.prompt("One </script>")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)

    def test_the_copy_is_the_whole_page(self):
        target = self.out / "copy.html"
        self.assertIn(str(target), self.run_command("export", str(target)))
        self.assertEqual(target.read_bytes(), self.path().read_bytes())
        self.assertEqual([item.name for item in self.out.iterdir()], ["copy.html"])
        self.prompt("Two")
        self.run_command("export", str(target))
        self.assertEqual(target.read_bytes(), self.path().read_bytes())

    def test_waiting_changes_are_in_the_copy(self):
        swimlanes.save_pending({"type": "handoff", "at": self.tick(), "session": "s1", "text": "Still pending"})
        before = self.page()
        self.run_command("export", str(self.out / "copy.html"))
        self.assertIn("Still pending", (self.out / "copy.html").read_text(encoding="utf-8"))
        self.assertEqual(self.page(), before)

    def test_a_folder_or_a_name_without_an_ending_works(self):
        self.run_command("export", str(self.out))
        self.run_command("export", str(self.out / "v1.5"))
        self.assertEqual(sorted(item.name for item in self.out.iterdir()), ["swimlanes.html", "v1.5.html"])

    def test_it_never_replaces_another_kind_of_file_or_the_live_page(self):
        other = self.out / "notes.html"
        other.write_text("<h1>My notes</h1>", encoding="utf-8")
        before = self.page()
        for place in (other, self.path(), self.home, self.out / "missing" / "copy.html"):
            with self.subTest(place):
                self.assertIn("Nothing was saved", self.run_command("export", str(place), fails=True))
        self.assertEqual(other.read_text(encoding="utf-8"), "<h1>My notes</h1>")
        self.assertEqual(self.page(), before)


if __name__ == "__main__":
    unittest.main()
