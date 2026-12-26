// Opens the dashboard from disk in a real headless Chrome and uses it as a person would.
//   node --test tests/dashboard_browser.test.mjs
// Set CHROME to the browser's path if it isn't found.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { findChrome, openBrowser } from "./browser.mjs";

const repo = fileURLToPath(new URL("..", import.meta.url));
const skip = findChrome() ? false : "Chrome wasn't found";
let browser, folder, sample, large;

function build(name, ...options) {
  const target = join(folder, name), command = [join(repo, "samples", "build_preview.py"), "--output", target, ...options];
  execFileSync(process.env.PYTHON || (process.platform === "win32" ? "python" : "python3"), command);
  return pathToFileURL(target).href;
}
before(async () => {
  if (skip) return;
  folder = mkdtempSync(join(tmpdir(), "swimlane-pages-"));
  sample = build("sample page.html");
  large = build("large.html", "--lanes", "500", "--nodes", "40");
  browser = await openBrowser();
});
after(async () => {
  if (skip) return;
  await browser.close();
  rmSync(folder, { recursive: true, force: true });
});

const goals = page => page.run(() => [...document.querySelectorAll(".row .goal")].map(goal => goal.textContent));
const pane = page => page.run(() => document.getElementById("pane").hidden ? null : document.getElementById("pane").innerText);
const rowOf = async (page, words) => (await goals(page)).findIndex(goal => goal.includes(words));
const focused = page => page.run(() => document.activeElement.querySelector?.(".goal")?.textContent);

test("the starting page is empty and says how swimlanes get there", { skip }, async () => {
  const page = await browser.newPage(pathToFileURL(join(repo, "starter", "swimlanes.html")).href);
  assert.match(await page.run(() => document.getElementById("list").innerText), /No swimlanes yet[\s\S]*Send a prompt in Claude Code or Codex/);
  await page.press("ArrowDown");
  await page.click(".folder", 1);
  assert.match(await page.run(() => document.getElementById("list").innerText), /Nothing archived yet/);
  assert.deepEqual(page.problems, []);
});

test("folders, order and whose turn it is", { skip }, async () => {
  const page = await browser.newPage(sample);
  assert.deepEqual(await page.run(() => [...document.querySelectorAll(".folder")].map(folder => folder.innerText.replace(/\s+/g, " "))), ["Active 8", "Archived 4"]);
  const times = await page.run(() => [...document.querySelectorAll(".row time")].map(time => Date.parse(time.dateTime)));
  assert.deepEqual(times, [...times].sort((a, b) => b - a));
  assert.deepEqual(await page.run(() => [...document.querySelectorAll(".turn")].slice(0, 3).map(turn => turn.textContent)), ["Codex\u2019s turn", "Waiting on you", "Claude\u2019s turn"]);
  await page.click(".folder", 1);
  assert.equal((await goals(page)).length, 4);
  assert.equal(await page.run(() => document.querySelectorAll('[data-act="copy-done"]').length), 0);
  assert.deepEqual(page.requests, [sample]);
  assert.deepEqual(page.problems, []);
});

test("expanding adds condensed children 5 pixels in and moves other rows down", { skip }, async () => {
  const page = await browser.newPage(sample);
  const place = () => page.run(() => [...document.querySelectorAll(".row")].slice(0, 3).map(row => ({
    left: row.querySelector(".twist, .avatar").getBoundingClientRect().left, top: row.getBoundingClientRect().top, goal: row.querySelector(".goal").textContent })));
  const closed = await place();
  await page.click(".twist", 0);
  const open = await place();
  assert.equal(open[1].goal, "Approve the sync plan");
  assert.equal(open[1].left - open[0].left, 5);
  assert.equal(open[2].goal, closed[1].goal);
  assert.ok(open[2].top > closed[1].top);
  await page.click(".twist", 0);
  assert.deepEqual(await place(), closed);
});

test("clicking a row opens a pane with every field, and the x closes it", { skip }, async () => {
  const page = await browser.newPage(sample, { height: 700 });
  const height = () => page.run(() => document.getElementById("list").clientHeight);
  const full = await height(), row = await rowOf(page, "Speed up");
  await page.click(".twist", row);
  await page.click(".twist", row + 1);
  await page.click(".row .goal", row + 2);
  const shown = await pane(page);
  for (const part of ["Load the cart summary after", "Work completed", "Go with 1.", "2 Commits", "On origin", "1 PR", "Merged", "Not yet", "Actor", "Timestamp",
    "Start directory", "Directories touched", "Repositories touched", "Name", "Parent", "Swimlane name", "https://git.example.com/northwind/storefront/pull/214"]) {
    assert.ok(shown.includes(part), part);
  }
  assert.ok(await height() < full);
  assert.ok(await page.run(() => { const list = document.getElementById("list"); return list.scrollHeight > list.clientHeight; }), "the list scrolls by itself");
  assert.ok(await page.run(() => document.documentElement.scrollHeight <= innerHeight), "the page doesn't");
  await page.click(".facts .link");
  assert.match(await pane(page), /^Choose between two ways/);
  assert.equal(await page.run(() => document.querySelector(".text table").rows.length), 3);
  await page.click(".x");
  assert.equal(await pane(page), null);
  assert.equal(await height(), full);
});

test("both copy buttons put the right text on the clipboard", { skip }, async () => {
  const page = await browser.newPage(sample);
  const row = await rowOf(page, "nightly stock count");
  await page.click('.row [data-act="copy-details"]', row);
  const details = await page.clipboard();
  assert.match(details, /^## swimlaneName\n/);
  assert.ok(details.includes("\n``````\n# Warehouse stock count"), "six backticks around a prompt that contains five");
  assert.equal(await page.run(n => document.querySelectorAll('.row [data-act="copy-details"]')[n].innerText.trim(), row), "Copied");
  await page.click('.row [data-act="copy-done"]', row);
  const done = (await page.clipboard()).split("\n");
  assert.match(done[0], /^Mark this swimlane done: 2026-12-22-16-05-27-build-a-nightly-stock-count/);
  assert.equal(await pane(page), null, "copying doesn't open the pane");
  await page.click(".row .goal", row);
  await page.click('.pane [data-act="copy-details"]');
  assert.equal(await page.clipboard(), details);
});

test("Copy Resume Command is on every node whose session can be resumed", { skip }, async () => {
  const page = await browser.newPage(sample), row = await rowOf(page, "nightly stock count");
  const buttons = n => page.run(at => [...document.querySelectorAll(".row")[at].querySelectorAll(".copy .act")].map(button => button.title), n);
  await page.run(n => document.querySelectorAll(".row")[n].querySelector('[data-act="copy-resume"]').setAttribute("id", "resume"), row);
  await page.click("#resume");
  const command = "cd ~/code/warehouse && claude --resume 9ab62b5e-f34a-4854-a8bf-df7ee0102229";
  assert.equal(await page.clipboard(), command);
  assert.equal(await page.run(() => document.getElementById("resume").innerText.trim()), "Copied");
  assert.match(await page.run(() => document.getElementById("live").textContent), /Paste it into a terminal/);
  assert.equal(await pane(page), null, "copying doesn't open the pane");
  await page.click(".row .twist", row);
  assert.deepEqual(await buttons(row + 1), ["Copy Resume Command", "Copy Details"], "a node below the root has it too");
  await page.click(".row .goal", row + 1);
  await page.click('.pane [data-act="copy-resume"]');
  assert.equal(await page.clipboard(), command);
  assert.deepEqual(await buttons(await rowOf(page, "trail")), ["Copy Details"], "not for an agent it doesn't know how to resume");
  assert.deepEqual(page.problems, []);
});

test("copying still works where the browser blocks the clipboard interface", { skip }, async () => {
  const page = await browser.newPage(sample);
  await page.run(() => { navigator.clipboard.writeText = () => Promise.reject(new Error("blocked")); });
  await page.click('.row [data-act="copy-done"]', 0);
  assert.match(await page.clipboard(), /^Mark this swimlane done: 2026-12-24/);
});

test("the keyboard moves, expands, opens and closes", { skip }, async () => {
  const page = await browser.newPage(sample);
  await page.press("ArrowDown");
  assert.match(await focused(page), /Add offline sync/);
  await page.press("ArrowRight");
  assert.equal((await goals(page)).length, 9);
  await page.press("ArrowRight");
  assert.equal(await focused(page), "Approve the sync plan");
  await page.press("Enter");
  assert.match(await pane(page), /^Approve the sync plan/);
  await page.press("ArrowDown");
  assert.match(await pane(page), /^Speed up/, "the pane follows");
  await page.press("ArrowUp");
  await page.press("Escape");
  assert.equal(await pane(page), null);
  assert.equal(await focused(page), "Approve the sync plan");
  await page.press("ArrowLeft");
  await page.press("ArrowLeft");
  assert.equal((await goals(page)).length, 8);
  await page.press("End");
  assert.match(await focused(page), /Japanese/);
  await page.press("Home");
  await page.press("Tab");
  await page.press("Enter");
  assert.match(await page.clipboard(), /^Mark this swimlane done: 2026-12-24/, "Tab reaches the row's own buttons");
});

test("stored text is shown as text and nothing in it runs", { skip }, async () => {
  const page = await browser.newPage(sample);
  const row = await rowOf(page, "guestbook");
  assert.ok((await goals(page))[row].includes("<b>HTML</b>"));
  await page.click(".row .goal", row);
  const shown = await pane(page);
  assert.ok(shown.includes('<script>document.title = "HACKED"</script>') && shown.includes("(javascript:document.title='HACKED')"));
  const found = await page.run(() => ({
    title: document.title, unsafe: document.querySelectorAll("#pane :is(script, img, iframe, h1)").length,
    links: [...document.querySelectorAll("#pane a")].map(link => link.href) }));
  assert.ok(!found.title.includes("HACKED"));
  assert.equal(found.unsafe, 0);
  assert.deepEqual(found.links, ["https://docs.example.com/style"]);
  await page.click(".field-top .act");
  assert.ok((await pane(page)).includes("[our style guide](https://docs.example.com/style)"));
  assert.deepEqual(page.problems, []);
});

test("Copy Details stays on screen 40 levels deep, at every width", { skip }, async () => {
  const page = await browser.newPage(sample);
  await page.click(".twist", await rowOf(page, "recipe importer"), true);
  assert.equal((await goals(page)).length, 47, "shift-click opens everything beneath");
  assert.equal(await page.run(() => Math.max(...[...document.querySelectorAll(".row")].map(row => +row.getAttribute("aria-level")))), 40);
  for (const width of [1600, 1280, 1000, 900, 700, 520, 360]) {
    await page.resize(width, 700);
    const bad = await page.run(() => [...document.querySelectorAll(".row")].filter(row => {
      row.scrollIntoView();
      const button = row.querySelector('[data-act="copy-details"]').getBoundingClientRect(), goal = row.querySelector(".goal").getBoundingClientRect();
      return button.width < 28 || button.right > innerWidth - 8 || button.left < goal.left || goal.width < 60;
    }).length);
    assert.equal(bad, 0, `at ${width} pixels`);
    assert.ok(await page.run(() => document.documentElement.scrollWidth <= innerWidth), `no sideways scrolling at ${width} pixels`);
  }
});

const theme = page => page.run(() => ({
  selected: [...document.querySelectorAll('#themes [aria-pressed="true"]')].map(button => button.value),
  scheme: getComputedStyle(document.documentElement).colorScheme,
}));

test("the theme defaults to light, follows the system on request and survives reopening this file", { skip }, async () => {
  const url = build("theme.html");
  const page = await browser.newPage(url, { dark: true });
  assert.deepEqual(await theme(page), { selected: ["light"], scheme: "light" });
  await page.click(".twist");
  await page.click(".row .goal", 1);
  const reading = await pane(page), before = await goals(page);
  await page.click('#themes [value="system"]');
  assert.deepEqual(await theme(page), { selected: ["system"], scheme: "dark" });
  await page.setDark(false);
  await page.run(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(null)))));
  assert.deepEqual(await theme(page), { selected: ["system"], scheme: "light" });
  await page.press("Tab", true);
  await page.press("Enter");
  assert.deepEqual(await theme(page), { selected: ["dark"], scheme: "dark" });
  assert.deepEqual(await goals(page), before);
  assert.equal(await pane(page), reading);
  const reopened = await browser.newPage(url);
  assert.deepEqual(await theme(reopened), { selected: ["dark"], scheme: "dark" });
  await reopened.click('#themes [value="light"]');
  assert.deepEqual(await theme(reopened), { selected: ["light"], scheme: "light" });
  assert.deepEqual([...page.problems, ...reopened.problems], []);
});

test("text can be read in light and dark mode", { skip }, async () => {
  const page = await browser.newPage(build("contrast.html"));
  const contrasts = () => page.run(() => {
    const style = getComputedStyle(document.documentElement), read = name => style.getPropertyValue("--" + name).trim();
    const light = hex => [1, 3, 5].map(at => parseInt(hex.slice(at, at + 2), 16) / 255).map(part => part <= .04045 ? part / 12.92 : ((part + .055) / 1.055) ** 2.4)
      .reduce((sum, part, i) => sum + part * [.2126, .7152, .0722][i], 0);
    const contrast = (a, b) => { const [low, high] = [light(read(a)), light(read(b))].sort((x, y) => x - y); return (high + .05) / (low + .05); };
    const pairs = [["on-waiting", "waiting"]];
    for (const ink of ["ink", "ink-2", "ink-3", "accent"]) {
      for (const back of ["surface", "canvas", "nested", "hover", "selected", "code", "match"]) pairs.push([ink, back]);
    }
    for (const actor of ["person", "claude", "codex", "other"]) {
      pairs.push([actor, "surface"], [actor, "nested"], [actor, actor + "-bg"]);
    }
    pairs.push(["ink", "match-word"], ["on-primary", "primary"]);
    const low = pairs.map(([a, b]) => [a, b, contrast(a, b)]).filter(([, , ratio]) => !Number.isFinite(ratio) || ratio < 4.5);
    return { surface: read("surface"), low };
  });
  const day = await contrasts();
  await page.click('#themes [value="dark"]');
  const night = await contrasts();
  assert.notEqual(day.surface, night.surface);
  assert.deepEqual([day.low, night.low], [[], []]);
});

test("500 swimlanes of 40 nodes open quickly and render only what is expanded", { skip }, async () => {
  const page = await browser.newPage(large);
  const { ready, rows } = await page.run(() => ({ ready: performance.getEntriesByType("navigation")[0].loadEventEnd, rows: document.querySelectorAll(".row").length }));
  assert.equal(rows, 400);
  assert.ok(ready < (process.env.CI ? 6000 : 2000), `ready after ${Math.round(ready)} ms`);
  await page.click(".twist", 0);
  assert.equal((await goals(page)).length, 401);
});

/* ---------- search, filters and sorting ---------- */

/** Replace what is in the search box, and wait until the list has caught up. */
async function search(page, words) {
  await page.run(() => { const box = document.getElementById("query"); box.focus(); box.select(); });
  if (words) await page.type(words);
  else await page.press("Escape");
  await page.press("Enter");
}
const setFilter = (page, id, value, end = "") => page.run((id, value, end) => {
  const input = document.querySelector(`[data-filter="${id}"]` + (end && `[data-end="${end}"]`));
  input.value = value;
  if (input.value !== value) throw new Error(`${id} doesn't offer ${value}`);
  input.dispatchEvent(new Event(input.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  return new Promise(done => setTimeout(done, 200));
}, id, value, end);
const foundGoals = page => page.run(() => [...document.querySelectorAll(".row.found .goal")].map(goal => goal.textContent));
const listText = page => page.run(() => document.getElementById("list").innerText);
const chips = page => page.run(() => [...document.querySelectorAll(".chip")].map(chip => chip.textContent));

test("the sort button turns the list around", { skip }, async () => {
  const page = await browser.newPage(sample);
  const newest = await goals(page);
  await page.click("#sort");
  assert.deepEqual(await goals(page), [...newest].reverse());
  assert.equal(await page.run(() => document.getElementById("order").textContent), "Oldest first");
  await page.click("#sort");
  assert.deepEqual(await goals(page), newest);
});

test("search expands the way to each match, marks it, and puts everything back", { skip }, async () => {
  const page = await browser.newPage(sample);
  await page.click(".twist", 0);
  const before = await goals(page);
  await page.run(() => document.activeElement.blur());
  await page.type("/");
  await page.type("goal:check slow connection");
  await page.run(() => new Promise(done => setTimeout(done, 300)));
  assert.deepEqual(await foundGoals(page), ["Check the page on a slow connection"], "without pressing Enter");
  const shown = await goals(page);
  assert.equal(shown[0], "Speed up the storefront checkout page");
  assert.ok(!shown.includes("Approve the sync plan"));
  assert.deepEqual(await page.run(() => [...document.querySelectorAll("#list mark")].map(mark => mark.textContent)), ["Check", "slow", "connection"]);
  assert.match(await page.run(() => document.getElementById("summary").textContent), /^1 of 8 swimlanes$/);
  await page.press("ArrowDown");
  assert.equal(await focused(page), "Speed up the storefront checkout page", "the down arrow moves into the list");
  await page.click("#clear-query");
  assert.deepEqual(await goals(page), before);
  assert.equal(await page.run(() => document.querySelectorAll("mark:not(#match-key mark), .found").length), 0);
  assert.deepEqual(page.problems, []);
});

test("plain text finds words in a prompt and marks them in the reading pane", { skip }, async () => {
  const page = await browser.newPage(sample);
  await search(page, "creep");
  assert.deepEqual(await foundGoals(page), ["Load the cart summary after the page is drawn"]);
  await page.click(".row.found .goal");
  assert.deepEqual(await page.run(() => [...document.querySelectorAll("#pane mark")].map(mark => mark.textContent)), ["creep"]);
  await search(page, "");
  assert.match(await pane(page), /^Load the cart summary/, "what you are reading stays open");
  assert.equal(await page.run(() => document.querySelectorAll("#pane mark").length), 0);
});

test("search applies to the open folder and is kept when you change folders", { skip }, async () => {
  const page = await browser.newPage(sample);
  const active = await goals(page);
  await search(page, "e");
  assert.ok((await foundGoals(page)).length);
  await page.click(".folder", 1);
  assert.match(await page.run(() => document.getElementById("summary").textContent), /of 4 swimlanes$/);
  await page.click(".folder", 0);
  await search(page, "");
  assert.deepEqual(await goals(page), active);
});

test("nothing found says so and offers a way back", { skip }, async () => {
  const page = await browser.newPage(sample);
  const before = await goals(page);
  await page.click("#filter");
  await setFilter(page, "actor", "Codex");
  await page.press("Escape");
  await search(page, "zebra");
  assert.match(await listText(page), /No matches in Active[\s\S]*\u201czebra\u201d with 1 filter[\s\S]*Clear the search and filters/);
  assert.ok(await page.run(() => {
    const button = document.querySelector(".empty button");
    return button.clientWidth >= button.scrollWidth;
  }), "the full label fits the button");
  await page.click(".empty button");
  assert.deepEqual(await goals(page), before);
  assert.deepEqual(await chips(page), []);
  assert.equal(await page.run(() => document.querySelector('[data-filter="actor"]').value), "");
});

test("filters show as chips, work together with search, and can be removed one at a time", { skip }, async () => {
  const page = await browser.newPage(sample);
  const before = await goals(page);
  assert.equal(await page.run(() => document.getElementById("filters").hidden), true);
  await page.click("#filter");
  assert.equal(await page.run(() => document.activeElement.dataset.filter), "actor");
  await setFilter(page, "actor", "Claude");
  await setFilter(page, "repository", "northwind/storefront");
  await setFilter(page, "merged", "no");
  await setFilter(page, "timestamp", "2026-12-20", "from");
  assert.deepEqual((await chips(page)).slice(0, 1).concat((await chips(page)).slice(2)), ["Actor: Claude", "Repository: northwind/storefront", "PR merged: Not yet"]);
  assert.match((await chips(page))[1], /^Date: from /);
  assert.deepEqual(await foundGoals(page), ["Load the cart summary after the page is drawn"]);
  await page.press("Escape");
  assert.equal(await page.run(() => document.getElementById("filters").hidden), true);
  await search(page, "zebra");
  assert.deepEqual(await foundGoals(page), []);
  await search(page, "cart");
  assert.equal((await foundGoals(page)).length, 1);
  await search(page, "");
  for (let left = 4; left; left--) {
    assert.equal((await chips(page)).length, left);
    await page.click(".chip", 0);
  }
  assert.deepEqual(await goals(page), before);
  assert.deepEqual(page.problems, []);
});

test("the tools fit at every width, with the filter panel open", { skip }, async () => {
  const page = await browser.newPage(sample);
  await page.click("#filter");
  await setFilter(page, "directory", await page.run(() => document.querySelector('[data-filter="directory"]').options[1].value));
  for (const width of [1600, 1280, 1000, 900, 700, 520, 360]) {
    await page.resize(width, 700);
    const outside = await page.run(() => [...document.querySelectorAll("#themes button, #query, #filter, #sort, #filters, .chip, #filters input, #filters select")].filter(item => {
      const box = item.getBoundingClientRect();
      return box.width < 20 || box.left < 0 || box.right > innerWidth;
    }).map(item => item.id || item.dataset.filter || item.className));
    assert.deepEqual(outside, [], `at ${width} pixels`);
    assert.ok(await page.run(() => document.getElementById("query").offsetWidth >= 110 && document.getElementById("filters").getBoundingClientRect().bottom <= innerHeight), `at ${width} pixels`);
    assert.ok(await page.run(() => document.documentElement.scrollWidth <= innerWidth), `no sideways scrolling at ${width} pixels`);
  }
});

test("typing stays smooth with 500 swimlanes of 40 nodes", { skip }, async () => {
  const page = await browser.newPage(large);
  await page.run(() => {
    window.tasks = [];
    new PerformanceObserver(seen => tasks.push(...seen.getEntries().map(task => Math.round(task.duration)))).observe({ type: "longtask" });
    document.getElementById("query").focus();
  });
  await page.type("point list 7", 150); // slower than the wait for a pause, so every letter searches
  await page.run(() => new Promise(done => setTimeout(done, 600)));
  const { tasks, summary, rows } = await page.run(() => ({ tasks, summary: document.getElementById("summary").textContent, rows: document.querySelectorAll(".row").length }));
  console.log(`# the longest pauses while typing, in ms: ${tasks.sort((a, b) => b - a).slice(0, 5).join(", ") || "none over 50"}`);
  assert.match(summary, /of 400 swimlanes/);
  assert.ok(rows <= 500, `${rows} rows drawn`);
  assert.ok(Math.max(0, ...tasks) < (process.env.CI ? 600 : 200), `the page paused for ${Math.max(...tasks)} ms`);

  await search(page, "point");
  await page.run(() => document.activeElement.blur());
  await page.press("End");
  assert.match(await focused(page), /step 40 of/, "every match can be reached");
  await search(page, "list");
  assert.ok((await goals(page)).length <= 500, "the next search starts from the top again");
  await search(page, "");
  assert.equal((await goals(page)).length, 400);
  assert.deepEqual(page.problems, []);
});
