"""Checks on the dashboard page as a file, and on the script that builds a preview of it."""

import html.parser
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "samples"))
import build_preview  # noqa: E402

PAGE = build_preview.PAGE.read_text(encoding="utf-8")
LANES = [json.loads(line) for line in build_preview.DATA.read_text(encoding="utf-8").split("\n") if line]


class Tags(html.parser.HTMLParser):
    """Collects each script tag's id and text, and every address the page refers to."""

    def __init__(self, page):
        super().__init__()
        self.scripts, self.addresses, self.current = {}, [], None
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.current = attrs.get("id")
            self.scripts[self.current] = ""
        self.addresses += [attrs[name] for name in ("src", "href") if name in attrs]

    def handle_data(self, data):
        if self.current is not None:
            self.scripts[self.current] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.current = None


class StartingPage(unittest.TestCase):
    def test_it_has_settings_and_no_swimlanes(self):
        scripts = Tags(PAGE).scripts
        self.assertEqual(json.loads(scripts["swimlane-settings"]), {"schemaVersion": 1, "userName": "User"})
        self.assertEqual(scripts["swimlane-data"].strip(), "")

    def test_each_data_tag_appears_once_as_the_data_format_writes_it(self):
        self.assertEqual(PAGE.count('<script type="application/json" id="swimlane-settings">\n'), 1)
        self.assertEqual(PAGE.count('<script type="application/x-ndjson" id="swimlane-data">\n'), 1)

    def test_it_needs_no_other_file(self):
        for address in Tags(PAGE).addresses:
            self.assertTrue(address.startswith(("data:", "#")), address)
        self.assertNotRegex(PAGE, r"@import|url\(")
        self.assertIn("default-src 'none'", PAGE)

    def test_it_never_writes_html_from_text(self):
        self.assertNotRegex(PAGE, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|DOMParser|srcdoc|\beval\(|new Function")


class SampleData(unittest.TestCase):
    def test_every_record_follows_the_data_format(self):
        names = set()
        node_fields = {"swimlaneName", "name", "goal", "promptOrInstructions", "timestamp", "parent", "actor", "workCompleted",
                       "startDirectory", "directoriesTouched", "repositoriesTouched", "commits", "prs"}
        for lane in LANES:
            self.assertEqual(set(lane), {"schemaVersion", "swimlaneName", "status", "doneAt", "sessions", "nodes"})
            self.assertEqual(lane["status"] == "done", lane["doneAt"] is not None)
            self.assertEqual(lane["nodes"][0]["name"], lane["swimlaneName"])
            self.assertIsNone(lane["nodes"][0]["parent"])
            self.assertEqual([n["timestamp"] for n in lane["nodes"]], sorted(n["timestamp"] for n in lane["nodes"]))
            seen = set()
            for node in lane["nodes"]:
                self.assertEqual(set(node), node_fields)
                self.assertRegex(node["name"], r"^\d{4}(-\d\d){5}-[a-z0-9-]+$")
                self.assertNotIn(node["name"], names)
                names.add(node["name"])
                self.assertTrue(node["parent"] is None or node["parent"] in seen)
                seen.add(node["name"])
                for commit in node["commits"]:
                    self.assertEqual(set(commit), {"hash", "repo", "branch", "pushedToOrigin", "pr"})
                    self.assertRegex(commit["hash"], r"^[0-9a-f]{40}$")
                for pr in node["prs"]:
                    self.assertEqual(set(pr), {"url", "repo", "branch", "merged", "dateCreated"})

    def test_it_covers_what_the_page_has_to_handle(self):
        def depth(lane):
            depths = {}
            for node in lane["nodes"]:
                depths[node["name"]] = depths.get(node["parent"], 0) + 1
            return max(depths.values())

        nodes = [node for lane in LANES for node in lane["nodes"]]
        self.assertEqual(max(depth(lane) for lane in LANES), 40)
        self.assertGreater(max(len(node["promptOrInstructions"]) for node in nodes), 10000)
        self.assertEqual({lane["status"] for lane in LANES}, {"active", "done"})
        self.assertTrue(any(node["commits"] for node in nodes) and any(node["prs"] for node in nodes))
        self.assertTrue(any("</script>" in node["promptOrInstructions"] for node in nodes))


class BuildPreview(unittest.TestCase):
    def run_script(self, *arguments):
        return subprocess.run([sys.executable, str(REPO / "samples" / "build_preview.py"), *arguments],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, check=True).stdout

    def test_the_data_survives_and_cannot_close_its_tag(self):
        with tempfile.TemporaryDirectory() as folder:
            target = pathlib.Path(folder) / "a folder" / "preview.html"
            self.run_script("--output", str(target), "--user", "Zoë <b>")
            page = target.read_bytes().decode("utf-8")
        self.assertNotIn("\r", page)
        scripts = Tags(page).scripts
        self.assertEqual(json.loads(scripts["swimlane-settings"])["userName"], "Zoë <b>")
        self.assertEqual([json.loads(line) for line in scripts["swimlane-data"].split("\n") if line], LANES)
        self.assertNotIn("<", scripts["swimlane-data"])

    def test_it_can_make_up_a_large_history(self):
        lines = list(build_preview.made_up_lanes(3, 40, "Sam"))
        lanes = [json.loads(line) for line in lines]
        self.assertEqual([len(lane["nodes"]) for lane in lanes], [40, 40, 40])
        self.assertEqual(lanes[0]["nodes"][0]["swimlaneName"], lanes[0]["swimlaneName"])

    def test_help_has_examples(self):
        self.assertTrue(re.search(r"examples:\s+python3 samples/build_preview\.py", self.run_script("--help")))


if __name__ == "__main__":
    unittest.main()
