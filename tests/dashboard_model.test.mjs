// Tests the parts of the dashboard that need no page: reading data, the tree, copying, formatting.
//   node --test tests/dashboard_model.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const page = readFileSync(new URL("../starter/swimlanes.html", import.meta.url), "utf8");
const source = /<script id="swimlane-model">([\s\S]*?)<\/script>/.exec(page)[1];
const Model = vm.runInThisContext(source + "\nModel;");

const node = (name, parent, more = {}) => ({ name, parent, goal: name, actor: "Claude", timestamp: "2026-01-01T00:00:00Z", ...more });
const lane = (nodes, more = {}) => Model.readLanes(JSON.stringify({ swimlaneName: "lane", status: "active", nodes, ...more })).lanes[0];
const names = rows => rows.map(row => `${row.depth}:${row.node.name}`);

test("a damaged line is counted and hides nothing else", () => {
  const good = JSON.stringify({ swimlaneName: "a", nodes: [node("a", null)] });
  const { lanes, unreadable } = Model.readLanes(`${good}\n{"broken\n\n${good}\n{"nodes":[]}\nnull\n`);
  assert.equal(lanes.length, 2);
  assert.equal(unreadable, 3);
});

test("the newest swimlane comes first, by the moment work started", () => {
  const at = (name, timestamp) => lane([node(name, null, { timestamp })], { swimlaneName: name });
  const sorted = Model.newestFirst([at("early", "2026-05-01T09:00:00-08:00"), at("late", "2026-05-01T10:00:00-08:00"), at("middle", "2026-05-01T19:30:00+02:00")]);
  assert.deepEqual(sorted.map(item => item.name), ["late", "middle", "early"]);
});

test("rows appear only beneath expanded nodes, oldest child first", () => {
  const one = lane([node("root", null), node("a", "root"), node("b", "root"), node("a1", "a")]);
  const key = name => "lane\n" + name;
  assert.deepEqual(names(Model.rowsOf(one, new Set())), ["0:root"]);
  assert.deepEqual(names(Model.rowsOf(one, new Set([key("root")]))), ["0:root", "1:a", "1:b"]);
  assert.deepEqual(names(Model.rowsOf(one, new Set([key("root"), key("a")]))), ["0:root", "1:a", "2:a1", "1:b"]);
  assert.deepEqual(names(Model.rowsOf(one, new Set([key("a")]))), ["0:root"]);
});

test("a node with a missing parent, or in a loop, still appears", () => {
  const one = lane([node("root", null), node("lost", "nowhere"), node("x", "y"), node("y", "x"), node("self", "self")]);
  const all = Model.descendantsOf(one, one.root).map(item => item.name);
  assert.deepEqual([...all].sort(), ["lost", "self", "x", "y"]);
});

test("it waits on the person only when the newest node is theirs and it isn't done", () => {
  const nodes = [node("root", null), node("reply", "root", { actor: "Sam" })];
  assert.equal(Model.waitsOnPerson(lane(nodes), "Sam"), true);
  assert.equal(Model.waitsOnPerson(lane(nodes, { status: "done" }), "Sam"), false);
  assert.equal(Model.waitsOnPerson(lane([...nodes, node("next", "reply")]), "Sam"), false);
});

test("each actor has one kind", () => {
  assert.deepEqual(["Sam", "Claude", "Codex", "Gemini", "", undefined].map(actor => Model.kindOf(actor, "Sam")),
    ["person", "claude", "codex", "other", "other", "other"]);
});

test("Copy Details has a heading for every field", () => {
  const markdown = Model.nodeMarkdown(node("n", "p", {
    swimlaneName: "s", promptOrInstructions: "Do it", workCompleted: ["One", "Two"], startDirectory: "~/code", directoriesTouched: [], repositoriesTouched: ["a/b"],
    commits: [{ hash: "abc", repo: "a/b", branch: "main", pushedToOrigin: false, pr: null }],
    prs: [{ url: "https://git.example.com/a/b/pull/1", repo: "a/b", branch: "x", merged: true, dateCreated: "2026-01-02" }],
  }));
  assert.deepEqual(markdown.match(/^## .*/gm).map(line => line.slice(3)), ["swimlaneName", "name", "goal", "promptOrInstructions", "timestamp",
    "parent", "actor", "workCompleted", "startDirectory", "directoriesTouched", "repositoriesTouched", "commits", "prs"]);
  for (const part of ["```\nDo it\n```", "- One\n- Two", "- `a/b`", "- hash: abc", "- pushedToOrigin: false", "- pr: none", "- merged: true", "## directoriesTouched\n\nNone"]) {
    assert.ok(markdown.includes(part), part);
  }
});

test("the fence is longer than any run of backticks in the prompt", () => {
  for (const [inside, fence] of [["plain", "```"], ["```js\n1\n```", "````"], ["a ``````` b", "````````"]]) {
    assert.equal(Model.codeBlock(inside), `${fence}\n${inside}\n${fence}`);
  }
});

test("the done prompt starts with the fixed line", () => {
  const lines = Model.donePrompt("2026-01-01-00-00-00-goal").split("\n");
  assert.equal(lines[0], "Mark this swimlane done: 2026-01-01-00-00-00-goal");
  assert.ok(lines.includes("python3 swimlanes.py done 2026-01-01-00-00-00-goal"));
  assert.match(lines.join("\n"), /track-swimlanes skill/);
  assert.match(lines.join("\n"), /confirm/);
});

test("only http and https addresses become links", () => {
  for (const bad of ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,x", "file:///etc/passwd", "vbscript:x", "//example.com", "nonsense"]) {
    assert.equal(Model.safeUrl(bad), null, bad);
    assert.deepEqual(Model.parseInline(`[x](${bad})`), [`[x](${bad})`]);
  }
  assert.equal(Model.parseInline("[x](https://example.com/a_(b))")[0].href, "https://example.com/a_(b)");
  const [before, link, after] = Model.parseInline("see https://example.com/a_b, then");
  assert.deepEqual([before, link.href, after], ["see ", "https://example.com/a_b", ", then"]);
});

test("ordinary text isn't mistaken for formatting", () => {
  for (const same of ["snake_case_name and __init__x", "2 * 3 * 4", "a*b*c", "*.py and *.js", "`unclosed", "**unclosed", "<b>bold</b> &amp;", "~/code/x ~ y"]) {
    assert.deepEqual(Model.parseInline(same), [same]);
  }
});

test("formatting is read into plain objects", () => {
  assert.deepEqual(Model.parseInline("a **b `c`** *d*"), ["a ", { type: "strong", inline: ["b ", { type: "code", text: "c" }] }, " ", { type: "em", inline: ["d"] }]);
  const blocks = Model.parseBlocks("# T\n\ntext\nmore\n\n1. one\n   - in\n2. two\n\n> q\n\n| a | b |\n|---|--:|\n| 1 | 2 |\n\n---\n\n````md\n```\nx\n```\n````");
  assert.deepEqual(blocks.map(block => block.type), ["h", "p", "list", "quote", "table", "hr", "pre"]);
  assert.equal(blocks[2].items.length, 2);
  assert.equal(blocks[2].items[0][1].type, "list");
  assert.equal(blocks[6].text, "```\nx\n```");
});

test("no text is lost and nothing hangs on hostile or huge input", () => {
  const flat = value => typeof value === "string" ? value : Array.isArray(value) ? value.map(flat).join("") : value && typeof value === "object" ? flat(Object.values(value)) : "";
  for (const hostile of ["*a ".repeat(40000), "`".repeat(40000), "` `` ".repeat(20000), "[".repeat(40000), "> ".repeat(2000) + "end", "**a".repeat(30000),
    "- x\n".repeat(20000), "| a ".repeat(20000), "[a](".repeat(20000), "https://".repeat(10000), "_ ".repeat(30000), " ".repeat(40000) + "x", "- ".repeat(5000) + "end"]) {
    const started = performance.now(), blocks = Model.parseBlocks(hostile);
    assert.ok(performance.now() - started < 2000, `${hostile.slice(0, 12)} took ${performance.now() - started} ms`);
    assert.ok(blocks.length === 0 || flat(blocks).length > 0);
  }
  assert.match(flat(Model.parseBlocks("- a\n\n  b\n- c\nlazy\n\n```\nnever closed")), /a.*b.*c.*lazy.*never closed/s);
});
