"""Tests for looking up commits and PRs. They use throwaway repositories and a stand-in gh, and no network."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_swimlanes  # noqa: E402
from test_swimlanes import swimlanes  # noqa: E402

# Answers from answers.json, by the last argument that names something. Notes every call it gets.
STAND_IN = """
import json, pathlib, sys
here = pathlib.Path(__file__).parent
with open(here / "calls.txt", "a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
answers = json.loads((here / "answers.json").read_text(encoding="utf-8"))
thing = next(a for a in sys.argv[1:] if a.startswith(("repos/", "https://")))
answer = answers.get(thing, answers.get("*", {"error": "gh: No commit found for SHA (HTTP 422)", "code": 1}))
if isinstance(answer, dict) and "error" in answer:
    print(answer["error"], file=sys.stderr)
    sys.exit(answer["code"])
print(json.dumps(answer))
"""
PR = "https://github.com/acme/shop/pull/7"
OPEN = {"headRefName": "fix", "state": "OPEN", "createdAt": "2026-01-31T18:00:00Z"}
MERGED = dict(OPEN, state="MERGED")
OFFLINE = {"error": "error connecting to api.github.com", "code": 1}
SIGNED_OUT = {"error": "To get started with GitHub CLI, please run:  gh auth login", "code": 4}


def pull(number=7, branch="fix", merged=False):
    return {"html_url": "https://github.com/acme/shop/pull/{}".format(number), "head": {"ref": branch},
            "state": "closed" if merged else "open", "merged_at": "2026-01-31T19:00:00Z" if merged else None}


class TestCase(test_swimlanes.TestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(os.path.realpath(folder.name))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.answers({})
        if os.name == "nt":
            (self.bin / "gh.py").write_text(STAND_IN, encoding="utf-8")
            (self.bin / "gh.cmd").write_text('@"{}" "%~dp0gh.py" %*\n'.format(sys.executable), encoding="utf-8")
        else:
            (self.bin / "gh").write_text("#!{}\n{}".format(sys.executable, STAND_IN), encoding="utf-8")
            (self.bin / "gh").chmod(0o755)
        self.start(mock.patch.dict(os.environ, {
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Sam", "GIT_AUTHOR_EMAIL": "sam@example.com",
            "GIT_COMMITTER_NAME": "Sam", "GIT_COMMITTER_EMAIL": "sam@example.com"}))
        self.shop = self.new_repo("shop", "git@github.com:acme/shop.git")
        self.prompt()

    def answers(self, answers):
        (self.bin / "answers.json").write_text(json.dumps(answers), encoding="utf-8")

    def pulls(self, sha, *pulls):
        return {"repos/acme/shop/commits/{}/pulls".format(sha): list(pulls)}

    def calls(self):
        """The calls that gh got since the last time this was asked."""
        path = self.bin / "calls.txt"
        calls = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        path.write_text("", encoding="utf-8")
        return calls

    def git(self, folder, *arguments):
        return subprocess.run(["git", "-C", str(folder), *arguments], check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE).stdout.decode("utf-8").strip()

    def new_repo(self, name, remote=None):
        folder = self.root / name
        folder.mkdir()
        self.git(folder, "init", "-q")
        self.git(folder, "symbolic-ref", "HEAD", "refs/heads/main")
        if remote:
            self.git(folder, "remote", "add", "origin", remote)
        self.commit(folder)
        return folder

    def commit(self, folder):
        self.git(folder, "commit", "-q", "--allow-empty", "-m", "Work in " + folder.name)
        return self.git(folder, "rev-parse", "HEAD")

    def push(self, folder, branch="main"):
        """What a push leaves behind in the clone."""
        self.git(folder, "update-ref", "refs/remotes/origin/" + branch, branch)

    def run_both(self, *arguments):
        """Run a command that should succeed. Returns its output and its warnings."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = swimlanes.main(list(arguments))
        self.assertEqual(code, 0, err.getvalue())
        return out.getvalue(), err.getvalue()

    def record(self, *arguments):
        return self.run_both("update", "--session", "s1", *arguments)[1]

    def refresh(self):
        return self.run_both("refresh")

    def recorded(self, repo_dir, sha):
        """Record one commit without any warning, and return what was saved."""
        self.assertEqual(self.record("--repo-dir", str(repo_dir), "--commit", sha), "")
        return self.nodes()[-1]["commits"][-1]


class CommitTests(TestCase):
    def test_a_short_hash_is_enough(self):
        sha = self.commit(self.shop)
        self.push(self.shop)
        self.answers(self.pulls(sha))
        self.assertEqual(self.recorded(self.shop, sha[:8]), {
            "hash": sha, "repo": "acme/shop", "branch": "main", "pushedToOrigin": True, "pr": None})
        self.assertEqual(self.nodes()[0]["repositoriesTouched"], ["acme/shop"])
        self.assertEqual(self.nodes()[0]["directoriesTouched"], [str(self.shop)])
        # The short and full forms are one commit, in either order.
        self.recorded(self.shop, sha)
        self.record("--commit", sha[:8])
        self.assertEqual([c["hash"] for c in self.nodes()[0]["commits"]], [sha])

    def test_a_commit_found_later_replaces_its_short_hash(self):
        sha = self.commit(self.shop)
        self.assertIn("--repo-dir", self.record("--commit", sha[:8]))
        self.assertEqual(self.nodes()[0]["commits"][0]["hash"], sha[:8])
        self.recorded(self.shop, sha[:8])
        self.assertEqual([c["hash"] for c in self.nodes()[0]["commits"]], [sha])

    def test_a_commit_in_a_pr(self):
        self.git(self.shop, "checkout", "-q", "-b", "fix")
        sha = self.commit(self.shop)
        self.push(self.shop, "fix")
        self.answers(self.pulls(sha, pull(5, "other", merged=True), pull(7, "fix")))
        self.assertEqual(self.recorded(self.shop, sha), {
            "hash": sha, "repo": "acme/shop", "branch": "fix", "pushedToOrigin": True, "pr": PR})

    def test_an_unpushed_commit(self):
        self.push(self.shop)
        sha = self.commit(self.shop)
        self.assertEqual(self.recorded(self.shop, sha), {
            "hash": sha, "repo": "acme/shop", "branch": "main", "pushedToOrigin": False, "pr": None})

    def test_a_pushed_commit_whose_branch_is_gone_from_origin(self):
        sha = self.commit(self.shop)
        self.answers(self.pulls(sha, pull(merged=True)))
        commit = self.recorded(self.shop, sha)
        self.assertEqual((commit["pushedToOrigin"], commit["pr"]), (True, PR))

    def test_a_worktree(self):
        tree = self.root / "shop-fix"
        self.git(self.shop, "worktree", "add", "-q", "-b", "fix", str(tree))
        sha = self.commit(tree)
        commit = self.recorded(tree, sha)
        self.assertEqual((commit["repo"], commit["branch"]), ("acme/shop", "fix"))
        # A worktree of a repository with no remote is named after the main clone.
        self.git(self.shop, "remote", "remove", "origin")
        self.assertEqual(swimlanes.describe_repo(str(tree)), ("shop", None))

    def test_a_merged_commit_keeps_the_branch_it_was_made_on(self):
        self.git(self.shop, "checkout", "-q", "-b", "fix")
        sha = self.commit(self.shop)
        self.git(self.shop, "checkout", "-q", "main")
        self.git(self.shop, "merge", "-q", "--no-ff", "-m", "Merge", "fix")
        self.assertEqual(self.recorded(self.shop, sha)["branch"], "fix")
        self.git(self.shop, "branch", "-q", "-D", "fix")
        self.answers(self.pulls(sha, pull(merged=True)))
        self.assertEqual(swimlanes.complete_commit(
            swimlanes.complete_record(sha, swimlanes.COMMIT_FIELDS), [self.shop], swimlanes.GitHub())[0]["branch"],
            "fix")

    def test_a_detached_head(self):
        self.git(self.shop, "checkout", "-q", "--detach")
        sha = self.commit(self.shop)
        self.assertEqual(self.recorded(self.shop, sha), {
            "hash": sha, "repo": "acme/shop", "branch": None, "pushedToOrigin": False, "pr": None})
        self.git(self.shop, "update-ref", "refs/remotes/origin/fix", sha)
        self.answers(self.pulls(sha))
        self.assertEqual(self.recorded(self.shop, sha)["branch"], "fix")

    def test_no_remote(self):
        folder = self.new_repo("Zoë's notes")
        sha = self.commit(folder)
        self.assertEqual(self.recorded(folder, sha), {
            "hash": sha, "repo": "Zoë's notes", "branch": "main", "pushedToOrigin": False, "pr": None})
        self.assertEqual(self.nodes()[0]["repositoriesTouched"], ["Zoë's notes"])
        self.assertEqual(self.calls(), [])

    def test_a_real_push_to_an_origin_that_is_a_folder(self):
        self.git(self.root, "init", "-q", "--bare", "origin.git")
        folder = self.new_repo("local", str(self.root / "origin.git"))
        sha = self.commit(folder)
        self.assertFalse(self.recorded(folder, sha)["pushedToOrigin"])
        self.git(folder, "push", "-q", "origin", "main")
        self.assertEqual(self.refresh()[0], "Checked 1 commit(s) and 0 PR(s). Updated 1.\n")
        commit = self.nodes()[0]["commits"][0]
        self.assertEqual((commit["repo"], commit["pushedToOrigin"]), ("local", True))

    def test_commits_in_two_repositories(self):
        other = self.new_repo("api", "https://gitlab.com/acme/tools/api.git")
        shas = [self.commit(self.shop), self.commit(other)]
        self.record("--dir", str(self.shop), "--dir", str(other), "--commit", shas[0], "--commit", shas[1],
                    "--repo", "acme/shop")
        node, = self.nodes()
        self.assertEqual([(c["hash"], c["repo"]) for c in node["commits"]],
                         [(shas[0], "acme/shop"), (shas[1], "acme/tools/api")])
        self.assertEqual(node["repositoriesTouched"], ["acme/shop", "acme/tools/api"])
        self.assertEqual(node["directoriesTouched"], [str(self.shop), str(other)])
        self.assertFalse([call for call in self.calls() if "tools" in call])

    def test_given_values_are_kept(self):
        sha = self.commit(self.shop)
        self.update(directoriesTouched=[str(self.shop)], commits=[{"hash": sha, "branch": "mine", "repo": "a/b"}])
        commit, = self.nodes()[0]["commits"]
        self.assertEqual((commit["branch"], commit["repo"]), ("mine", "a/b"))

    def test_something_that_is_not_a_commit(self):
        before = self.page()
        for wrong in ("no-such-branch", "--all", "a\0b", ""):
            with self.subTest(wrong):
                self.run_command("update", "--session", "s1", "--commit=" + wrong, fails=True)
        self.assertEqual(self.page(), before)

    def test_remotes(self):
        for url, expected in (
                ("https://github.com/acme/shop", ("acme/shop", "github.com")),
                ("https://user:secret@github.com/acme/shop.git/", ("acme/shop", "github.com")),
                ("ssh://git@ssh.github.com:443/acme/shop.git", ("acme/shop", "github.com")),
                ("git@github-work:acme/my.shop.git", ("acme/my.shop", "github.com")),
                ("git@github.acme.com:acme/shop.git", ("acme/shop", "github.acme.com")),
                ("git@gitlab.com:acme/tools/shop.git", ("acme/tools/shop", None)),
                ("../shop.git", ("shop", None)), ("file:///srv/other.git", ("shop", None)),
                ("C:\\repos\\other.git", ("shop", None)), ("C:/repos/other.git", ("shop", None))):
            with self.subTest(url):
                self.git(self.shop, "config", "remote.origin.url", url)
                self.assertEqual(swimlanes.describe_repo(str(self.shop)), expected)


class PrTests(TestCase):
    def test_a_url_is_enough(self):
        self.answers({PR: MERGED})
        self.assertEqual(self.record("--pr", PR + "/files?w=1"), "")
        node, = self.nodes()
        self.assertEqual(node["prs"], [{"url": PR, "repo": "acme/shop", "branch": "fix", "merged": True,
                                        "dateCreated": "2026-01-31T18:00:00Z"}])
        self.assertEqual(node["repositoriesTouched"], ["acme/shop"])

    def test_gh_that_fails_saves_what_is_known(self):
        sha = self.commit(self.shop)
        self.push(self.shop)
        for answer in (OFFLINE, SIGNED_OUT, {"error": "gh: Not Found (HTTP 404)", "code": 1}):
            with self.subTest(answer["error"]):
                self.answers({"*": answer})
                warning = self.record("--repo-dir", str(self.shop), "--commit", sha, "--pr", PR)
                self.assertIn(answer["error"][:20], warning)
                self.assertEqual(len(warning.splitlines()), 1)
                node, = self.nodes()
                self.assertEqual(node["commits"], [{"hash": sha, "repo": "acme/shop", "branch": "main",
                                                    "pushedToOrigin": True, "pr": None}])
                self.assertEqual(node["prs"], [{"url": PR, "repo": "acme/shop", "branch": None, "merged": None,
                                                "dateCreated": None}])

    def test_gh_that_is_missing_or_hangs(self):
        find = swimlanes.shutil.which
        with mock.patch.object(swimlanes.shutil, "which", lambda name: None if name == "gh" else find(name)):
            self.assertIn("isn't installed", self.record("--pr", PR))
        run = swimlanes.run_tool

        def hang(program, *arguments):
            if program == "git":
                return run(program, *arguments)
            raise subprocess.TimeoutExpired(program, 20)
        with mock.patch.object(swimlanes, "run_tool", hang):
            self.assertIn("didn't answer", self.record("--pr", PR))
        self.assertEqual(self.nodes()[0]["prs"][0]["repo"], "acme/shop")

    def test_lookups_happen_without_the_lock(self):
        run, held = swimlanes.run_tool, []
        sha = self.commit(self.shop)

        def check(*arguments):
            fd = os.open(self.home / "swimlanes.lock", os.O_RDWR)
            try:
                free = swimlanes.try_lock(fd)
                if free:
                    swimlanes.unlock(fd)
                held.append(not free)
            finally:
                os.close(fd)
            return run(*arguments)
        # One at a time, so that these checks don't get in each other's way.
        with mock.patch.object(swimlanes, "run_tool", check), mock.patch.object(swimlanes, "LOOKUPS_AT_ONCE", 1):
            self.record("--repo-dir", str(self.shop), "--commit", sha, "--pr", PR)
            self.refresh()
        self.assertGreater(len(held), 5)
        self.assertNotIn(True, held)


class RefreshTests(TestCase):
    def test_updates_what_was_pushed_and_merged(self):
        sha = self.commit(self.shop)
        self.answers({PR: OPEN})
        self.record("--repo-dir", str(self.shop), "--commit", sha, "--pr", PR)
        before = self.page()
        self.assertIn("Updated 0.", self.refresh()[0])
        self.assertEqual(self.page(), before)
        self.push(self.shop)
        self.answers(dict(self.pulls(sha, pull(merged=True)), **{PR: MERGED}))
        self.assertEqual(self.refresh(), ("Checked 1 commit(s) and 1 PR(s). Updated 2.\n", ""))
        node, = self.nodes()
        self.assertEqual((node["commits"][0]["pushedToOrigin"], node["commits"][0]["pr"], node["prs"][0]["merged"]),
                         (True, PR, True))
        self.assert_consistent()

    def test_skips_settled_and_archived_work(self):
        sha = self.commit(self.shop)
        self.push(self.shop)
        self.answers(dict(self.pulls(sha), **{PR: MERGED}))
        self.record("--repo-dir", str(self.shop), "--commit", sha, "--pr", PR)
        self.calls()
        self.assertIn("Nothing to refresh", self.refresh()[0])
        self.answers({PR.replace("7", "8"): OPEN})
        self.record("--pr", PR.replace("7", "8"))
        self.run_command("done", self.lanes()[0]["swimlaneName"])
        self.calls()
        self.assertIn("Nothing to refresh", self.refresh()[0])
        self.assertEqual(self.calls(), [])

    def test_a_removed_worktree(self):
        tree = self.root / "shop-fix"
        self.git(self.shop, "worktree", "add", "-q", "-b", "fix", str(tree))
        sha = self.commit(tree)
        self.recorded(tree, sha)
        self.git(self.shop, "worktree", "remove", "--force", str(tree))
        self.assertIn("Could not check 1.", self.refresh()[0])
        self.assertFalse(self.nodes()[0]["commits"][0]["pushedToOrigin"])
        self.answers(self.pulls(sha, pull(merged=True)))
        self.assertIn("Updated 1.", self.refresh()[0])
        self.assertEqual(self.nodes()[0]["commits"], [
            {"hash": sha, "repo": "acme/shop", "branch": "fix", "pushedToOrigin": True, "pr": PR}])

    def test_a_gh_that_fails_changes_nothing(self):
        self.answers({PR: OPEN})
        self.record("--pr", PR)
        before = self.page()
        self.answers({"*": OFFLINE})
        out, warning = self.refresh()
        self.assertIn("Could not check 1.", out)
        self.assertIn("error connecting", warning)
        self.assertEqual(self.page(), before)

    def test_never_undoes_what_another_agent_settled(self):
        self.answers({PR: MERGED})
        self.record("--pr", PR)
        before = self.nodes()
        swimlanes.submit("refresh", commits=[], prs=[{"was": PR, "now": dict(before[0]["prs"][0], merged=False)}])
        self.assertEqual(self.nodes(), before)


if __name__ == "__main__":
    unittest.main()
