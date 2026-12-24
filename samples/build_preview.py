#!/usr/bin/env python3
"""Build a preview of the dashboard from sample data.

It puts the data into a copy of starter/swimlanes.html, so you can see the page working without
touching your own history.

examples:
  python3 samples/build_preview.py
      write build/preview.html from samples/swimlanes.jsonl

  python3 samples/build_preview.py --open
      the same, then open it in your browser

  python3 samples/build_preview.py --lanes 500 --nodes 40 --output build/large.html
      make up a large history, to check that the page stays fast

On Windows, use "py -3" in place of "python3".
"""

import argparse
import datetime
import json
import pathlib
import re
import sys
import webbrowser

REPO = pathlib.Path(__file__).resolve().parent.parent
PAGE = REPO / "starter" / "swimlanes.html"
DATA = REPO / "samples" / "swimlanes.jsonl"
OUTPUT = REPO / "build" / "preview.html"


def fill_tag(page, tag_id, content):
    """Replace what is inside one data tag. Every < is escaped, so text can't close the tag."""
    pattern = re.compile(r'(<script type="[^"]+" id="%s">\n).*?(</script>)' % re.escape(tag_id), re.DOTALL)
    safe = content.replace("<", "\\u003c")
    filled, found = pattern.subn(lambda match: match.group(1) + safe + match.group(2), page)
    if found != 1:
        raise ValueError("expected one %s tag in the page, found %d" % (tag_id, found))
    return filled


def build_page(page, lines, user_name):
    settings = json.dumps({"schemaVersion": 1, "userName": user_name}, ensure_ascii=False, separators=(",", ":"))
    page = fill_tag(page, "swimlane-settings", settings + "\n")
    return fill_tag(page, "swimlane-data", "".join(line + "\n" for line in lines))


def made_up_lanes(lane_count, node_count, user_name):
    """Yield a large invented history, one JSON line for each swimlane."""
    zone = datetime.timezone.utc
    first = datetime.datetime(2026, 1, 1, 8, 0, tzinfo=zone)
    paragraph = ("This is invented text for a speed test. It is about as long as a real reply, with a list "
                 "and some `code`, so the page has a realistic amount to read.\n\n- One point\n- Another point\n\n")
    for lane in range(lane_count):
        agent = ("Claude", "Codex", "Gemini")[lane % 3]
        nodes = []
        for step in range(node_count):
            time = first + datetime.timedelta(hours=lane * 14, minutes=step * 7)
            goal = "Swimlane %d, step %d of a made-up goal" % (lane + 1, step + 1)
            nodes.append({
                "swimlaneName": nodes[0]["name"] if nodes else None,
                "name": time.strftime("%Y-%m-%d-%H-%M-%S-") + "swimlane-%d-step-%d-of-a-made-up-goal" % (lane + 1, step + 1),
                "goal": goal,
                "promptOrInstructions": paragraph * (1 + (lane + step) % 12),
                "timestamp": time.isoformat(),
                "parent": nodes[-1]["name"] if nodes else None,
                "actor": user_name if step % 2 else agent,
                "workCompleted": [] if step % 2 else ["Finished step %d" % (step + 1)],
                "startDirectory": "~/code/example",
                "directoriesTouched": [], "repositoriesTouched": [], "commits": [], "prs": [],
            })
        nodes[0]["swimlaneName"] = nodes[0]["name"]
        done = lane % 5 == 4
        yield json.dumps({
            "schemaVersion": 1, "swimlaneName": nodes[0]["name"], "status": "done" if done else "active",
            "doneAt": nodes[-1]["timestamp"] if done else None,
            "sessions": [{"agent": agent, "surface": agent + " CLI", "id": "example-%d" % lane}], "nodes": nodes,
        }, ensure_ascii=False, separators=(",", ":"))


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def main(arguments=None):
    summary, _, details = __doc__.partition("\n\n")
    parser = argparse.ArgumentParser(description=summary, epilog=details, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=pathlib.Path, default=DATA, help="a file with one swimlane per line (default: samples/swimlanes.jsonl)")
    parser.add_argument("--output", type=pathlib.Path, default=OUTPUT, help="where to write the page (default: build/preview.html)")
    parser.add_argument("--user", default="Sam", help="the person's name in the data (default: Sam)")
    parser.add_argument("--lanes", type=positive, help="make up this many swimlanes instead of reading --data")
    parser.add_argument("--nodes", type=positive, default=40, help="nodes in each made-up swimlane (default: 40)")
    parser.add_argument("--open", action="store_true", help="open the page in your browser")
    options = parser.parse_args(arguments)

    if options.lanes:
        lines = list(made_up_lanes(options.lanes, options.nodes, options.user))
    else:
        lines = [line for line in options.data.read_text(encoding="utf-8").split("\n") if line.strip()]
    page = build_page(PAGE.read_text(encoding="utf-8"), lines, options.user)

    options.output.parent.mkdir(parents=True, exist_ok=True)
    with open(options.output, "w", encoding="utf-8", newline="\n") as file:
        file.write(page)
    print("Wrote %d swimlanes to %s" % (len(lines), options.output))
    if options.open:
        webbrowser.open(options.output.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
