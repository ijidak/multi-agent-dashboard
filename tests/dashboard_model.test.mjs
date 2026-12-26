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

test("a remembered node is found again after it is renamed or moved, but never confused with another", () => {
  const at = second => ({ timestamp: `2026-01-01T00:00:0${second}.123Z` });
  const old = lane([node("root", null, at(1)), node("a", "root", at(2)), node("b", "a", at(3)), node("c", "b", at(3))]);
  const places = old.nodes.map(item => JSON.parse(JSON.stringify(Model.placeOf(old, item))));
  const found = (...lanes) => places.map(Model.finder(lanes)).map(item => item && `${item.lane.name}/${item.node.name}`);
  assert.deepEqual(found(old), ["lane/root", "lane/a", "lane/b", "lane/c"]);
  const renamed = lane([node("new root", null, at(1)), node("a", "new root", at(2))], { swimlaneName: "new lane" });
  const moved = lane([node("b", null, at(3)), node("new c", "b", at(3))], { swimlaneName: "other" });
  assert.deepEqual(found(renamed, moved), ["new lane/new root", "new lane/a", "other/b", null], "two nodes share c's time, so it isn't guessed");
  assert.deepEqual([null, 7, [], ["x"]].map(Model.finder([old])), [null, null, null, null]);
});

test("a link finds a swimlane or node by name, or by its time if it was renamed", () => {
  const time = "2026-01-31-09-30-0";
  const one = lane([node(time + "0-new-name", null), node(time + "1-a", time + "0-new-name"), node(time + "2-b", time + "1-a"), node(time + "2-c", time + "2-b")],
    { swimlaneName: time + "0-new-name" });
  const found = hash => Model.linked([one], hash)?.node.name ?? null;
  assert.equal(found("#" + time + "0-new-name"), time + "0-new-name");
  assert.equal(found("#" + time + "2-c"), time + "2-c");
  assert.equal(found("#" + time + "0-old-name"), time + "0-new-name", "renamed");
  assert.equal(found("#" + time + "2-old"), null, "two nodes share that time, so it isn't guessed");
  for (const wrong of ["", "#", "#nothing", "#%", undefined]) assert.equal(found(wrong), null);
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

test("the resume command goes to the session's folder and names its session", () => {
  const command = (startDirectory, sessions = [{ agent: "Claude", id: "4f1c-9a" }], root = null) => {
    const one = lane([node("root", null, { startDirectory: root }), node("a", "root", { startDirectory })], { sessions });
    return Model.resumeCommand(one, one.nodes[1]);
  };
  const codex = [{ agent: "Codex", id: "9a2b" }];
  assert.equal(command("/home/sam/shop"), "cd /home/sam/shop && claude --resume 4f1c-9a");
  assert.equal(command("/home/sam/shop", codex), "cd /home/sam/shop && codex resume 9a2b");
  assert.equal(command("~/shop"), "cd ~/shop && claude --resume 4f1c-9a");
  assert.equal(command("~/my shop"), "cd ~/'my shop' && claude --resume 4f1c-9a", "a shell doesn't expand ~ in quotes");
  assert.equal(command("/a/Sam's $(shop) `x`"), "cd '/a/Sam'\\''s $(shop) `x`' && claude --resume 4f1c-9a");
  assert.equal(command("C:\\code\\shop", codex), "cd C:\\code\\shop; codex resume 9a2b", "Windows PowerShell has no &&");
  assert.equal(command("C:\\Sam's shop"), "cd 'C:\\Sam''s shop'; claude --resume 4f1c-9a");
  assert.equal(command("C:\\a\u2019; calc"), "cd 'C:\\a\u2019\u2019; calc'; claude --resume 4f1c-9a", "PowerShell ends the text at a curly quote too");
  assert.equal(command(null, undefined, "/home/sam/shop"), "cd /home/sam/shop && claude --resume 4f1c-9a", "the root's folder stands in");
  assert.equal(command("/shop", [{ agent: "Claude", id: "old" }, { agent: "Codex", id: "new" }]), "cd /shop && codex resume new");
});

test("there is no resume command when it wouldn't be right or safe", () => {
  const command = (startDirectory, sessions) => {
    const one = lane([node("root", null, { startDirectory })], { sessions });
    return Model.resumeCommand(one, one.root);
  };
  const claude = id => [{ agent: "Claude", id }];
  for (const id of ["", undefined, "a; rm -rf x", "$(x)", "--help", "a\nb", "a b"]) assert.equal(command("/shop", claude(id)), null, String(id));
  for (const folder of [null, "", "shop", "-", "~sam/shop", "/shop\nrm -rf x", "/shop\u001b[201~"]) assert.equal(command(folder, claude("4f1c")), null, String(folder));
  for (const sessions of [undefined, [], [null], [{ agent: "Gemini", id: "77d0" }], [{ agent: "constructor", id: "77d0" }]]) assert.equal(command("/shop", sessions), null);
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

/* ---------- search, filters and sorting ---------- */

const commit = more => ({ hash: "a1b2c3d4", repo: "acme/shop", branch: "main", pushedToOrigin: true, pr: null, ...more });
const pr = more => ({ url: "https://git.example.com/acme/shop/pull/7", repo: "acme/shop", branch: "main", merged: false, dateCreated: "2026-03-04T12:00:00Z", ...more });
/** The names of the nodes that match, across the swimlanes given. */
const found = (lanes, query, filters = {}) =>
  [...Model.findMatches([lanes].flat(), Model.readQuery(query), filters).values()].flatMap(nodes => [...nodes].map(item => item.name));

test("oldest first is newest first backwards", () => {
  const lanes = ["2026-01-02", "2026-01-01", "2026-01-03", "2026-01-01"].map((day, i) => lane([node("n" + i, null, { timestamp: day + "T00:00:00Z" })], { swimlaneName: "s" + i }));
  assert.deepEqual(Model.oldestFirst(lanes).map(item => item.name), ["s1", "s3", "s0", "s2"]);
  assert.deepEqual(Model.oldestFirst(lanes), Model.newestFirst(lanes).reverse());
});

test("a query is read as words, quoted phrases and an optional goal: at the start", () => {
  assert.deepEqual(Model.readQuery("  Fix  the \"Login Page\" "), { field: "all", terms: ["fix", "the", "login page"] });
  assert.deepEqual(Model.readQuery("goal:some goal text"), { field: "goal", terms: ["some", "goal", "text"] });
  assert.deepEqual(Model.readQuery(" GOAL: Caf\u00e9"), { field: "goal", terms: ["cafe"] });
  assert.deepEqual(Model.readQuery("goal:a goal:b"), { field: "goal", terms: ["a", "goal:b"] });
  assert.deepEqual(Model.readQuery("the goal:x"), { field: "all", terms: ["the", "goal:x"] });
  assert.deepEqual(Model.readQuery('"not closed'), { field: "all", terms: ["not closed"] });
  for (const nothing of ["", "   ", "goal:", "goal:  ", '"', '""']) assert.deepEqual(Model.readQuery(nothing).terms, [], nothing);
});

test("goal: searches goals only", () => {
  const one = lane([node("n1", null, { goal: "Fix the login page", promptOrInstructions: "checkout" }), node("n2", "n1", { goal: "Review", promptOrInstructions: "the login page" })]);
  assert.deepEqual(found(one, "goal:login"), ["n1"]);
  assert.deepEqual(found(one, "goal:PAGE fix"), ["n1"], "any order, any capitals");
  assert.deepEqual(found(one, 'goal:"page fix"'), []);
  assert.deepEqual(found(one, "goal:checkout"), []);
  assert.deepEqual(found(one, "login"), ["n1", "n2"]);
});

test("plain text searches every field except dates", () => {
  const root = "2026-05-06-07-08-09-plan-the-garden", name = "2026-05-06-08-00-00-buy-some-seeds";
  const one = lane([node(root, null, { goal: "Plan", swimlaneName: root }), node(name, root, {
    swimlaneName: root, goal: "Goalword", promptOrInstructions: "Promptword", timestamp: "2026-05-06T08:00:00Z", actor: "Codex", workCompleted: ["Workword"],
    startDirectory: "~/startword", directoriesTouched: ["~/dirword"], repositoriesTouched: ["org/repoword"],
    commits: [commit({ hash: "feedface", repo: "org/commitrepo", branch: "commitbranch", pr: "https://git.example.com/pull/88" })],
    prs: [pr({ url: "https://git.example.com/pull/99", repo: "org/prrepo", branch: "prbranch", dateCreated: "2026-05-07T08:00:00Z" })],
  })], { swimlaneName: root });
  for (const word of ["goalword", "promptword", "codex", "workword", "startword", "dirword", "repoword", "feedface", "commitrepo", "commitbranch", "pull/88",
    "pull/99", "prrepo", "prbranch", "some-seeds", "goalword codex dirword"]) assert.deepEqual(found(one, word), [name], word);
  for (const date of ["2026", "2026-05-06", "2026-05-07", "08:00"]) assert.deepEqual(found(one, date), [], date);
  assert.deepEqual(found(one, name), [name], "a whole name can be pasted");
  assert.deepEqual(found(lane([node("n", null, { promptOrInstructions: "Due 2026-05-09" })]), "2026-05-09"), ["n"], "a date someone wrote is text");
});

test("a node that only names a matching parent or swimlane isn't a match itself", () => {
  const root = "2026-05-06-07-08-09-plan-the-garden";
  const one = lane([node(root, null, { goal: "Plan the garden", swimlaneName: root }), node("child", root, { goal: "Order", promptOrInstructions: "seeds", swimlaneName: root })], { swimlaneName: root });
  assert.deepEqual(found(one, "garden"), [root]);
  assert.deepEqual(found(one, "garden seeds"), ["child"], "but the names still count alongside its own words");
  assert.deepEqual(found(lane([node("a", null), node("b", "2026-05-06-07-08-09-gone-parent")]), "gone-parent"), ["b"], "unless nothing else has that name");
});

test("accents make no difference, and other alphabets work", () => {
  const one = lane([node("n", null, { goal: "Cr\u00e8me br\u00fbl\u00e9e \u6771\u4eac\u30ac\u30a4\u30c9" })]);
  for (const query of ["creme brulee", "cre\u0300me", "\u6771\u4eac", "\u30ac\u30a4\u30c9"]) assert.deepEqual(found(one, query), ["n"], query);
  assert.deepEqual(found(one, "\u30ab\u30a4\u30c9"), [], "a different Japanese letter");
});

test("the marked words are the ones in the original text", () => {
  const marks = (value, ...terms) => Model.rangesOf(value, terms).map(([start, end]) => value.slice(start, end));
  assert.deepEqual(marks("Fix the fix", "fix"), ["Fix", "fix"]);
  assert.deepEqual(marks("abcd", "abc", "bcd"), ["abcd"]);
  assert.deepEqual(marks("\ud83c\udf55 Cr\u00e8me \u0130stanbul", "creme", "istanbul"), ["Cr\u00e8me", "\u0130stanbul"]);
  assert.deepEqual(marks("2026-05-06-07-08-09-step-05", "05"), ["05"], "not in the date at the start of a name");
  assert.deepEqual(marks("a.b", "."), ["."]);
});

test("every structured field on a node has a filter", () => {
  const yes = more => node("yes", null, { timestamp: "2026-05-06T12:00:00Z", ...more });
  const no = lane([node("no", null, { actor: "Codex", timestamp: "2020-01-01T12:00:00Z", swimlaneName: "x" })], { swimlaneName: "x" });
  for (const [filters, more] of [
    [{ actor: "Claude" }], [{ timestamp: { from: "2026-05-01", to: "2026-05-09" } }], [{ goal: "tidy" }, { goal: "Tidy up" }],
    [{ promptOrInstructions: "please" }, { promptOrInstructions: "Please do" }], [{ workCompleted: "done two" }, { workCompleted: ["Done one", "And two"] }],
    [{ startDirectory: "~/a" }, { startDirectory: "~/a" }], [{ directory: "~/b" }, { directoriesTouched: ["~/a", "~/b"] }],
    [{ repository: "o/r" }, { repositoriesTouched: ["o/r"] }], [{ repository: "o/r" }, { commits: [commit({ repo: "o/r" })] }], [{ repository: "o/r" }, { prs: [pr({ repo: "o/r" })] }],
    [{ branch: "b" }, { commits: [commit({ branch: "b" })] }], [{ branch: "b" }, { prs: [pr({ branch: "b" })] }],
    [{ pr: "pull/7" }, { prs: [pr()] }], [{ pr: "pull/8" }, { commits: [commit({ pr: "https://git.example.com/pull/8" })] }],
    [{ hash: "A1B2" }, { commits: [commit()] }], [{ pushed: "yes" }, { commits: [commit()] }], [{ pushed: "no" }, { commits: [commit({ pushedToOrigin: false })] }],
    [{ merged: "yes" }, { prs: [pr({ merged: true })] }], [{ merged: "no" }, { prs: [pr()] }], [{ prCreated: { from: "2026-03-01" } }, { prs: [pr()] }],
    [{ swimlaneName: "special" }, { swimlaneName: "special-lane" }], [{ name: "yes" }], [{ parent: "above" }, { parent: "above" }],
  ]) assert.deepEqual(found([lane([yes(more)]), no], "", filters), ["yes"], JSON.stringify(filters));
  assert.deepEqual(found(no, "", { pushed: "no" }), [], "nothing to push isn't unpushed");
  assert.deepEqual(found(lane([yes({ commits: [commit({ pushedToOrigin: null })] })]), "", { pushed: "no" }), [], "unknown isn't no");
});

test("filters and search have to agree on one node, and commit filters on one commit", () => {
  const one = lane([node("a", null, { goal: "Login", commits: [commit({ branch: "main" }), commit({ branch: "dev", pushedToOrigin: false })] }), node("b", "a", { goal: "Login", actor: "Codex" })]);
  assert.deepEqual(found(one, "login", { actor: "Codex" }), ["b"]);
  assert.deepEqual(found(one, "login", { actor: "Codex", branch: "dev" }), []);
  assert.deepEqual(found(one, "", { branch: "dev", pushed: "no" }), ["a"]);
  assert.deepEqual(found(one, "", { branch: "main", pushed: "no" }), []);
  assert.deepEqual(Model.activeFilters({ actor: "", goal: "  ", timestamp: { from: "", to: "" } }), []);
});

test("a date range includes all of both days, on the person's clock", () => {
  const at = (...parts) => lane([node("n", null, { timestamp: new Date(...parts).toISOString() })]);
  const days = { timestamp: { from: "2026-05-06", to: "2026-05-07" } };
  for (const [parts, inside] of [[[2026, 4, 5, 23, 59], 0], [[2026, 4, 6, 0, 0], 1], [[2026, 4, 7, 23, 59], 1], [[2026, 4, 8, 0, 0], 0]]) assert.equal(found(at(...parts), "", days).length, inside);
  assert.equal(found(at(2030, 0, 1), "", { timestamp: { from: "2026-05-06" } }).length, 1);
  assert.equal(found(lane([node("n", null, { timestamp: "unknown" })]), "", { timestamp: { from: "2026-05-06" } }).length, 0);
  assert.equal(found(lane([node("n", null, { prs: [pr({ dateCreated: "2026-05-06" })] })]), "", { prCreated: { from: "2026-05-06", to: "2026-05-06" } }).length, 1);
});

test("pickers offer each recorded value once, in order", () => {
  const choices = Model.filterChoices([lane([node("a", null, { repositoriesTouched: ["o/b"], commits: [commit({ repo: "o/a", branch: "v10" }), commit({ repo: "o/b", branch: "v9" })] }), node("b", "a", { actor: "" })])]);
  assert.deepEqual(choices.repository.map(([value]) => value), ["o/a", "o/b"]);
  assert.deepEqual(choices.branch.map(([value]) => value), ["v9", "v10"]);
  assert.deepEqual(choices.actor, [["Claude", "Claude"]]);
  assert.deepEqual(choices.directory, []);
});

test("the way to each match is expanded, and nothing else", () => {
  const one = lane([node("root", null), node("a", "root"), node("a1", "a", { goal: "target" }), node("a2", "a1"), node("b", "root"), node("b1", "b")]);
  const matches = Model.findMatches([one], Model.readQuery("target"));
  assert.deepEqual(names(Model.rowsOf(one, Model.waysTo(matches))), ["0:root", "1:a", "2:a1", "1:b"]);
  assert.equal(Model.waysTo(Model.findMatches([one], Model.readQuery("goal:root"))).size, 0);
});

test("a change for the pending folder has a name that sorts by time and a time Python can read", () => {
  const first = Model.changeFile("done", "a-lane", new Date("2026-03-04T05:06:07.089Z"), 0.5);
  const second = Model.changeFile("reopen", "a-lane", new Date("2026-03-04T05:06:07.090Z"), 0);
  assert.equal(first.file, "20260304T050607.089000-page-80000000.json");
  assert.ok(first.file < second.file);
  assert.match(first.at, /^2026-03-0\dT\d\d:\d\d:07\.089[+-]\d\d:\d\d$/);
  assert.equal(Date.parse(first.at), Date.parse("2026-03-04T05:06:07.089Z"));
  assert.deepEqual(JSON.parse(first.body), { at: first.at, type: "done", swimlaneName: "a-lane" });
});

test("a waiting change shows until the file has it, and never outlives a later save", () => {
  const at = "2026-03-04T05:06:07.000+00:00", saved = Date.parse(at);
  const lane = (name, done, timestamp = "2026-03-01T00:00:00+00:00") => ({ name, done, doneAt: null, root: { timestamp } });
  const change = { name: "a", timestamp: "2026-03-01T00:00:00+00:00", done: true, at };
  const waiting = lane("a", false), renamed = lane("b", false);
  assert.deepEqual(Model.applyWaiting([waiting], [change], saved - 60000), [change]);
  assert.deepEqual([waiting.done, waiting.doneAt], [true, at]);
  assert.deepEqual(Model.applyWaiting([renamed], [change], saved), [change], "found by its first time after a new name");
  assert.deepEqual(Model.applyWaiting([lane("a", true)], [change], saved + 60000), [], "the file has it");
  const reopened = lane("a", false);
  assert.deepEqual(Model.applyWaiting([reopened], [change], saved + 60000), [], "something else was saved later");
  assert.equal(reopened.done, false);
  assert.deepEqual(Model.applyWaiting([], [change], saved), []);
});

test("the swimlanes in a whole page can be read as text", () => {
  const line = JSON.stringify({ swimlaneName: "a", status: "done", nodes: [{ name: "a", timestamp: "2026-03-01T00:00:00+00:00", goal: "x </script>" }] }).replaceAll("<", "\\u003c");
  const page = `<html><script type="application/x-ndjson" id="swimlane-data">\n${line}\n</script><script>1 < 2</script></html>`;
  assert.deepEqual(Model.lanesInPage(page).map(lane => [lane.name, lane.done, lane.root.goal]), [["a", true, "x </script>"]]);
  assert.throws(() => Model.lanesInPage("<html></html>"));
});
