#!/usr/bin/env python3
"""Keep one history of everything a person and their coding agents are working on.

Agents run this command. They never open or edit swimlanes.html themselves. The rules it follows
are in docs/data-format.md, and the reasons are in architecture/adrs/.

How this file is laid out:

    Settings        folders, lock timing, credential patterns
    Text            cleaning, goals, names, JSON
    Files           the write lock, safe replacement, the pending folder
    Store           the page in memory: swimlanes, nodes, session notes
    Git and GitHub  looking up commits and PRs
    Changes         what each kind of write does to the store (@change)
    Commands        what the user types (@command)
    Hooks           recording turns automatically: hook, install, uninstall, doctor
    Skill and rule  what `install` tells every agent about this command

To add a command, write one function under "Commands" with @command above it. To add a kind of
write, add one function under "Changes" with @change. Nothing else needs to be registered.
"""

import argparse
import contextlib
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
import unicodedata
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

# ---------------------------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------------------------

SCHEMA_VERSION = 1
WINDOWS = os.name == "nt"

# See architecture/adrs/0003-operating-system-file-lock.md
LOCK_ATTEMPTS = 3
LOCK_ATTEMPT_SECONDS = 10
QUICK_LOCK_SECONDS = 2
LOCK_POLL_SECONDS = 0.05
REPLACE_SECONDS = 5  # Windows only: how long to retry while another program has the file open

DONE_LINE = "Mark this swimlane done: "
REPLY_BREAK = "\n\n---\n\n"  # between replies that share a node
STARTER_PAGE = Path(__file__).resolve().parent / "starter" / "swimlanes.html"

# Text that is clearly a credential. Group 1, where there is one, is kept.
CREDENTIALS = [re.compile(pattern, re.ASCII) for pattern in (
    r"(?s)-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
    r"\bsk-(?=[\w-]*\d)[\w-]{20,}",                                  # Anthropic, OpenAI
    r"\b(?:[rs]k_(?:live|test)|whsec)_\w{16,}",                      # Stripe
    r"\b(?:gh[pousr]_\w{30,}|github_pat_\w{30,}|glpat-[\w-]{20,})",  # GitHub, GitLab
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",                                # AWS
    r"\b(?:AIza[\w-]{35}|ya29\.[\w-]{20,}|GOCSPX-[\w-]{20,})",       # Google
    r"\b(?:xox[a-z]|xapp)-[\w-]{10,}",                               # Slack
    r"\b(?:npm_\w{30,}|pypi-[\w-]{40,}|hf_\w{30,}|tskey-[\w-]{16,})",
    r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]+",                       # JSON web tokens
    r"(?i)(\bbearer\s+)[\w.~+/=-]{20,}",
    r"(\b[a-zA-Z][\w+.-]{1,20}://[^\s/:@]*:)[^\s/@]+(?=@)",          # password in a URL
    r"(?i)((?:(?:api|access|secret|private|auth)[_-]?key|secret|token|password)[\"']?\s*[:=]\s*[\"']?)"
    r"(?=[\w+/=-]*\d)(?=[\w+/=-]*[a-z])[\w+/=-]{16,}(?![\w+/=.(\[-])",  # API_KEY=long-value-1
)]


class Problem(Exception):
    """Something the agent or person should be told about, in plain words."""


class LockBusy(Problem):
    """Another process held the write lock for the whole wait."""


class NoSwimlane(Problem):
    """The session has no swimlane yet."""


def home():
    """The data folder. SWIMLANES_HOME overrides the default."""
    chosen = os.environ.get("SWIMLANES_HOME")
    return Path(absolute(chosen)) if chosen else Path.home() / "agent-swimlanes"


def page_path():
    return home() / "swimlanes.html"


def notes_path():
    return home() / "session-notes.json"


def links_path():
    return home() / "links"


def absolute(folder):
    return os.path.abspath(os.path.expanduser(folder))


# ---------------------------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------------------------

# These point at existing things, so they are used exactly as given.
IDENTIFIERS = ("type", "at", "session", "swimlaneName", "parent")


def clean(value):
    """Redact credentials and drop characters UTF-8 can't hold, in every string inside value."""
    if isinstance(value, str):
        value = value.encode("utf-8", "replace").decode("utf-8")
        for pattern in CREDENTIALS:
            value = pattern.sub(lambda m: (m.group(1) if m.re.groups else "") + "[redacted]", value)
        return value
    if isinstance(value, list):
        return [clean(item) for item in value]
    if isinstance(value, dict):
        return {key: item if key in IDENTIFIERS else clean(item) for key, item in value.items()}
    return value


def encode(value):
    """One line of JSON that can't close the script tag it is stored in."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def when(timestamp):
    return datetime.fromisoformat(timestamp)


def one_line(text, limit=None):
    text = " ".join(text.split())
    return text[:limit - 1].rstrip() + "…" if limit and len(text) > limit else text


def provisional_goal(text):
    """The first 12 words, not going past a REPLY_BREAK, so adding a later reply doesn't change it.

    The length limit is for languages that don't put spaces between words.
    """
    return one_line(" ".join(text.partition(REPLY_BREAK)[0].split()[:12]), 120) or "Untitled"


def build_name(timestamp, goal):
    """yyyy-mm-dd-hh-mm-ss-the-goal-in-kebab-case, with the goal cut at a word near 80 characters."""
    plain = goal.replace("'", "").replace("\u2019", "")
    plain = unicodedata.normalize("NFKD", plain).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    if len(slug) > 80:
        slug = slug[:81].rpartition("-")[0] or slug[:80]
    return when(timestamp).strftime("%Y-%m-%d-%H-%M-%S-") + (slug or "untitled")


# ---------------------------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------------------------

if WINDOWS:
    import msvcrt

    # Windows won't let anyone read a locked byte, so lock one far past the holder's details.
    LOCK_OFFSET = 1 << 30

    def try_lock(fd):
        os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def unlock(fd):
        os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def try_lock(fd):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False

    def unlock(fd):
        fcntl.flock(fd, fcntl.LOCK_UN)


def lock_holder(path):
    """Describe the process holding the lock, from the details it left in the lock file."""
    try:
        holder = json.loads(path.read_text(encoding="utf-8"))
        who = [holder["agent"], holder["session"] and "session " + holder["session"],
               "process {}".format(holder["pid"]), "since " + holder["since"]]
        return "`{}` ({})".format(holder["command"], ", ".join(part for part in who if part))
    except (OSError, ValueError, KeyError, TypeError):
        return "a program that left no details"


@contextlib.contextmanager
def write_lock(command, agent=None, session=None, quick=False):
    """Hold the write lock. The operating system frees it if this process dies."""
    path = home() / "swimlanes.lock"
    if not path.parent.is_dir():
        raise Problem("There is no swimlane file yet. Create it with: swimlanes.py init")
    attempts, seconds = (1, QUICK_LOCK_SECONDS) if quick else (LOCK_ATTEMPTS, LOCK_ATTEMPT_SECONDS)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    try:
        for attempt in range(1, attempts + 1):
            deadline = time.monotonic() + seconds
            locked = try_lock(fd)
            while not locked and time.monotonic() < deadline:
                time.sleep(LOCK_POLL_SECONDS * random.uniform(0.5, 1.5))
                locked = try_lock(fd)
            if locked:
                break
            if attempt < attempts:
                print("Waiting for the write lock, held by {}. Attempt {} of {} failed.".format(
                    lock_holder(path), attempt, attempts), file=sys.stderr)
        else:
            raise LockBusy(
                "NOT SAVED: the swimlane file is locked by {}. Tried {} time(s) over {:g} seconds. "
                "Report this problem to the person you are working with, including who holds the "
                "lock.".format(lock_holder(path), attempts, attempts * seconds))
        try:
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, json.dumps({"command": command, "agent": agent, "session": session,
                                     "pid": os.getpid(), "since": time.strftime("%H:%M:%S")}).encode())
            yield
        finally:
            os.ftruncate(fd, 0)
            unlock(fd)
    finally:
        os.close(fd)


def patiently(action):
    """Windows refuses to open or replace a file while some other programs use it, so retry there."""
    deadline = time.monotonic() + REPLACE_SECONDS
    while True:
        try:
            return action()
        except PermissionError:
            if not WINDOWS or time.monotonic() > deadline:
                raise
            time.sleep(LOCK_POLL_SECONDS)


def replace_file(path, text):
    """Write text beside path, then swap it in, so a reader or a crash never sees half a file."""
    path = Path(os.path.realpath(path))
    temporary = path.with_name("{}.{}.tmp".format(path.name, os.getpid()))
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as file:
            file.write(text.encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
        patiently(lambda: os.replace(temporary, path))
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def read_page():
    try:
        return patiently(page_path().read_bytes).decode("utf-8")
    except FileNotFoundError:
        raise Problem("There is no swimlane file at {}. Create it with: swimlanes.py init"
                      .format(page_path())) from None
    except UnicodeDecodeError:
        raise Problem("{} is damaged: it isn't valid UTF-8. Nothing was changed. Tell the person."
                      .format(page_path())) from None


def save_pending(fields):
    """Leave a change for the next writer to apply. File names sort in the order things happened."""
    folder = home() / "pending"
    folder.mkdir(mode=0o700, exist_ok=True)
    moment = when(fields["at"]).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S.%f")
    replace_file(folder / "{}-{}-{:08x}.json".format(moment, os.getpid(), random.getrandbits(32)),
                 encode(fields) + "\n")


# ---------------------------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------------------------

# Used only when starter/swimlanes.html isn't there.
BUILT_IN_PAGE = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Swimlanes</title></head>
<body>
<h1>Swimlanes</h1>
<ul id="lanes"></ul>
<script type="application/json" id="swimlane-settings">
</script>
<script type="application/x-ndjson" id="swimlane-data">
</script>
<script>
for (const line of document.getElementById("swimlane-data").textContent.split("\\n")) {
  if (!line.trim()) continue;
  const lane = JSON.parse(line), item = document.createElement("li");
  item.textContent = lane.nodes[0].timestamp + " (" + lane.status + ") " + lane.nodes[0].goal;
  document.getElementById("lanes").prepend(item);
}
</script>
</body>
</html>
"""


def tag_span(page, tag):
    """Where the contents of a data tag start and end."""
    found = list(re.finditer(r"<script\b[^>]*\bid=[\"']{}[\"'][^>]*>".format(tag), page))
    end = page.find("</script>", found[0].end()) if len(found) == 1 else -1
    if end < 0:
        raise Problem("{} is damaged: it should hold exactly one {} tag. Nothing was changed. "
                      "Tell the person.".format(page_path(), tag))
    return found[0].end(), end


def fill_page(page, settings, lines):
    """Put settings and swimlane lines into a page, replacing whatever its data tags held."""
    for tag, body in (("swimlane-settings", [encode(settings)]), ("swimlane-data", lines)):
        start, end = tag_span(page, tag)
        page = page[:start] + "\n" + "".join(line + "\n" for line in body) + page[end:]
    return page


# What reading a damaged swimlane can raise.
DAMAGE = (ValueError, KeyError, IndexError, TypeError)


# A status line reads the name from the title, so keep the title to the name alone.
LINK_PAGE = """<!DOCTYPE html>
<meta charset="utf-8">
<title>{name}</title>
<script>location.replace("../swimlanes.html#{name}")</script>
<a href="../swimlanes.html#{name}">Open the swimlane</a>
"""
LINK_SESSION = re.compile(r"[A-Za-z0-9_-]{1,100}")
LINKS_KEPT = 200


class Lane:
    """One swimlane. Its line is parsed only when needed, which keeps writes fast."""

    def __init__(self, line=None, data=None):
        self.line, self.parsed = line, data

    @property
    def data(self):
        if self.parsed is None:
            self.parsed = json.loads(self.line)
        return self.parsed

    @property
    def nodes(self):
        return self.data["nodes"]

    @property
    def name(self):
        return self.data["swimlaneName"]

    @property
    def started(self):
        return when(self.nodes[0]["timestamp"])

    def may_contain(self, text):
        return self.parsed is not None or encode(text) in self.line

    def dump(self):
        return self.line if self.parsed is None else encode(self.parsed)


class Store:
    """The page and its data in memory. Use open_store() to change it, and read_store() to look."""

    def __init__(self, page):
        self.page = page
        start, end = tag_span(page, "swimlane-settings")
        try:
            self.settings = json.loads(page[start:end])
            version, self.user = self.settings["schemaVersion"], self.settings["userName"]
        except DAMAGE:
            raise Problem("The settings in {} are damaged. Nothing was changed. Tell the person."
                          .format(page_path())) from None
        if version != SCHEMA_VERSION:
            raise Problem("{} uses data format {}, but this swimlanes.py knows format {}. Update your "
                          "clone.".format(page_path(), version, SCHEMA_VERSION))
        start, end = tag_span(page, "swimlane-data")
        self.lanes = [Lane(line.strip()) for line in page[start:end].split("\n") if line.strip()]
        self.applied = []  # pending files to delete once their changes are saved
        self.touched = set()  # sessions whose link may need to change
        # Short-lived facts about each session's turn. See architecture/adrs/0008-session-notes.md
        try:
            self.notes = json.loads(notes_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.notes = {}
        self.saved_notes = encode(self.notes)

    def apply(self, fields):
        if fields["type"] not in CHANGES:
            raise Problem("Unknown kind of change: {}".format(fields["type"]))
        self.touched.add(fields.get("session"))
        return CHANGES[fields["type"]](self, fields)

    def apply_pending(self, saving):
        for file in sorted((home() / "pending").glob("*.json")):
            try:
                self.apply(json.loads(file.read_text(encoding="utf-8")))
                self.applied.append(file)
            except FileNotFoundError:
                pass  # another writer has just applied it
            except (Problem,) + DAMAGE as error:
                if saving:  # set it aside, so that one bad change can't block every writer
                    aside = file.with_suffix(".failed")
                    patiently(lambda: file.replace(aside))
                    print("Set aside a pending change that could not be applied: {} ({})".format(
                        aside, error), file=sys.stderr)

    def save(self):
        """Call only while holding the write lock."""
        real_path = Path(os.path.realpath(page_path()))
        for leftover in real_path.parent.glob(real_path.name + ".*.tmp"):
            with contextlib.suppress(OSError):  # from a writer that was killed
                leftover.unlink()
        page = fill_page(self.page, self.settings, [lane.dump() for lane in self.lanes])
        replace_file(page_path(), page)
        if encode(self.notes) != self.saved_notes:
            recent = dict(list(self.notes.items())[-200:])  # forget sessions that never finished
            replace_file(notes_path(), encode(recent) + "\n")
        for file in self.applied:
            with contextlib.suppress(OSError):  # applying it twice is harmless
                file.unlink()
        with contextlib.suppress(OSError):  # the history is saved, and a link is only a convenience
            self.save_links()

    def save_links(self):
        """Give each session that changed a small page that opens the dashboard at its swimlane.

        See architecture/adrs/0021-links-to-a-swimlane.md
        """
        for session in self.touched:
            if not LINK_SESSION.fullmatch(session or ""):
                continue  # not safe as a file name
            lane = self.current_lane(session)
            if lane is None:
                continue
            path, text = links_path() / (session + ".html"), LINK_PAGE.format(name=quote(lane.name))
            with contextlib.suppress(OSError):
                if path.read_text(encoding="utf-8") == text:
                    continue
            links_path().mkdir(mode=0o700, exist_ok=True)
            replace_file(path, text)
            links = sorted(links_path().glob("*.html"), key=lambda link: link.stat().st_mtime, reverse=True)
            for old in links[LINKS_KEPT:]:
                old.unlink()

    # Finding things

    def readable_lanes(self):
        """Every swimlane that can be parsed. A damaged line stays in the file as it is."""
        for number, lane in enumerate(self.lanes, 1):
            try:
                lane.started, lane.name
            except DAMAGE:
                lane.parsed = None
                print("Skipped a damaged swimlane: line {} of the data.".format(number), file=sys.stderr)
            else:
                yield lane

    def lanes_where(self, text, matches):
        """The swimlanes that contain text as a whole value and match."""
        found = []
        for lane in self.lanes:
            try:
                if lane.may_contain(text) and matches(lane):
                    found.append(lane)
            except DAMAGE:
                lane.parsed = None
        return found

    def session_lanes(self, session):
        return self.lanes_where(session, lambda lane: any(s["id"] == session for s in lane.data["sessions"]))

    def current_lane(self, session, at=None):
        """The newest swimlane that lists the session, as things stood at the given time."""
        lanes = sorted(self.session_lanes(session), key=lambda lane: lane.started)
        earlier = [lane for lane in lanes if at and lane.started <= when(at)]
        return (earlier or lanes or [None])[-1]

    def require_lane(self, session, at=None):
        lane = self.current_lane(session, at)
        if lane is None:
            raise NoSwimlane("No swimlane lists session {}. Record its prompt first with: "
                             "swimlanes.py prompt".format(session))
        return lane

    def named_lane(self, name):
        found = self.lanes_where(name, lambda lane: lane.name == name)
        if found:
            return found[0]
        # A swimlane is renamed once, when its real goal is set. Its start time stays the same.
        similar = [lane.name for lane in self.readable_lanes()
                   if len(name) >= 19 and lane.name[:19] == name[:19]]
        raise Problem("No swimlane is named {}. {}".format(
            name, "Did you mean: " + ", ".join(similar) if similar else "See: swimlanes.py list --all"))

    def is_reply(self, node):
        return node["actor"] == self.user

    def current_prompt(self, lane, at):
        """The newest prompt in a swimlane, as things stood at the given time."""
        prompts = [node for node in lane.nodes if not self.is_reply(node)]
        earlier = [node for node in prompts if when(node["timestamp"]) <= when(at)]
        return (earlier or prompts)[-1]

    def only_marks_done(self, fields):
        """Whether the session's turn is only a "mark this swimlane done" prompt, which isn't recorded."""
        since = self.notes.get(fields["session"], {}).get("skipTurnFrom")
        return bool(since) and when(since) <= when(fields["at"])

    # Changing things

    def unique(self, name, taken):
        candidate, number = name, 2
        while self.lanes_where(candidate, lambda lane: taken(lane, candidate)):
            candidate, number = "{}-{}".format(name, number), number + 1
        return candidate

    def name_node(self, node):
        node["name"] = self.unique(
            build_name(node["timestamp"], node["goal"]),
            lambda lane, name: any(n is not node and n["name"] == name for n in lane.nodes))

    def name_lane(self, lane):
        root = lane.nodes[0]
        lane.data["swimlaneName"] = self.unique(
            build_name(root["timestamp"], root["goal"]),
            lambda other, name: other is not lane and other.name == name)
        for node in lane.nodes:
            node["swimlaneName"] = lane.name

    def new_node(self, fields, actor, start_directory):
        node = {"swimlaneName": None, "name": None, "goal": provisional_goal(fields["text"]),
                "promptOrInstructions": fields["text"], "timestamp": fields["at"], "parent": None,
                "actor": actor, "workCompleted": [], "startDirectory": start_directory,
                "directoriesTouched": [], "repositoriesTouched": [], "commits": [], "prs": []}
        self.name_node(node)
        return node

    def new_lane(self, sessions, nodes):
        lane = Lane(data={"schemaVersion": SCHEMA_VERSION, "swimlaneName": None, "status": "active",
                          "doneAt": None, "sessions": sessions, "nodes": nodes})
        nodes[0]["parent"] = None
        self.name_lane(lane)
        self.lanes.append(lane)
        return lane

    def add_node(self, lane, node):
        """Add a node after the newest one. If its write was held up, put it where it belongs in time."""
        nodes, place = lane.nodes, len(lane.nodes)
        while place > 1 and when(nodes[place - 1]["timestamp"]) > when(node["timestamp"]):
            place -= 1
        node["swimlaneName"], node["parent"] = lane.name, nodes[place - 1]["name"]
        if place < len(nodes) and nodes[place]["parent"] == node["parent"]:
            nodes[place]["parent"] = node["name"]
        nodes.insert(place, node)

    def has_provisional_goal(self, node):
        return node["goal"] == provisional_goal(node["promptOrInstructions"])

    def set_goal(self, lane, node, goal):
        """Set a goal. The names built from it change only while the old goal is provisional."""
        rename = self.has_provisional_goal(node)
        node["goal"] = goal
        if not rename:
            return
        old = node["name"]
        self.name_node(node)
        for child in lane.nodes:
            if child["parent"] == old:
                child["parent"] = node["name"]
        if node is lane.nodes[0]:
            self.name_lane(lane)


def read_store():
    """The current data, including pending changes, without taking the lock. Never save the result."""
    store = Store(read_page())
    store.apply_pending(saving=False)
    return store


@contextlib.contextmanager
def open_store(command, agent=None, session=None, quick=False):
    """Lock, read, let the caller change the store, then save. An error leaves the file untouched."""
    with write_lock(command, agent, session, quick):
        store = Store(read_page())
        store.apply_pending(saving=True)
        yield store
        store.save()


# ---------------------------------------------------------------------------------------------
# Git and GitHub
# ---------------------------------------------------------------------------------------------

# Everything here can be slow, so call it before taking the write lock. It only reads: it never
# fetches or changes a repository. See architecture/adrs/0009-looking-up-commits-and-prs.md

LOOKUP_SECONDS = 20  # how long one git or gh command may take
LOOKUPS_AT_ONCE = 8

REMOTE = re.compile(r"(?:\w[\w+.-]*://(?:[^@/]*@)?([^/:]+)(?::\d+)?/|(?:[^@/\\:]+@)?([^/\\:]{2,}):(?!//))"
                    r"/*(.+?)(?:\.git)?/*")
PR_URL = re.compile(r"https?://([\w.-]+)/([\w.-]+/[\w.-]+)/pull/(\d+)(?:[/?#].*)?", re.ASCII)


def run_tool(program, *arguments):
    """Run git or gh without letting it ask questions."""
    environment = {name: value for name, value in os.environ.items()
                   if name not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
    environment.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GH_PROMPT_DISABLED="1",
                       GH_NO_UPDATE_NOTIFIER="1", NO_COLOR="1")
    return subprocess.run([program, *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=environment, timeout=LOOKUP_SECONDS)


def git(folder, *arguments):
    """What a git command prints, or None if it fails."""
    try:
        result = run_tool("git", "-C", str(folder), *arguments)
    except (OSError, ValueError, subprocess.SubprocessError):  # ValueError: a null character
        return None
    return result.stdout.decode("utf-8", "replace").strip() if result.returncode == 0 else None


def github_host(host):
    """The host to give gh, or None if this isn't GitHub. SSH settings often use names like github-work."""
    host = host.lower()
    if host in ("github.com", "ssh.github.com") or host.startswith("github.com-") \
            or ("github" in host and "." not in host):
        return "github.com"
    enterprise = "github" in host or host.endswith(".ghe.com") or host == os.environ.get("GH_HOST", "").lower()
    return host if enterprise else None


class GitHub:
    """Asks the gh command. If gh can't work at all, it is asked only once."""

    def __init__(self):
        self.program = shutil.which("gh")
        self.down = None if self.program else "the gh command isn't installed"
        self.problems = {}  # in place of an ordered set

    def ask(self, *arguments):
        """The JSON that gh prints, or None. An unknown commit isn't a problem: it just isn't on GitHub."""
        if self.down is None:
            try:
                result = run_tool(self.program, *arguments)
            except (OSError, subprocess.SubprocessError):
                self.down = "gh didn't answer"
            else:
                if result.returncode == 0:
                    try:
                        return json.loads(result.stdout.decode("utf-8", "replace"))
                    except ValueError:
                        self.problems["gh gave an answer that isn't JSON"] = True
                        return None
                error = one_line(result.stderr.decode("utf-8", "replace"), 200) or "gh failed"
                if "HTTP 422" in error:
                    return None
                # gh uses exit code 4 when it is signed out.
                if result.returncode == 4 or "gh auth login" in error or "error connecting" in error:
                    self.down = error
                else:
                    self.problems[error] = True
        if self.down is not None:
            self.problems[self.down] = True
        return None

    def pulls_with(self, sha, host, repo):
        """The PRs that contain a commit, or None if the commit isn't on GitHub or gh can't tell."""
        if host is None or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or "", re.ASCII):
            return None
        found = self.ask("api", "--hostname", host, "repos/{}/commits/{}/pulls".format(repo, sha))
        return found if isinstance(found, list) else None


def describe_repo(folder):
    """The repository's name as organization/repo, and its GitHub host if it has one."""
    remote = REMOTE.fullmatch(git(folder, "remote", "get-url", "origin") or "")
    if remote:
        return remote.group(3), github_host(remote.group(1) or remote.group(2))
    # No remote, or one that is just a folder. A worktree is named after its main clone.
    top = git(folder, "rev-parse", "--show-toplevel") or folder
    shared = Path(os.path.abspath(os.path.join(top, git(top, "rev-parse", "--git-common-dir") or ".git")))
    if shared.name == ".git":
        return shared.parent.name, None
    return (Path(top).name if ".git" in shared.parts else shared.name.removesuffix(".git")), None


def commit_branch(folder, sha):
    """The branch a commit was made on, and whether that is certain rather than a guess.

    A commit is on the main line of its own branch. In a branch that merged it, it is off to the side.
    """
    current = git(folder, "symbolic-ref", "--quiet", "HEAD")
    for place in ("refs/heads/", "refs/remotes/origin/"):
        refs = (git(folder, "for-each-ref", "--contains", sha, "--format=%(refname)", place) or "").split("\n")
        refs = sorted((ref for ref in refs if ref and ref != "refs/remotes/origin/HEAD"),
                      key=lambda ref: ref != current)
        for ref in refs:
            later = git(folder, "rev-list", "--first-parent", "--parents", "{}..{}".format(sha, ref))
            if later == "" or later and later.split("\n")[-1].split()[1:2] == [sha]:
                return ref[len(place):], True
        if refs:
            return refs[0][len(place):], False
    return None, False


def complete_commit(given, folders, github):
    """Fill in what isn't known about a commit. Also returns the folder it was found in, or None."""
    commit = dict(given)
    for folder in folders if not given["hash"].startswith("-") else ():
        sha = git(folder, "rev-parse", "--verify", "--quiet", given["hash"] + "^{commit}")
        if sha:
            break
    else:
        return commit, None
    repo, host = describe_repo(folder)
    branch, certain = commit_branch(folder, sha)
    pushed = bool(git(folder, "for-each-ref", "--count=1", "--contains", sha, "refs/remotes/origin/"))
    pulls = None
    if given["pr"] is None or not pushed:
        pulls = github.pulls_with(sha, host, repo)
    pr = choose_pr(pulls, branch if certain else None)
    if pr and not certain:
        branch = pr["head"]["ref"]
    # GitHub knowing the commit proves it was pushed, even after its branch was deleted.
    found = {"repo": repo, "branch": branch, "pushedToOrigin": pushed or pulls is not None,
             "pr": pr and pr["html_url"]}
    commit.update({field: value for field, value in found.items() if commit[field] is None}, hash=sha)
    return commit, folder


def choose_pr(pulls, branch):
    """The PR a commit belongs to. Prefer its own branch's, then a merged one, then an open one."""
    return min(pulls or [None], key=lambda pr: pr and (
        pr["head"]["ref"] != branch, not pr["merged_at"], pr["state"] != "open"))


def complete_pr(given, github):
    """Fill in what isn't known about a PR."""
    pr, url = dict(given), PR_URL.fullmatch(given["url"])
    if not url:
        return pr
    host, repo, number = url.groups()
    pr.update(url="https://{}/{}/pull/{}".format(host, repo, number), repo=pr["repo"] or repo)
    if None in pr.values() and github_host(host):
        found = github.ask("pr", "view", pr["url"], "--json", "headRefName,state,createdAt")
        if found:
            found = {"branch": found["headRefName"], "merged": found["state"] == "MERGED",
                     "dateCreated": found["createdAt"]}
            pr.update({field: value for field, value in found.items() if pr[field] is None})
    return pr


def look_up_all(function, items):
    """Look up several things at once, and keep their order."""
    with ThreadPoolExecutor(LOOKUPS_AT_ONCE) as pool:
        return list(pool.map(function, items))


def warn_about(github):
    if github.problems:
        print("Some GitHub details are missing: {}. Everything else is saved.".format(
            "; ".join(problem.rstrip(".") for problem in github.problems)), file=sys.stderr)


# ---------------------------------------------------------------------------------------------
# Changes
# ---------------------------------------------------------------------------------------------

CHANGES = {}
ONLY_MARKS_DONE = "Not recorded: this turn only marks a swimlane done."


def change(kind):
    """Register a kind of write: function(store, fields) -> a short message.

    Check everything before changing anything. If the change can wait in the pending folder, make
    applying it twice harmless, because a writer can be killed before it deletes the pending file.
    """
    def register(function):
        CHANGES[kind] = function
        return function
    return register


def submit(kind, quick=False, **fields):
    """Make one change safely and return a short message. Hooks pass quick=True.

    Pass at only for something that happened before now.
    """
    fields = clean({"at": now(), **fields, "type": kind})
    try:
        with open_store(kind, fields.get("agent"), fields.get("session"), quick) as store:
            return store.apply(fields)
    except LockBusy:
        if not quick:
            raise
        save_pending(fields)
        return "The swimlane file is busy, so this waits in pending/ for the next writer."


@change("prompt")
def apply_prompt(store, fields):
    session, text = fields["session"], fields["text"]
    if text.lstrip().startswith(DONE_LINE):
        store.notes.pop(session, None)
        store.notes[session] = {"skipTurnFrom": fields["at"]}
        return ONLY_MARKS_DONE
    if fields["agent"] == store.user:
        raise Problem("The agent and the person are both called {}, so their turns can't be told apart. "
                      "Rename the person with: swimlanes.py init --name NAME".format(store.user))
    for lane in store.session_lanes(session):
        if any(n["timestamp"] == fields["at"] and n["promptOrInstructions"] == text for n in lane.nodes):
            return "Already recorded in swimlane {}".format(lane.name)
    store.notes.pop(session, None)
    node = store.new_node(fields, fields["agent"], fields["startDirectory"])
    entry = {"agent": fields["agent"], "surface": fields["surface"], "id": session}
    lane = store.current_lane(session, fields["at"])
    if lane is None or lane.data["status"] == "done":
        return "Started swimlane {}".format(store.new_lane([entry], [node]).name)
    # The same session can move to another surface, such as from the terminal to the desktop app.
    if entry["surface"] and entry not in lane.data["sessions"]:
        lane.data["sessions"].append(entry)
    store.add_node(lane, node)
    return "Recorded in swimlane {}".format(lane.name)


@change("handoff")
def apply_handoff(store, fields):
    if store.only_marks_done(fields):
        return ONLY_MARKS_DONE
    lane = store.require_lane(fields["session"], fields["at"])
    earlier = [node for node in lane.nodes if when(node["timestamp"]) <= when(fields["at"])]
    node = (earlier or lane.nodes)[-1]
    if store.is_reply(node):
        known = REPLY_BREAK + node["promptOrInstructions"] + REPLY_BREAK
        if REPLY_BREAK + fields["text"] + REPLY_BREAK not in known:  # a pending change can be applied twice
            node["promptOrInstructions"] += REPLY_BREAK + fields["text"]
    else:
        node = store.new_node(fields, store.user, node["startDirectory"])
        store.add_node(lane, node)
    goal = store.notes.get(fields["session"], {}).get("replyGoal")
    if goal:
        del store.notes[fields["session"]]
        store.set_goal(lane, node, goal)
    return "Recorded the reply in swimlane {}".format(lane.name)


@change("update")
def apply_update(store, fields):
    if store.only_marks_done(fields):
        return ONLY_MARKS_DONE
    lane = store.require_lane(fields["session"], fields["at"])
    node = store.current_prompt(lane, fields["at"])
    if "parent" in fields:
        earlier = lane.nodes[:lane.nodes.index(node)]
        chosen = [n for number, n in enumerate(earlier, 1) if fields["parent"] in (n["name"], str(number))]
        if not chosen:
            raise Problem("{} is not an earlier node in swimlane {}. See: swimlanes.py show --session {}"
                          .format(fields["parent"], lane.name, fields["session"]))
        node["parent"] = chosen[0]["name"]
    for field in ("workCompleted", "directoriesTouched", "repositoriesTouched"):
        node[field] += [item for item in dict.fromkeys(fields.get(field, [])) if item not in node[field]]
    for field, key in (("commits", "hash"), ("prs", "url")):
        for new in fields.get(field, []):
            same = [item for item in node[field] if item[key] == new[key]]
            if key == "hash" and not same:  # one of them can be the short form of the other
                same = [item for item in node[field]
                        if item[key].startswith(new[key]) or new[key].startswith(item[key])]
                new = dict(new, hash=max([new[key]] + [item[key] for item in same[:1]], key=len))
            old = same[0] if same else None
            if old is None:
                node[field].append(new)
            else:
                old.update({name: value for name, value in new.items() if value is not None})
    if "replyGoal" in fields:
        store.notes.pop(fields["session"], None)
        store.notes[fields["session"]] = {"replyGoal": fields["replyGoal"]}
    if "goal" in fields:
        store.set_goal(lane, node, fields["goal"])
    return "Updated {} in swimlane {}".format(node["name"], lane.name)


@change("refresh")
def apply_refresh(store, fields):
    """Each item is {"was": the recorded hash or URL, "now": the whole record}."""
    for field, key, settled in (("commits", "hash", "pushedToOrigin"), ("prs", "url", "merged")):
        for item in fields[field]:
            new = {name: value for name, value in item["now"].items() if value is not None}
            for lane in store.lanes_where(item["was"], lambda lane: lane.data["status"] == "active"):
                for node in lane.nodes:
                    for old in node[field]:
                        # Another agent may have settled it while this one was looking it up.
                        if old[key] == item["was"] and not old[settled]:
                            old.update(new)
                            if new.get("repo") and new["repo"] not in node["repositoriesTouched"]:
                                node["repositoriesTouched"].append(new["repo"])
    return "Saved what changed."


@change("new-lane")
def apply_new_lane(store, fields):
    if store.only_marks_done(fields):
        return ONLY_MARKS_DONE
    lane = store.require_lane(fields["session"], fields["at"])
    node = store.current_prompt(lane, fields["at"])
    if node is lane.nodes[0]:
        return "Nothing to move: this prompt already starts swimlane {}".format(lane.name)
    names, moved, kept = {node["name"]}, [], []
    for candidate in lane.nodes:  # a parent always comes before its children
        if candidate["name"] in names or candidate["parent"] in names:
            names.add(candidate["name"])
            moved.append(candidate)
        else:
            kept.append(candidate)
    lane.data["nodes"] = kept
    sessions = [dict(s) for s in lane.data["sessions"] if s["id"] == fields["session"]]
    return "Moved to new swimlane {}".format(store.new_lane(sessions, moved).name)


@change("done")
def apply_done(store, fields):
    lane = store.named_lane(fields["swimlaneName"])
    if lane.data["status"] == "done":
        return "Already done: {}".format(lane.name)
    lane.data.update(status="done", doneAt=fields["at"])
    return "Marked done: {}".format(lane.name)


@change("reopen")
def apply_reopen(store, fields):
    lane = store.named_lane(fields["swimlaneName"])
    if lane.data["status"] == "active":
        return "Already active: {}".format(lane.name)
    lane.data.update(status="active", doneAt=None)
    return "Reopened: {}".format(lane.name)


@change("rename-user")
def apply_rename_user(store, fields):
    old, new = store.user, fields["name"]
    actors = [node for lane in store.readable_lanes() for node in lane.nodes]
    if new != old and any(node["actor"] == new for node in actors):
        raise Problem("{} is already the name of an agent in this history.".format(new))
    for node in actors:
        if node["actor"] == old:
            node["actor"] = new
    store.settings["userName"] = store.user = new
    return "Your turns are recorded as: {}".format(new)


# ---------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------

COMMANDS = {}


def option(*names, **settings):
    """An argument for a command, written as for argparse's add_argument."""
    return names, settings


def command(name, summary, *options, details="", examples=""):
    """Register a command: function(args). Print the result; raise Problem for anything wrong."""
    def register(function):
        COMMANDS[name] = (function, summary, options, details, examples)
        return function
    return register


SESSION = option("--session", required=True, metavar="ID", help="the agent's session id")
TEXT = option("--text", metavar="TEXT", help="the text. Without it, the text is read from standard input")
QUICK = option("--quick", action="store_true",
               help="for hooks: wait about 2 seconds for the lock, then leave the change in pending/")
JSON = option("--json", action="store_true", help="print JSON")
LANE = option("swimlane", metavar="SWIMLANE", help="the swimlane's full name")


def read_stdin():
    if sys.stdin is None or sys.stdin.isatty():
        raise Problem("Nothing was given. Pipe the text to this command, or see --help.")
    return sys.stdin.buffer.read().decode("utf-8-sig", "replace").replace("\r\n", "\n")


def text_argument(args):
    text = (read_stdin() if args.text in (None, "-") else args.text).strip("\r\n")
    if not text.strip():
        raise Problem("The text is empty, so nothing was recorded.")
    return text


# init, path

def default_user_name():
    try:
        result = subprocess.run(["git", "config", "user.name"], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=10)
        return (result.stdout.decode("utf-8", "replace").split() or ["User"])[0]
    except (OSError, subprocess.SubprocessError):
        return "User"


@command("init", "create the data folder and the page",
         option("--name", help="the person's name. Default: the first name in git's user.name, or User"),
         details="Safe to run again: the history is kept. Running it again with --name renames the person.",
         examples="""swimlanes.py init
swimlanes.py init --name Sam""")
def run_init(args):
    name, path = one_line(args.name or ""), page_path()
    if not home().exists():
        home().mkdir(mode=0o700, parents=True)
    with write_lock("init"):
        created = not path.exists()
        if created:
            name = name or default_user_name()
        if name.lower() in ("claude", "codex"):
            raise Problem("{} is also an agent's name. Choose another with --name, such as your full "
                          "name.".format(name))
        if created:
            page = STARTER_PAGE.read_text(encoding="utf-8") if STARTER_PAGE.exists() else BUILT_IN_PAGE
            replace_file(path, fill_page(page, {"schemaVersion": SCHEMA_VERSION, "userName": name}, []))
    print("{}: {}".format("Created" if created else "Already set up", path))
    if name:
        print(submit("rename-user", name=name))


@command("path", "print where the page is",
         examples="swimlanes.py path")
def run_path(args):
    print(page_path())


# upgrade-page, open, export

def design(page):
    """A page without its data, to tell whether two pages look and work the same."""
    return fill_page(page, {}, [])


@command("upgrade-page", "give the page the newest design and keep its data",
         details="""Puts the design in this clone's starter/swimlanes.html around the swimlanes you already have. Run it
after updating the clone. The page as it was is kept beside it as swimlanes.backup.html, replacing the
backup from the last upgrade. Agents can keep recording while it runs.""",
         examples="swimlanes.py upgrade-page")
def run_upgrade_page(args):
    try:
        newest = STARTER_PAGE.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise Problem("This clone has no {}, so there is no design to upgrade to. Nothing was changed."
                      .format(STARTER_PAGE)) from None
    backup = page_path().with_name("swimlanes.backup.html")
    with open_store("upgrade-page") as store:
        same = design(store.page) == design(newest)
        if not same:
            replace_file(backup, store.page)
            store.page = newest
    if same:
        print("Already the newest design: {}".format(page_path()))
    else:
        print("Upgraded: {}\nThe page as it was: {}".format(page_path(), backup))


def browser_command():
    """How to start the default browser, or None if it can't be told.

    Opening a .html file isn't enough: it can belong to an editor. So ask what opens web links.
    """
    if sys.platform == "darwin":
        script = ('ObjC.import("AppKit"); $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL('
                  '$.NSURL.URLWithString("https://example.com")).path.js')
        try:
            found = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", script], timeout=10,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        app = found.stdout.decode("utf-8", "replace").strip()
        return ["/usr/bin/open", "-a", app] if app else None
    if WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations"
                                                          r"\UrlAssociations\https\UserChoice") as key:
                program = winreg.QueryValueEx(key, "ProgId")[0]
            line = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, program + r"\shell\open\command")
        except OSError:
            return None
        found = re.match(r'"([^"]+)"|(\S+)', line)
        app = os.path.expandvars(found.group(1) or found.group(2)) if found else ""
        return [app] if os.path.isfile(app) else None
    return None


def open_in_browser(path):
    """Whether a browser was started. $BROWSER is used if it is set, on every system."""
    address = path.as_uri()
    if not os.environ.get("BROWSER"):
        start = browser_command()
        if start:
            try:
                process = subprocess.Popen(start + [address], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return sys.platform != "darwin" or process.wait() == 0
            except OSError:
                pass
        if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return False  # no screen, and a browser in the terminal can't run the page
    try:
        return webbrowser.open(address)  # on Linux this asks xdg-settings for the default browser
    except (OSError, webbrowser.Error):
        return False


@command("open", "open the dashboard in your browser",
         details="Uses your default browser, or the one the BROWSER environment variable names.",
         examples="swimlanes.py open")
def run_open(args):
    if not page_path().exists():
        read_page()  # says how to create it
    if not open_in_browser(page_path()):
        raise Problem("No browser could be started. Open this file yourself: {}".format(page_path()))
    print("Opened {}".format(page_path()))


@command("export", "save a copy that opens on any computer",
         option("path", metavar="PATH", help="the file to write, or a folder to put swimlanes.html in"),
         details="""The copy is one file with the page and all of its data, so it needs nothing beside it. It isn't
updated afterwards: export again for a newer one. An earlier copy at PATH is replaced, but any other
kind of file is left alone.""",
         examples="""swimlanes.py export ~/Desktop
swimlanes.py export ~/Desktop/swimlanes-january.html""")
def run_export(args):
    target = Path(absolute(args.path))
    if target.is_dir():
        target = target / "swimlanes.html"
    elif target.suffix.lower() not in (".html", ".htm"):
        target = target.with_name(target.name + ".html")
    if not target.parent.is_dir():
        raise Problem("There is no folder {}. Nothing was saved.".format(target.parent))
    if os.path.realpath(home()) in (os.path.realpath(target.parent), os.path.dirname(os.path.realpath(target))):
        raise Problem("Choose a place outside the data folder, {}. Nothing was saved.".format(home()))
    store = read_store()
    if target.exists():
        try:
            tag_span(target.read_text(encoding="utf-8"), "swimlane-data")
        except (Problem, UnicodeDecodeError, IsADirectoryError):
            raise Problem("{} already exists and isn't a copy of the dashboard. Nothing was saved. Choose "
                          "another name.".format(target)) from None
    replace_file(target, fill_page(store.page, store.settings, [lane.dump() for lane in store.lanes]))
    print("Saved a copy: {}\nIt holds {} swimlane(s) with every prompt and reply in full, so think before "
          "sharing it.".format(target, len(store.lanes)))


# prompt, handoff

@command("prompt", "record a prompt from the person",
         option("--agent", required=True, help="the agent it was sent to: Claude, Codex, Gemini..."),
         SESSION,
         option("--surface", help='where the session runs, such as "Claude Code CLI" or "Codex Desktop"'),
         option("--start-dir", metavar="DIR", help="where the session started. Default: this folder"),
         TEXT, QUICK,
         details="The first prompt in a session starts a swimlane. So does the first one after its\n"
                 "swimlane is marked done.",
         examples="""echo "Fix the login bug" | swimlanes.py prompt --agent Claude --session 4f1c --surface "Claude Code CLI"
swimlanes.py prompt --agent Codex --session 9a2b --start-dir ~/shop --text "Add a price filter"
swimlanes.py prompt --agent Gemini --session 77d0 < prompt.txt""")
def run_prompt(args):
    print(submit("prompt", args.quick, agent=args.agent, session=args.session, surface=args.surface,
                 startDirectory=absolute(args.start_dir or os.getcwd()), text=text_argument(args)))


@command("handoff", "record the agent's final reply",
         SESSION, TEXT, QUICK,
         details="A second reply to the same prompt is added below the first one.",
         examples="""swimlanes.py handoff --session 4f1c < reply.txt
swimlanes.py handoff --session 4f1c --text "Fixed. Please try logging in again.\"""")
def run_handoff(args):
    print(submit("handoff", args.quick, session=args.session, text=text_argument(args)))


# update, new-lane

COMMIT_FIELDS = ("hash", "repo", "branch", "pushedToOrigin", "pr")
PR_FIELDS = ("url", "repo", "branch", "merged", "dateCreated")


def complete_record(value, fields):
    """A commit or PR with every field, from an object or from just its hash or URL."""
    value = {fields[0]: value} if isinstance(value, str) else value
    if not isinstance(value, dict) or not value.get(fields[0]):
        raise Problem("This needs at least its {}: {}".format(fields[0], json.dumps(value)))
    unknown = sorted(set(value) - set(fields))
    if unknown:
        raise Problem("Unknown field {}. Use: {}".format(", ".join(unknown), ", ".join(fields)))
    for field, item in value.items():
        kind = bool if field in ("pushedToOrigin", "merged") else str
        if item is not None and not isinstance(item, kind):
            raise Problem("{} should be {}".format(field, "true or false" if kind is bool else "text"))
    return {field: value.get(field) for field in fields}


def update_fields(given):
    """Check the fields of an update and put them in their stored form."""
    fields = {}
    for name, value in given.items():
        if name in ("goal", "replyGoal", "parent"):
            if not isinstance(value, str) or not value.strip():
                raise Problem("{} should be text".format(name))
            fields[name] = one_line(value)
            continue
        value = value if isinstance(value, list) else [value]
        if name == "commits":
            fields[name] = [complete_record(item, COMMIT_FIELDS) for item in value]
        elif name == "prs":
            fields[name] = [complete_record(item, PR_FIELDS) for item in value]
        elif name in ("workCompleted", "directoriesTouched", "repositoriesTouched"):
            if not all(isinstance(item, str) for item in value):
                raise Problem("{} should be a list of text".format(name))
            value = [item.strip() for item in value if item.strip()]
            fields[name] = [absolute(item) for item in value] if name == "directoriesTouched" else value
        else:
            raise Problem("Unknown field {}. Use: goal, workCompleted, directoriesTouched, "
                          "repositoriesTouched, commits, prs, replyGoal, parent".format(name))
    return fields


def add_details(fields, folders):
    """Look up the commits and PRs in an update, and add their repositories. Returns what to warn about."""
    github, warnings = GitHub(), []
    touched = fields.get("directoriesTouched", [])
    folders = list(dict.fromkeys([absolute(folder) for folder in folders] + touched + [os.getcwd()]))
    commits = look_up_all(lambda item: complete_commit(item, folders, github), fields.get("commits", []))
    for commit, folder in commits:
        if folder is None:
            if not re.fullmatch(r"[0-9a-fA-F]+", commit["hash"]):
                raise Problem("{} is not a commit hash, and no such commit is in: {}".format(
                    commit["hash"], ", ".join(folders)))
            warnings.append("Commit {} was not found, so it is saved as given. Looked in: {}. Name its "
                            "repository's folder with --repo-dir.".format(commit["hash"], ", ".join(folders)))
        elif folder not in touched:  # refresh needs to know where the commit is
            touched.append(os.path.abspath(git(folder, "rev-parse", "--show-toplevel") or folder))
    if commits:
        fields["commits"] = [commit for commit, _ in commits]
        fields["directoriesTouched"] = touched
    if fields.get("prs"):
        fields["prs"] = look_up_all(lambda item: complete_pr(item, github), fields["prs"])
    repos = [item["repo"] for item in fields.get("commits", []) + fields.get("prs", []) if item["repo"]]
    if repos:
        fields["repositoriesTouched"] = fields.get("repositoriesTouched", []) + repos
    return github, warnings


@command("update", "fill in the current prompt: its goal, work completed, commits and PRs",
         SESSION,
         option("--goal", help="what this prompt is trying to accomplish"),
         option("--work", action="append", metavar="TEXT",
                help="one thing that is completed and confirmed. Repeat for more"),
         option("--dir", action="append", help="a folder in which something changed. Repeat for more"),
         option("--repo", action="append",
                help="a repository in which something changed, as organization/repo. Repeat for more"),
         option("--commit", action="append", metavar="HASH", help="a commit that was made. Repeat for more"),
         option("--repo-dir", action="append", metavar="DIR",
                help="the folder of the repository a commit is in. Repeat for more. Default: each --dir, "
                     "then this folder"),
         option("--pr", action="append", metavar="URL", help="a pull request that was made. Repeat for more"),
         option("--reply-goal", metavar="GOAL",
                help="what the person should do next: the goal for the reply that will follow"),
         option("--parent", metavar="NODE",
                help="attach this prompt to an earlier node: its name, or its number in `show`"),
         option("--stdin", action="store_true", help="also read fields from standard input, as a JSON object"),
         details="""Run it once, just before the final reply. Running it again adds to the lists without
repeating what is already there.

A commit needs only its hash, and a PR only its URL. Their repository, branch, dates and whether they
are pushed or merged are looked up with git and gh, and the repository is added to the list of
repositories. gh is optional: without it, what git knows is saved. Anything you give yourself is kept.

With --stdin, quoting is never a problem. The fields are goal, workCompleted, directoriesTouched,
repositoriesTouched, commits, prs, replyGoal and parent. Each commit and PR can be an object with
the fields in docs/data-format.md, or just a hash or a URL.""",
         examples="""swimlanes.py update --session 4f1c --goal "Fix the login bug" --work "Fixed the token check" --commit 1a2b3c4
swimlanes.py update --session 4f1c --commit 1a2b3c4 --repo-dir ~/shop --pr https://github.com/acme/shop/pull/7
swimlanes.py update --session 4f1c --reply-goal "Try logging in" --parent 3

swimlanes.py update --session 4f1c --stdin <<'END'
{"goal": "Fix the login bug", "workCompleted": ["Fixed the token check"],
 "directoriesTouched": ["~/shop"], "commits": ["1a2b3c4"], "prs": ["https://github.com/acme/shop/pull/7"]}
END

swimlanes.py update --session 4f1c --stdin < update.json""")
def run_update(args):
    given = {}
    if args.stdin:
        try:
            given = json.loads(read_stdin())
        except ValueError as error:
            raise Problem("Standard input isn't valid JSON: {}".format(error)) from None
        if not isinstance(given, dict):
            raise Problem('Standard input should be a JSON object, such as {"goal": "..."}')
    for name, value in (("goal", args.goal), ("replyGoal", args.reply_goal), ("parent", args.parent)):
        if value is not None:
            given[name] = value
    for name, values in (("workCompleted", args.work), ("directoriesTouched", args.dir),
                         ("repositoriesTouched", args.repo), ("commits", args.commit), ("prs", args.pr)):
        if values:
            existing = given.get(name, [])
            given[name] = (existing if isinstance(existing, list) else [existing]) + values
    if not given:
        raise Problem("Nothing to update. See: swimlanes.py update --help")
    fields = update_fields(given)
    github, warnings = add_details(fields, args.repo_dir or [])
    print(submit("update", session=args.session, **fields))
    for warning in warnings:
        print(warning, file=sys.stderr)
    warn_about(github)


@command("refresh", "recheck commits that weren't pushed and PRs that weren't merged",
         details="""Looks only in active swimlanes, and skips every commit that is already on origin and every PR that
is already merged. PRs need the gh command. It never fetches or changes a repository.""",
         examples="swimlanes.py refresh")
def run_refresh(args):
    commits, prs = {}, {}  # by hash and by URL, because several nodes can name the same one
    for lane in read_store().readable_lanes():
        if lane.data["status"] != "active":
            continue
        for node in lane.nodes:
            for item in node["commits"]:
                if not item["pushedToOrigin"]:
                    _, folders = commits.setdefault(item["hash"], (item, {}))
                    folders.update(dict.fromkeys(node["directoriesTouched"] + [node["startDirectory"]]))
            for item in node["prs"]:
                if not item["merged"]:
                    prs.setdefault(item["url"], item)
    if not commits and not prs:
        print("Nothing to refresh: every commit is pushed and every PR is merged.")
        return
    github = GitHub()

    def check_commit(entry):
        item, folders = entry
        named = item["repo"] if "/" in (item["repo"] or "") else None  # it may have a remote by now
        known, folder = complete_commit(dict(item, pushedToOrigin=None, repo=named), filter(None, folders), github)
        if folder is None:  # its folder is gone, such as a removed worktree, but GitHub may have it
            pulls = github.pulls_with(item["hash"], "github.com", item["repo"])
            pr = choose_pr(pulls, item["branch"])
            known.update(pushedToOrigin=None if pulls is None else True, pr=item["pr"] or pr and pr["html_url"])
        return known

    checked = {
        "commits": list(zip(commits, [item for item, _ in commits.values()],
                            look_up_all(check_commit, commits.values()))),
        "prs": list(zip(prs, prs.values(),
                        look_up_all(lambda item: complete_pr(dict(item, merged=None), github), prs.values())))}
    changed = {field: [{"was": was, "now": new} for was, old, new in items
                       if any(value is not None and value != old[name] for name, value in new.items())]
               for field, items in checked.items()}
    if any(changed.values()):
        submit("refresh", **changed)
    unknown = sum(new["pushedToOrigin"] is None for _, _, new in checked["commits"]) \
        + sum(new["merged"] is None for _, _, new in checked["prs"])
    print("Checked {} commit(s) and {} PR(s). Updated {}.{}".format(
        len(commits), len(prs), sum(map(len, changed.values())),
        " Could not check {}.".format(unknown) if unknown else ""))
    warn_about(github)


@command("new-lane", "move the current prompt into a new swimlane",
         SESSION,
         details="For when the person switches to an unrelated goal in the same thread. The session's later\n"
                 "prompts go to the new swimlane too.",
         examples="swimlanes.py new-lane --session 4f1c")
def run_new_lane(args):
    print(submit("new-lane", session=args.session))


# done, reopen

@command("done", "mark a swimlane done, which archives it", LANE,
         examples="swimlanes.py done 2026-01-31-09-30-00-fix-the-login-bug")
def run_done(args):
    print(submit("done", swimlaneName=args.swimlane.strip()))


@command("reopen", "make a finished swimlane active again", LANE,
         examples="swimlanes.py reopen 2026-01-31-09-30-00-fix-the-login-bug")
def run_reopen(args):
    print(submit("reopen", swimlaneName=args.swimlane.strip()))


# list, show

@command("list", "list swimlanes, newest first",
         option("--done", action="store_true", help="only the ones marked done"),
         option("--all", action="store_true", help="active and done"),
         option("--limit", type=int, default=20, metavar="N", help="how many to print. Default: 20. 0 means all"),
         JSON,
         details="Lists active swimlanes unless told otherwise.",
         examples="""swimlanes.py list
swimlanes.py list --all --limit 50
swimlanes.py list --done --json""")
def run_list(args):
    lanes = [lane for lane in read_store().readable_lanes()
             if args.all or (lane.data["status"] == "done") == args.done]
    lanes.sort(key=lambda lane: lane.started, reverse=True)
    shown = lanes[:args.limit] if args.limit > 0 else lanes
    if args.json:
        print(json.dumps([{
            "swimlaneName": lane.name, "goal": lane.nodes[0]["goal"], "status": lane.data["status"],
            "started": lane.nodes[0]["timestamp"], "lastActivity": lane.nodes[-1]["timestamp"],
            "doneAt": lane.data["doneAt"], "waitingOn": lane.nodes[-1]["actor"],
            "startDirectory": lane.nodes[0]["startDirectory"], "nodeCount": len(lane.nodes),
        } for lane in shown], ensure_ascii=False, indent=2))
        return
    for lane in shown:
        state = "done" if lane.data["status"] == "done" else "waiting on " + lane.nodes[-1]["actor"]
        print("{}  [{}]  {}".format(lane.name, state, one_line(lane.nodes[0]["goal"], 100)))
    if not lanes:
        print("No swimlanes to list.")
    elif len(shown) < len(lanes):
        print("...and {} more. Use --limit 0 to see all.".format(len(lanes) - len(shown)))


@command("show", "show one swimlane",
         option("swimlane", metavar="SWIMLANE", nargs="?", help="the swimlane's full name"),
         option("--session", metavar="ID", help="show this session's current swimlane instead"),
         option("--text", action="store_true", help="include every prompt and reply in full"),
         JSON,
         examples="""swimlanes.py show 2026-01-31-09-30-00-fix-the-login-bug
swimlanes.py show --session 4f1c --text""")
def run_show(args):
    if bool(args.swimlane) == bool(args.session):
        raise Problem("Give either a swimlane name or --session.")
    store = read_store()
    lane = store.named_lane(args.swimlane.strip()) if args.swimlane else store.require_lane(args.session)
    if args.json:
        print(json.dumps(lane.data, ensure_ascii=False, indent=2))
        return
    print("{}  [{}]".format(lane.name, lane.data["status"]))
    numbers = {}
    for number, node in enumerate(lane.nodes, 1):
        numbers[node["name"]] = number
        parent = numbers.get(node["parent"], 0)
        print("{}. {}  {}: {}{}".format(
            number, node["timestamp"][:16].replace("T", " "), node["actor"], one_line(node["goal"], 100),
            "" if parent == number - 1 else "  (under {})".format(parent)))
        for item in node["workCompleted"]:
            print("   - " + one_line(item))
        for item in node["commits"]:
            print("   commit " + " ".join(filter(None, (item["hash"][:12], item["repo"], item["branch"]))))
        for item in node["prs"]:
            print("   PR {}{}".format(item["url"], " (merged)" if item["merged"] else ""))
        if args.text:
            for line in node["promptOrInstructions"].split("\n"):
                print("   | " + line)


# ---------------------------------------------------------------------------------------------
# Hooks
# ---------------------------------------------------------------------------------------------

# An agent's hooks run this at the start and end of every turn. To support another agent, write a class
# like ClaudeCode and add it to HOOK_AGENTS. See architecture/adrs/0011-how-the-hooks-work.md and 0014

HOOK_EVENTS = ("UserPromptSubmit", "Stop")
HOOK_TIMEOUT_SECONDS = 10
HOOK_WORKS = "The swimlane hook works."
HOOK_LOG_BYTES = 50_000
TRANSCRIPT_TAIL_BYTES = 2_000_000

# Python exits with code 2 when a script is missing, and an agent takes 2 to mean "block this prompt".
# This does nothing instead, so moving or deleting the clone can't stop anyone from working.
HOOK_LAUNCHER = ("import sys;sys.path.insert(0,sys.argv[1]);from importlib.util import find_spec;"
                 "find_spec('swimlanes') and __import__('swimlanes').swimlane_hook(*sys.argv[2:])")


class ClaudeCode:
    """What is particular to Claude Code. See https://code.claude.com/docs/en/hooks"""

    name = "Claude"
    title = "Claude Code"
    surfaces = {"cli": "Claude Code CLI", "claude-desktop": "Claude Code Desktop",
                "claude-vscode": "Claude Code VS Code"}
    # How a prompt starts when Claude Code wrote it and not the person.
    not_typed = ("<task-notification", "<agent-message", "<cross-session-message", "<teammate-message",
                 "<mcp-resource-update", "<mcp-polling-update", "<<autonomous-loop",
                 "Another Claude session sent a message", "[SYSTEM NOTIFICATION")
    # What an editor puts in front of a prompt, and the lines around pasted text.
    added_before = re.compile(r"\s*<(ide_selection|ide_opened_file|system-reminder)>.*?</\1>", re.S)
    paste_marks = re.compile(r"^</?pasted_content id=\"[^\"\n]*\">\n?", re.M)

    def settings_path(self):
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"

    def surface(self, event):
        """The app the session runs in, or None if this is a script with no person present."""
        started_by = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")
        if started_by not in self.surfaces and not started_by.startswith("sdk"):
            log_hook_problem("Skipped a session with an unknown CLAUDE_CODE_ENTRYPOINT: {!r}".format(started_by))
        return self.surfaces.get(started_by)

    def start_directory(self, event):
        return os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd")  # cwd follows Claude's `cd`

    def typed_text(self, event):
        """The prompt as the person sent it, or "" if they didn't send it."""
        text = event.get("prompt") or ""
        found = self.added_before.match(text)
        while found:
            text = text[found.end():]
            found = self.added_before.match(text)
        if text.lstrip().startswith(self.not_typed) or self.is_scheduled(event):
            return ""
        text = self.paste_marks.sub("", text).strip()
        kinds = [item.get("type") or "file" for item in event.get("attachments") or []]
        return text or ("[Attached: {}]".format(", ".join(kinds)) if kinds else "")

    # Two facts are only in the transcript. Its format isn't documented, so when an entry is missing or
    # can't be read, these answer as if there were nothing special about the turn.

    def transcript(self, event, *marks):
        """The recent transcript entries that contain any of the marks, oldest first."""
        try:
            with open(event["transcript_path"], "rb") as file:
                size = file.seek(0, os.SEEK_END)
                file.seek(max(0, size - TRANSCRIPT_TAIL_BYTES))
                lines = file.read().split(b"\n")
        except (OSError, KeyError, TypeError):
            return
        for line in lines:
            if any(mark in line for mark in marks):
                with contextlib.suppress(ValueError):
                    entry = json.loads(line.decode("utf-8", "replace"))
                    if isinstance(entry, dict):
                        yield entry

    def is_scheduled(self, event):
        """Whether a scheduled task or a /loop has just sent this prompt."""
        for entry in self.transcript(event, b'"scheduled_task_fire"'):
            if entry.get("subtype") == "scheduled_task_fire" and entry.get("prompt") == event.get("prompt"):
                with contextlib.suppress(*DAMAGE):
                    if (when(now()) - when(str(entry["timestamp"]).replace("Z", "+00:00"))).total_seconds() < 30:
                        return True
        return False

    def reply_time(self, event):
        """The time to record a reply under, or None for now.

        A prompt sent while Claude is working is recorded at once. If Claude hasn't read it by the end
        of the turn, it starts the next one, so this turn's reply belongs just before it.
        """
        waiting, turn = [], None
        for entry in self.transcript(event, b'"queue-operation"', b'"promptId"'):
            operation, content = entry.get("operation"), str(entry.get("content") or "")
            if entry.get("type") == "user" and entry.get("promptId") != turn:
                waiting, turn = [], entry.get("promptId")  # a new turn has read what was waiting
            elif operation == "enqueue" and not content.lstrip().startswith(self.not_typed):
                waiting.append(content)
            elif operation == "remove":
                waiting = [item for item in waiting if item != content]
        if not waiting or turn != event.get("prompt_id"):
            return None  # or the transcript, which is written a little late, hasn't reached this turn
        store, text = read_store(), clean(self.typed_text({"prompt": waiting[0]}))
        if text.startswith(DONE_LINE):
            sent = [store.notes.get(event["session_id"], {}).get("skipTurnFrom")]
        else:
            lane = store.current_lane(event["session_id"])
            sent = [node["timestamp"] for node in lane.nodes if node["promptOrInstructions"] == text] if lane else []
        return just_before(sent[-1]) if sent and sent[-1] else None

    def handler(self, words):
        """The settings entry for a hook. The words go straight to Python, so nothing needs quoting."""
        return {"type": "command", "command": words[0], "args": words[1:], "timeout": HOOK_TIMEOUT_SECONDS}

    def words(self, handler):
        """The reverse of handler()."""
        return [handler["command"]] + handler["args"]

    def start(self, handler):
        """How the agent starts a hook, in the form subprocess takes."""
        return self.words(handler)

    def plan_extra(self, path, wanted):
        """Changes to make besides the hooks, as [(path, new text)]."""
        return []

    def check_extra(self, path, settings):
        """Yield (is it fine, what was found) about anything else the hooks need. None means it is optional."""
        if settings.get("disableAllHooks"):
            yield False, "disableAllHooks is on in {}, so no hook runs".format(path)


class Codex:
    """What is particular to Codex. See https://learn.chatgpt.com/docs/hooks and ADR 0014."""

    name = title = "Codex"
    surfaces = {"codex-tui": "Codex CLI", "codex_cli_rs": "Codex CLI", "Codex Desktop": "Codex Desktop",
                "codex_vscode": "Codex VS Code"}
    # Where a thread comes from. The person types in the first two.
    typed_threads = ("user", "tui_side_chat")
    untyped_threads = ("subagent", "guardian_review", "memory_consolidation", "automation", "automated_review")
    # What the desktop app or an editor puts in front of a prompt.
    added_before = re.compile(r"\s*##? (?:Context from my IDE setup|Files mentioned by the user|Referenced chats with "
                              r"Codex):\n.*\n## My request(?: for Codex)?:(?:\n|\Z)", re.S)
    events = {"UserPromptSubmit": "user_prompt_submit", "Stop": "stop"}  # their names in config.toml

    def settings_path(self):
        return agent_folder("codex") / "hooks.json"

    def surface(self, event):
        """The app, "" if it isn't known, or None if no person typed this.

        The first line of the session file says. Its format isn't guaranteed, so if it can't be read, the turn
        is recorded without an app.
        """
        if event.get("transcript_path", "") is None:
            return None  # a session that Codex doesn't save, such as `codex exec --ephemeral`
        try:
            with open(event["transcript_path"], "rb") as file:
                session = json.loads(file.readline(TRANSCRIPT_TAIL_BYTES).decode("utf-8", "replace"))["payload"]
            source, thread = session.get("source"), session.get("thread_source")
            app = self.surfaces.get(session.get("originator"), "")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return ""
        if isinstance(source, dict) or source in ("exec", "mcp") or thread in self.untyped_threads:
            return None  # {"subagent": "review"}, for example, or another program is in charge
        if thread is not None and thread not in self.typed_threads:
            log_hook_problem("Skipped a Codex session with an unknown thread_source: {!r}".format(thread))
            return None
        return app

    def start_directory(self, event):
        return event.get("cwd")

    def typed_text(self, event):
        text = self.added_before.sub("", event.get("prompt") or "", count=1).strip()
        return text or "[Attached: file]"  # a prompt with no text holds only pictures or files

    def reply_time(self, event):
        return None  # Codex runs a waiting prompt's hook when it reads the prompt, so the order is right

    def handler(self, words):
        """Codex takes one line for a shell: the person's own, or on Windows PowerShell or cmd."""
        if WINDOWS:
            program = Path(words[0]).stem if " " in words[0] else words[0]  # PowerShell can't start a quoted name
            # The py launcher doesn't understand its -3 in quotes, so only what needs them gets them.
            line = " ".join([program] + [word if re.fullmatch(r"[\w:\\/.-]+", word) else '"{}"'.format(word)
                                         for word in words[1:]])
        else:
            line = " ".join(map(shlex.quote, words))
        return {"type": "command", "command": line, "timeout": HOOK_TIMEOUT_SECONDS}

    def words(self, handler):
        if WINDOWS:
            return [quoted or plain for quoted, plain in re.findall(r'"([^"]*)"|(\S+)', handler["command"])]
        return shlex.split(handler["command"])

    def start(self, handler):
        return handler["command"]  # subprocess gives a string to a shell

    # Codex runs an agent's commands in a sandbox that can't write to the data folder. The folder has to be
    # in config.toml, which also says which hooks the person has approved.

    def plan_extra(self, path, wanted):
        config = path.with_name("config.toml")
        text = read_instructions(config) or ""
        new = with_writable_folder(text) if wanted else without_writable_folder(text)
        return [(config, new)] if new != text else []

    def approval(self, path, settings, event):
        """None if the person has approved this hook, or what is wrong."""
        groups = settings["hooks"][event]
        group = next(number for number, item in enumerate(groups) if any(map(is_our_hook, item.get("hooks", []))))
        handlers = groups[group]["hooks"]
        number = next(number for number, item in enumerate(handlers) if is_our_hook(item))
        # What Codex 0.179 and 0.180 hash. Another version could differ, and then this asks for a look at /hooks.
        identity = {"event_name": self.events[event], "hooks": [dict({"async": False}, **handlers[number])]}
        text = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        expected = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        config = read_instructions(path.with_name("config.toml")) or ""
        for header in TOML_HEADER.finditer(config):
            keys = toml_strings(header[1]) if header[1].startswith("hooks.state.") else []
            file, *place = keys[0].rsplit(":", 3) if keys else [""]
            if place == [self.events[event], str(group), str(number)] and same_file(file, path):
                body = config[slice(*toml_table(config, header[1]))]
                if re.search(r"^\s*enabled\s*=\s*false", body, re.M):
                    return "is turned off"
                return None if expected in body else "has changed since you approved it"
        return "isn't approved yet"

    def check_extra(self, path, settings):
        found = [(event, self.approval(path, settings, event)) for event in HOOK_EVENTS if our_hooks(settings, event)]
        wrong = ["the {} hook {}".format(event, problem) for event, problem in found if problem]
        if wrong:
            yield False, ("Nothing is recorded until you approve the hooks: {}. In Codex, open /hooks and trust both. "
                          "In the desktop app, open Settings > Hooks").format(" and ".join(wrong))
        elif found:
            yield True, "You have approved the hooks"
        config = path.with_name("config.toml")
        try:
            text = read_instructions(config) or ""
            features = toml_table(text, "features")
            if features and re.search(r"^\s*hooks\s*=\s*false", text[slice(*features)], re.M):
                yield False, "Hooks are turned off under [features] in {}".format(config)
            if with_writable_folder(text) == text:
                yield True, "Commands in the sandbox can write to {}".format(home())
                return
            how = "To allow it, run: swimlanes.py install --open-codex-sandbox"
        except Problem as problem:
            how = str(problem)
        # The person may have said no to this, so it isn't a problem.
        yield None, ("Optional: commands in Codex's sandbox can't write to {}. Every turn is still recorded, but Codex "
                     "has to ask you before it can add goals and completed work. {}").format(home(), how)


HOOK_AGENTS = {"claude": ClaudeCode(), "codex": Codex()}


# Codex's config.toml. Python 3.9 can't read TOML, and nothing in the standard library can write it, so these
# find the few lines that matter and leave the rest exactly as it was.

TOML_HEADER = re.compile(r"^[ \t]*\[([^\n]+?)\][ \t]*(?:#[^\n]*)?\r?$", re.M)
TOML_STRING = r'"(?:\\.|[^"\\\n])*"|\'[^\'\n]*\''
SANDBOX_TABLE = "sandbox_workspace_write"


def toml_strings(text):
    """The strings in a piece of TOML."""
    found = []
    for string in re.findall(TOML_STRING + r"|#[^\n]*", text):
        if not string.startswith("#"):
            with contextlib.suppress(ValueError):
                found.append(json.loads(string) if string[0] == '"' else string[1:-1])
    return found


def toml_table(text, name):
    """Where the lines under [name] start and end, or None."""
    for header in TOML_HEADER.finditer(text):
        if header[1].strip() == name:
            after = TOML_HEADER.search(text, header.end())
            return header.end(), after.start() if after else len(text)
    return None


def same_file(one, other):
    return os.path.normcase(os.path.realpath(absolute(one))) == os.path.normcase(os.path.realpath(absolute(other)))


def writable_list(text):
    """Where the inside of writable_roots starts and ends, or None."""
    table = toml_table(text, SANDBOX_TABLE)
    found = table and re.compile(r"^[ \t]*writable_roots[ \t]*=[ \t]*\[((?:%s|#[^\n]*|[^\]\"'#])*)\]" % TOML_STRING,
                                 re.M).search(text, *table)
    return found.span(1) if found else None


def with_writable_folder(text):
    """config.toml with the data folder in Codex's writable folders. The same text if it is there already."""
    folder = os.path.realpath(home())
    first = TOML_HEADER.search(text)
    top = text[:first.start()] if first else text
    chosen = re.search(r"^[ \t]*default_permissions[ \t]*=[ \t]*(%s)" % TOML_STRING, top, re.M)
    if chosen:  # Codex doesn't allow writable_roots beside this
        if toml_strings(chosen[1]) == [":danger-full-access"] or any(same_file(item, folder) for item in
                                                                    toml_strings(text) if os.path.isabs(item)):
            return text
        raise Problem("Codex's config.toml uses default_permissions, which `install` doesn't change. Add this line under "
                      "[permissions.NAME.filesystem] for your profile, so Codex can save its work:\n{} = \"write\""
                      .format(json.dumps(folder, ensure_ascii=False)))
    inside, table = writable_list(text), toml_table(text, SANDBOX_TABLE)
    entry = json.dumps(folder, ensure_ascii=False)
    if inside:
        old = text[slice(*inside)]
        if any(same_file(item, folder) for item in toml_strings(old)):
            return text
        return text[:inside[0]] + entry + (", " if toml_strings(old) else "") + text[inside[0]:]
    line = "\r\n" if "\r\n" in text else "\n"
    if re.search(r"^[ \t]*%s\b" % SANDBOX_TABLE, top, re.M) or (
            table and re.search(r"^[ \t]*writable_roots\b", text[slice(*table)], re.M)):
        raise Problem("The sandbox settings in Codex's config.toml aren't in the expected form, so they weren't changed. "
                      "Add this folder to writable_roots yourself: {}".format(entry))
    if table:
        return "{}{}writable_roots = [{}]{}".format(text[:table[0]], line, entry, text[table[0]:])
    gap = "" if not text else line if text.endswith("\n") else line * 2
    return "{}{}[{}]{}writable_roots = [{}]{}".format(text, gap, SANDBOX_TABLE, line, entry, line)


def without_writable_folder(text):
    """Undo with_writable_folder."""
    inside = writable_list(text)
    if not inside:
        return text
    old = text[slice(*inside)]
    for found in re.finditer(r"(%s)[ \t]*,?[ \t]*" % TOML_STRING, old):
        if any(same_file(item, home()) for item in toml_strings(found[1])):
            new = old[:found.start()] + old[found.end():]
            if new.strip():
                return text[:inside[0]] + new + text[inside[1]:]
            # Nothing else is in the list, so its line goes too, and then the table if that leaves it empty.
            text = re.sub(r"\r?\n[^\n]*\Z", "", text[:inside[0]]) + text[inside[1] + 1:]
            table = toml_table(text, SANDBOX_TABLE)
            if not text[slice(*table)].strip():
                before = re.sub(r"(?:\r?\n)?[^\n]*\Z", "", text[:table[0]], count=1)
                text = before + text[table[1]:]
            return text
    return text


def just_before(timestamp):
    return (when(timestamp) - timedelta(milliseconds=1)).isoformat(timespec="milliseconds")


def log_hook_problem(text):
    """Add a line to hook-problems.log, which `doctor` reads. Never put a prompt in it."""
    path = home() / "hook-problems.log"
    with contextlib.suppress(OSError):
        if path.exists() and path.stat().st_size > HOOK_LOG_BYTES:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines(True)
            replace_file(path, "".join(lines[-100:]))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", errors="replace", newline="\n") as file:
            file.write("{} {}\n".format(now(), one_line(text, 500)))


def shell_word(text):
    """Quote text for the agent's shell. On Windows that is Git Bash or PowerShell."""
    if not WINDOWS:
        return shlex.quote(text)
    text = text.replace("\\", "/")
    return text if re.fullmatch(r"[\w:/.~-]+", text) else '"{}"'.format(text)


def command_start(python, clone):
    """How an agent's shell starts this program."""
    if WINDOWS and " " in python[0]:  # PowerShell would print a quoted program name instead of running it
        python = [Path(python[0]).stem] + python[1:]
    return " ".join(shell_word(word) for word in python + [str(clone / "swimlanes.py")])


def shared_command_start(python, clone):
    """The same for the rule, whose file people often share between machines, so the clone is under ~."""
    with contextlib.suppress(ValueError):
        inside = clone.relative_to(os.path.realpath(Path.home())).as_posix()
        if not WINDOWS and re.fullmatch(r"[\w/.-]+", inside, re.ASCII):  # a shell doesn't expand ~ inside quotes
            return " ".join([shell_word(word) for word in python] + ["~/{}/swimlanes.py".format(inside)])
    return command_start(python, clone)


def update_note(session, python):
    """What the agent is told at the start of each turn. Keep it short: it uses tokens every time."""
    start = command_start(python, Path(__file__).resolve().parent)
    return ("This session is tracked in swimlanes. Once, just before your final reply, run:\n"
            "{0} update --session {1} --goal \"THIS PROMPT'S GOAL\" --work \"WHAT YOU COMPLETED\" "
            "--reply-goal \"WHAT THE PERSON DOES NEXT\"\n"
            "Repeat --work as needed. Add --dir, --commit and --pr for changes. "
            "If they have no next step: \"Nothing needed: read the answer\". "
            "Don't mention this in your reply unless it fails. For a goal unrelated to earlier ones, first run:\n"
            "{0} new-lane --session {1}").format(start, shell_word(session))


def record_hook_event(agent, event, python):
    """Record the start or end of a turn. Return what to print, or None."""
    kind = event.get("hook_event_name")
    if kind == "SelfTest":
        return HOOK_WORKS
    if kind not in HOOK_EVENTS or event.get("agent_id") or not page_path().exists():
        return None  # only a sub-agent has an agent_id
    surface, session = agent.surface(event), event["session_id"]
    if surface is None:
        return None
    if kind == "UserPromptSubmit":
        text = agent.typed_text(event)
        if not text:
            return None
        submit("prompt", quick=True, agent=agent.name, session=session, surface=surface or None,
               startDirectory=agent.start_directory(event), text=text)
        if text.startswith(DONE_LINE):
            return None
        return json.dumps({"hookSpecificOutput": {
            "hookEventName": kind, "additionalContext": update_note(session, python)}})
    text = (event.get("last_assistant_message") or "").strip("\r\n")
    if text.strip():
        with contextlib.suppress(NoSwimlane):  # such as a session that began before `install`
            submit("handoff", quick=True, session=session, text=text, at=agent.reply_time(event) or now())
    return None


def swimlane_hook(agent, *python):
    """Handle the event on standard input. Whatever goes wrong, the agent carries on as normal."""
    try:
        output = record_hook_event(HOOK_AGENTS[agent], json.loads(read_stdin()), list(python) or [sys.executable])
        if output:
            print(output)
    except Exception as error:
        log_hook_problem("{}: {}".format(type(error).__name__, error))


# Installing

def main_clone():
    """The folder of the main clone, even when this file is running from one of its git worktrees."""
    folder = Path(__file__).resolve().parent
    if (folder / ".git").is_file():
        shared = Path(os.path.abspath(folder / (git(folder, "rev-parse", "--git-common-dir") or ".git")))
        if shared.name == ".git":
            return shared.parent
    return folder


def run_quietly(command, stdin=b""):
    """What a command prints, or None if it can't start, fails or hangs. A string goes to the shell."""
    try:
        result = subprocess.run(command, shell=isinstance(command, str), input=stdin, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return result.stdout.decode("utf-8", "replace").strip() if result.returncode == 0 else None


def lasting_python():
    """The command for a Python 3.9 or later whose path stays the same when Python is upgraded."""
    if WINDOWS:
        launchers = [Path(os.environ.get("SystemRoot", r"C:\Windows"), "py.exe"),
                     Path(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Launcher", "py.exe"),
                     shutil.which("py")]
        choices = [[str(launcher), "-3"] for launcher in launchers if launcher]
    else:
        choices = [["/usr/bin/python3"], ["/opt/homebrew/bin/python3"], ["/usr/local/bin/python3"]]
        if sys.platform == "darwin" and run_quietly(["xcode-select", "-p"]) is None:
            del choices[0]  # without Apple's developer tools, it only offers to install them
    for choice in choices + [[sys.executable]]:
        if os.path.isabs(choice[0]) and run_quietly(
                choice + ["-I", "-c", "import sys; print(sys.version_info >= (3, 9))"]) == "True":
            return choice
    raise Problem("No working Python 3.9 or later was found.")


def hook_handler(key, python, clone):
    """The settings entry for one hook."""
    return HOOK_AGENTS[key].handler(python + ["-I", "-c", HOOK_LAUNCHER, str(clone), key] + python)


def is_our_hook(handler):
    return "swimlane_hook" in json.dumps(handler)


def hook_runs(agent, handler):
    """Whether a hook starts and reaches this program."""
    return run_quietly(agent.start(handler), b'{"hook_event_name": "SelfTest"}') == HOOK_WORKS


def read_settings(path):
    """An agent's settings. A file that isn't in the expected form is reported and never changed."""
    try:
        settings = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except ValueError as error:
        raise Problem("{} isn't valid JSON, so nothing was changed: {}".format(path, error)) from None
    hooks = settings.get("hooks", {}) if isinstance(settings, dict) else None
    groups = list(hooks.values()) if isinstance(hooks, dict) else [None]
    if not all(isinstance(item, list) for item in groups) or not all(
            isinstance(group, dict) and isinstance(group.get("hooks", []), list) for item in groups for group in item):
        raise Problem("The hooks in {} aren't in the expected form, so nothing was changed.".format(path))
    return settings


def our_hooks(settings, event):
    return [handler for group in settings.get("hooks", {}).get(event, [])
            for handler in group.get("hooks", []) if is_our_hook(handler)]


def without_our_hooks(settings, events):
    """A copy of the settings without our hooks in these events, or anything that leaves empty."""
    settings = json.loads(json.dumps(settings))
    hooks = settings.get("hooks", {})
    for event in events:
        if not our_hooks(settings, event):
            continue
        groups = []
        for group in hooks[event]:
            others = [handler for handler in group.get("hooks", []) if not is_our_hook(handler)]
            if others or not group.get("hooks"):
                groups.append(dict(group, hooks=others) if others else group)
        hooks[event] = groups
        if not groups:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def replace_with_backup(path, text):
    """Replace an agent's file after copying the old one beside it. Return the copy's path, if any.

    If path is a link, the file it leads to is replaced, and the copy goes beside the link. The real file
    may be in someone's git repository, where a copy could be committed by accident.
    """
    path, real, backup, mode = Path(path), Path(os.path.realpath(path)), None, 0o600
    real.parent.mkdir(parents=True, exist_ok=True)
    if real.exists():
        mode, number = real.stat().st_mode & 0o777, 1
        name = "{}.backup-{}".format(path.name, time.strftime("%Y-%m-%d-%H-%M-%S"))
        backup = path.with_name(name)
        while backup.exists():
            number += 1
            backup = path.with_name("{}-{}".format(name, number))
        shutil.copy2(real, backup)
    replace_file(real, text)
    os.chmod(real, mode)
    return backup


def write_settings(path, settings):
    return replace_with_backup(path, json.dumps(settings, ensure_ascii=False, indent=2) + "\n")


# The skill and the rule

# `install` gives every agent the skill, and puts the rule in its global instructions. Both come from the
# clone's skills folder. See architecture/adrs/0015-installing-the-skill-and-rule.md

GUIDED_AGENTS = {"claude": "Claude Code", "codex": "Codex"}
SKILL_FILE = Path("track-swimlanes", "SKILL.md")
SKILL_MARK = "<!-- Installed by swimlanes.py install"
COMMAND_MARK = "{{swimlanes}}"  # in the clone's copies, where the command goes
RULE_BEGIN = "<!-- swimlanes:begin - swimlanes.py install replaces everything from here to swimlanes:end -->"
RULE_END = "<!-- swimlanes:end -->"
RULE_EDGE = re.compile(r"^<!-- swimlanes:(?:begin|end)\b", re.M)
RULE_BLOCK = re.compile(r"^<!-- swimlanes:begin\b.*?^<!-- swimlanes:end -->", re.M | re.S)

# How Claude Code reads imports: https://code.claude.com/docs/en/memory
IMPORT = re.compile(r"(?<!\S)@((?:\\ |\S)+)")
IMPORT_HOPS = 4
NOT_IMPORTS = re.compile(r"<!--.*?-->|^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1|\Z)"
                         r"|(?<!`)(`+)(?!`)(?:(?!\n\s*\n).)*?(?<!`)\2(?!`)", re.M | re.S)


def agent_folder(agent):
    variable, folder = {"claude": ("CLAUDE_CONFIG_DIR", ".claude"), "codex": ("CODEX_HOME", ".codex")}[agent]
    return Path(absolute(os.environ.get(variable) or Path.home() / folder))


def skill_path(agent):
    """Codex, Gemini and OpenCode all read ~/.agents/skills."""
    return (agent_folder(agent) if agent == "claude" else Path.home() / ".agents") / "skills" / SKILL_FILE


def instructions_path(agent):
    """The global instructions an agent reads. Codex reads only the first of its two that isn't empty."""
    if agent == "claude":
        return agent_folder(agent) / "CLAUDE.md"
    override = agent_folder(agent) / "AGENTS.override.md"
    return override if (read_instructions(override) or "").strip() else agent_folder(agent) / "AGENTS.md"


def read_instructions(path):
    """A file's exact text, or None if it doesn't exist."""
    try:
        return Path(path).read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise Problem("{} isn't valid UTF-8, so nothing was changed.".format(path)) from None


def imported_files(path):
    """The files that a CLAUDE.md imports with words such as @~/notes.md. They may not exist yet."""
    text = NOT_IMPORTS.sub(" ", read_instructions(path) or "")
    for name in IMPORT.findall(text):
        name = os.path.expanduser(name.replace("\\ ", " "))
        # The documentation doesn't say whether a link's imports start from the link or the real file.
        for folder in (Path(path).parent, Path(os.path.realpath(path)).parent):
            try:
                exists = read_instructions(folder / name) is not None
            except (OSError, ValueError, Problem):
                continue  # a picture or a folder, for example, can't hold the rule
            yield folder / name
            if exists:
                break


def loaded_files(agent):
    """The global instructions an agent loads, as {real path: the path that leads there}. Its own is first."""
    found, waiting = {}, [(instructions_path(agent), 0)]
    for path, hops in waiting:  # grows as imports are found
        real = os.path.realpath(path)
        if real not in found:
            found[real] = path
            if agent == "claude" and hops < IMPORT_HOPS:
                waiting += [(file, hops + 1) for file in imported_files(path)]
    return found


def has_rule(path):
    return bool(RULE_BLOCK.search(read_instructions(path) or ""))


def with_rule(text, rule):
    """The text with one up-to-date rule in it. Nothing else changes, not even the kind of line ending."""
    text = text or ""
    block = "{}\n{}\n{}".format(RULE_BEGIN, rule.strip(), RULE_END)
    if "\r\n" in text:
        block = block.replace("\n", "\r\n")
    first = RULE_BLOCK.search(text)
    if first:
        return text[:first.start()] + block + without_rule(text[first.end():])
    line = "\r\n" if "\r\n" in text else "\n"
    if not text.strip("\ufeff"):
        return text + block + line
    return text + line + block + line if text.endswith("\n") else text + line * 2 + block


def without_rule(text):
    """Undo with_rule, which leaves the text exactly as it was before."""
    found = RULE_BLOCK.search(text)
    while found:
        before, after = text[:found.start()], text[found.end():]
        if after in ("", "\n", "\r\n"):  # the block is last, so also remove the empty line put before it
            before, after = re.sub(r"\r?\n\Z" if after else r"(?:\r?\n){1,2}\Z", "", before), ""
        else:
            after = re.sub(r"\A\r?\n", "", after)
        text = before + after
        found = RULE_BLOCK.search(text)
    return text


def guide_changes(clone, add=(), remove=()):
    """What to write so that these agents have, or no longer have, the skill and the rule.

    Returns [(path, new text or None to delete it, what it holds)]. This only looks, and raises Problem if
    anything is in the way, so that nothing is changed halfway.
    """
    try:
        python = lasting_python()
        skill, rule = [(clone / "skills" / name).read_text(encoding="utf-8").replace(COMMAND_MARK, start(python, clone))
                       for name, start in ((SKILL_FILE, command_start), ("global-rule.md", shared_command_start))]
    except FileNotFoundError as error:
        raise Problem("The clone has no {}. Update it and try again. Nothing was changed."
                      .format(error.filename)) from None
    changes = []

    # The skill. Two agents' folders can be links to the same place.
    installed = {}
    for agent in GUIDED_AGENTS:
        text = read_instructions(skill_path(agent))
        installed[agent] = text if text is None or (SKILL_MARK in text and COMMAND_MARK not in text) else False
    having = ({agent for agent, text in installed.items() if text} | set(add)) - set(remove)
    wanted = {os.path.realpath(skill_path(agent)) for agent in having}
    places = {os.path.realpath(skill_path(agent)): (skill_path(agent), text) for agent, text in installed.items()}
    for real, (path, text) in places.items():
        if real not in wanted:
            if text:
                changes.append((path, None, "skill"))
        elif text is False:
            raise Problem("{} wasn't made by `install`, so nothing was changed. Move it away and try again."
                          .format(path))
        elif text != skill:
            changes.append((path, skill, "skill"))

    # The rule. Each agent should load it exactly once, wherever its instructions are.
    codex_files = {os.path.realpath(agent_folder("codex") / name): agent_folder("codex") / name
                   for name in ("AGENTS.md", "AGENTS.override.md")}
    loaded = {agent: loaded_files(agent) for agent in GUIDED_AGENTS}
    files = {**codex_files, **loaded["claude"]}
    having = {agent for agent in GUIDED_AGENTS if any(map(has_rule, loaded[agent].values()))}
    having = (having | set(add)) - set(remove)
    wanted = set()
    if "codex" in having:
        wanted.add(next(iter(loaded["codex"])))
    if "claude" in having and not wanted & set(loaded["claude"]):
        # Keep it where it is, unless that file is Codex's and Codex shouldn't have it.
        there = [real for real, path in loaded["claude"].items() if has_rule(path) and real not in codex_files]
        wanted.add((there or list(loaded["claude"]))[0])
    for real, path in sorted(files.items(), key=lambda item: item[0] not in wanted):  # add before removing
        text = read_instructions(path)
        if len(RULE_EDGE.findall(text or "")) != 2 * len(RULE_BLOCK.findall(text or "")):
            raise Problem("{} has a swimlanes:begin or swimlanes:end line without its partner, so nothing was "
                          "changed. Remove that line and try again.".format(path))
        new = with_rule(text, rule) if real in wanted else without_rule(text or "")
        if new != (text or ""):
            changes.append((path, new, "rule"))
    return changes


def change_guide(changes):
    """Make the changes, and print each file that changed."""
    for path, text, kind in changes:
        real = Path(os.path.realpath(path))
        place = "{} (a link to {})".format(path, real) if Path(path).is_symlink() else str(path)
        if text is None:
            real.unlink()
            with contextlib.suppress(OSError):  # the person has put something else in the folder
                real.parent.rmdir()
            print("Removed the skill: {}".format(place))
        elif kind == "skill":
            path.parent.mkdir(parents=True, exist_ok=True)
            print("{} the skill: {}".format("Updated" if path.exists() else "Added", place))
            replace_file(path, text)
        else:
            did = "Removed the rule from" if not RULE_BLOCK.search(text) else \
                "Updated the rule in" if has_rule(path) else "Added the rule to"
            backup = replace_with_backup(path, text)
            print("{}: {}{}".format(did, place, "\n  The file from before: {}".format(backup) if backup else ""))


def guided_agents(args):
    """The agents to give the skill and the rule: the one that was named, or each one used on this machine."""
    if args.hooks_only:
        return []
    return [agent for agent in GUIDED_AGENTS if args.agent == agent or not args.agent and agent_folder(agent).is_dir()]


def check_guide(agents):
    """Yield (is it fine, what was found) about the skill and the rule."""
    try:
        changes = guide_changes(main_clone(), add=agents)
    except Problem as problem:
        yield False, str(problem)
        return
    for path, text, kind in changes:
        yield False, "The {} is {} {}. Run: swimlanes.py install".format(
            kind, "out of date in" if (has_rule(path) if kind == "rule" else path.exists()) else "missing from", path)
    if agents and not changes:
        yield True, "The skill and the rule are up to date for {}".format(
            " and ".join(GUIDED_AGENTS[agent] for agent in agents))


AGENT = option("--agent", choices=sorted(GUIDED_AGENTS), help="one agent. Default: every agent used on this machine")
HOOKS_ONLY = option("--hooks-only", action="store_true", help="leave the skill and the rule out of it")
KEEP_SANDBOX = option("--keep-codex-sandbox", action="store_true", help="leave Codex's config.toml alone")
OPEN_SANDBOX = option("--open-codex-sandbox", action="store_true",
                      help="let Codex's sandbox write to the data folder, if you left that out before")
SETTINGS = option("--settings", metavar="FILE", help="a settings file to use instead of the agent's own")


def settings_argument(args, agent):
    return Path(absolute(args.settings)) if args.settings else HOOK_AGENTS[agent].settings_path()


def hook_agents(args):
    """The agents whose hooks to manage: the one that was named, or each one used on this machine."""
    if args.agent or args.settings:
        return [args.agent or "claude"]
    return [agent for agent in HOOK_AGENTS if agent_folder(agent).is_dir()]


def skipped_agents(args):
    """Yield why each agent that isn't used on this machine is left out."""
    for agent in GUIDED_AGENTS:
        if not args.agent and not agent_folder(agent).is_dir():
            yield "Skipped {}, because there is no {}. Once you use it, run install again".format(
                GUIDED_AGENTS[agent], agent_folder(agent))


@command("hook", "record a turn from an agent's hook",
         option("agent", choices=sorted(HOOK_AGENTS), help="the agent whose hook this is"),
         details="`install` sets this up, so you don't need to run it. It reads the hook's event as JSON from\n"
                 "standard input and always succeeds. Problems go to hook-problems.log in the data folder.",
         examples="swimlanes.py hook claude < event.json")
def run_hook(args):
    swimlane_hook(args.agent)


@command("install", "make agents record every turn, and tell them how to use the tracker", AGENT, SETTINGS, HOOKS_ONLY,
         KEEP_SANDBOX, OPEN_SANDBOX,
         details="""Adds three things, and prints each file it changes:

  hooks   two entries in the agent's settings, which record every turn
  skill   track-swimlanes in the agent's personal skills folder
  rule    a few marked lines in the agent's global instructions (CLAUDE.md or AGENTS.md)

A settings or instructions file is copied before it changes, and everything else in it is kept. Links are
followed. If CLAUDE.md imports AGENTS.md, the rule goes only in AGENTS.md. Run it again after updating or
moving the clone.

For Codex, the first install also adds the data folder to writable_roots in config.toml. That lets commands
in Codex's sandbox write there. To say no, use --keep-codex-sandbox. Every turn is still recorded, but Codex
has to ask you before it can add goals and completed work. Later installs don't change config.toml.""",
         examples="""swimlanes.py install
swimlanes.py install --keep-codex-sandbox
swimlanes.py install --hooks-only
swimlanes.py install --agent codex
swimlanes.py install --settings ~/other-profile/settings.json""")
def run_install(args):
    if args.keep_codex_sandbox and args.open_codex_sandbox:
        raise Problem("Choose --keep-codex-sandbox or --open-codex-sandbox, not both. Nothing was changed.")
    read_store()  # explains what to do if `init` hasn't been run
    agents = guided_agents(args)
    changes = guide_changes(main_clone(), add=agents) if agents else []  # finds any problem before changing anything
    install_hooks(args)
    for message in skipped_agents(args):
        print(message)
    if args.hooks_only:
        return
    change_guide(changes)
    if agents and not changes:
        print("The skill and the rule are already up to date")
    for agent in agents:
        own, *imported = loaded_files(agent).values()
        for path in filter(has_rule, imported):
            print("{} reads the rule in {}, because {} imports it".format(GUIDED_AGENTS[agent], path, own))


def install_hooks(args):
    clone, python = main_clone(), lasting_python()
    plans = []
    for key in hook_agents(args):  # finds any problem before changing anything
        agent, path = HOOK_AGENTS[key], settings_argument(args, key)
        settings, handler = read_settings(path), hook_handler(key, python, clone)
        if not hook_runs(agent, handler):
            raise Problem("The swimlanes.py in {} can't run hooks. Update that clone and try again. "
                          "Nothing was changed.".format(clone))
        plans.append((agent, path, settings, handler))
    for agent, path, settings, handler in plans:
        first = not any(our_hooks(settings, event) for event in HOOK_EVENTS)
        wrong = [event for event in HOOK_EVENTS if our_hooks(settings, event) != [handler]]
        if wrong:
            settings = without_our_hooks(settings, wrong)
            for event in wrong:
                settings.setdefault("hooks", {}).setdefault(event, []).append({"hooks": [handler]})
            backup = write_settings(path, settings)
            print("Installed in {}".format(path))
            if backup:
                print("The settings from before are in {}".format(backup))
        else:
            print("Already installed in {}".format(path))
        # Only the first time, so that running this again never undoes a person's choice to leave it out.
        if args.open_codex_sandbox or first and not args.keep_codex_sandbox:
            change_extra(agent, path, wanted=True)
        elif args.keep_codex_sandbox and agent.plan_extra(path, wanted=False):
            print("The data folder is already in the writable folders in Codex's config.toml. To take it out, run "
                  "uninstall and then this again")
        found = list(agent.check_extra(path, settings))
        problems = [message for fine, message in found if fine is False]
        print("\n".join(problems) or "Every prompt you send in {} is now recorded".format(agent.title))
        for fine, message in found:
            if fine is None:
                print(message)
    if plans and os.environ.get("SWIMLANES_HOME"):
        print("SWIMLANES_HOME is set here. A session's hooks use it only if that session has it set too.")
    if plans:
        print("To check the setup, run: swimlanes.py doctor")


def change_extra(agent, path, wanted):
    """Make an agent's changes outside its hooks file. If one can't be made, check_extra says so."""
    with contextlib.suppress(Problem):
        for file, text in agent.plan_extra(path, wanted):
            backup = replace_with_backup(file, text)
            print("{} the data folder {} the writable folders in {}{}".format(
                *(("Added", "to") if wanted else ("Removed", "from")), file,
                "\nThe file from before is {}".format(backup) if backup else ""))


@command("uninstall", "remove the hooks, the skill and the rule", AGENT, SETTINGS, HOOKS_ONLY,
         details="Removes only what `install` added, after making dated backups. The history is kept.",
         examples="""swimlanes.py uninstall
swimlanes.py uninstall --hooks-only""")
def run_uninstall(args):
    agents = [] if args.hooks_only else [args.agent] if args.agent else list(GUIDED_AGENTS)
    changes = guide_changes(main_clone(), remove=agents) if agents else []
    uninstall_hooks(args)
    if args.hooks_only:
        return
    change_guide(changes)
    if not changes:
        print("The skill and the rule are not installed")
    for agent in agents:
        for path in loaded_files(agent).values():
            if has_rule(path):
                print("{} still reads the rule in {}, which another agent uses too".format(GUIDED_AGENTS[agent], path))


def uninstall_hooks(args):
    plans = [(HOOK_AGENTS[key], path, read_settings(path))
             for key in hook_agents(args) for path in [settings_argument(args, key)]]
    for agent, path, settings in plans:
        events = [event for event in settings.get("hooks", {}) if our_hooks(settings, event)]
        if events:
            backup = write_settings(path, without_our_hooks(settings, events))
            print("Removed from {}\nThe settings from before are in {}".format(path, backup))
        else:
            print("Not installed in {}".format(path))
        change_extra(agent, path, wanted=False)


def check_data():
    """Yield (is it fine, what was found) about the data folder."""
    try:
        yield True, "The history has {} swimlane(s): {}".format(len(read_store().lanes), page_path())
        with write_lock("doctor", quick=True):
            pass
        yield True, "The write lock is free"
    except Problem as problem:
        yield False, str(problem)
    failed = len(list((home() / "pending").glob("*.failed")))
    if failed:
        yield False, "{} change(s) could not be applied: the .failed files in {}".format(failed, home() / "pending")
    log = home() / "hook-problems.log"
    if log.exists():
        recent = []
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            with contextlib.suppress(*DAMAGE):
                if (when(now()) - when(line.split(" ")[0])).days < 7:
                    recent.append(line)
        if recent:
            yield False, "{} hook problem(s) in the last 7 days. The newest: {}. The rest: {}".format(
                len(recent), recent[-1], log)


def check_hooks(agent, path):
    """Yield (is it fine, what was found) about an agent's hooks."""
    try:
        settings = read_settings(path)
    except Problem as problem:
        yield False, str(problem)
        return
    different = {}
    for event in HOOK_EVENTS:
        found = our_hooks(settings, event)
        yield len(found) == 1, "{} {} hook(s) in {}{}".format(
            len(found), event, path, "" if len(found) == 1 else ". Run: swimlanes.py install")
        different.update((json.dumps(handler), handler) for handler in found)
    for handler in different.values():
        try:
            words = agent.words(handler)
            python, clone = words[0], Path(words[words.index(HOOK_LAUNCHER) + 1])
        except DAMAGE:
            yield False, "The hook is from another version of swimlanes.py. Run: swimlanes.py install"
            continue
        began = time.monotonic()
        if not shutil.which(python):
            yield False, "Python is no longer at {}. Run: swimlanes.py install".format(python)
        elif not (clone / "swimlanes.py").is_file():
            yield False, "The clone is no longer at {}. Run install from where it is now".format(clone)
        elif not hook_runs(agent, handler):
            yield False, "The hook doesn't run with {} and the clone at {}".format(python, clone)
        else:
            yield True, "The hook runs in {:.2f} seconds, with {} and the clone at {}".format(
                time.monotonic() - began, python, clone)
    yield from agent.check_extra(path, settings)


@command("doctor", "check the data, the hooks, the skill and the rule", AGENT, SETTINGS, HOOKS_ONLY,
         details="Changes nothing. Exits with code 1 if it finds a problem.",
         examples="""swimlanes.py doctor
swimlanes.py doctor --hooks-only""")
def run_doctor(args):
    problems = 0
    hooks = [(fine, "{}: {}".format(HOOK_AGENTS[key].title, message)) for key in hook_agents(args)
             for fine, message in check_hooks(HOOK_AGENTS[key], settings_argument(args, key))]
    for message in skipped_agents(args):
        print("{:8} {}".format("-", message))
    for fine, message in [*check_data(), *hooks, *(check_guide(guided_agents(args)) if not args.hooks_only else [])]:
        print("{:8} {}".format({True: "ok", False: "PROBLEM", None: "-"}[fine], message))
        problems += fine is False
    if problems:
        raise Problem("{} problem(s) found.".format(problems))
    print("Everything works.")


# ---------------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------------

def build_parser():
    layout = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(
        prog="swimlanes.py", formatter_class=layout,
        description="Keep one history of everything a person and their coding agents are working on.",
        epilog="""examples, one turn from start to finish:
  swimlanes.py init
  echo "Fix the login bug" | swimlanes.py prompt --agent Claude --session 4f1c
  swimlanes.py update --session 4f1c --goal "Fix the login bug" --work "Fixed the token check"
  echo "Fixed. Please try it." | swimlanes.py handoff --session 4f1c
  swimlanes.py list

The data is in ~/agent-swimlanes, or in the folder that SWIMLANES_HOME names.
For more examples: swimlanes.py COMMAND --help""")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    for name, (function, summary, options, details, examples) in COMMANDS.items():
        sub = commands.add_parser(
            name, help=summary, formatter_class=layout,
            description=summary[0].upper() + summary[1:] + "." + ("\n\n" + details if details else ""),
            epilog="examples:\n" + "\n".join("  " + line if line else "" for line in examples.split("\n")))
        for names, settings in options:
            sub.add_argument(*names, **settings)
        sub.set_defaults(function=function)
    return parser


def main(arguments=None):
    if sys.version_info < (3, 9):
        print("swimlanes.py needs Python 3.9 or later.", file=sys.stderr)
        return 1
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(arguments)
    try:
        args.function(args)
        return 0
    except Problem as problem:
        print(problem, file=sys.stderr)
    except OSError as error:
        print("Could not read or write the swimlane data: {}. Tell the person.".format(error), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
