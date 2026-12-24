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

test("text can be read in light and dark mode", { skip }, async () => {
  const page = await browser.newPage(sample);
  const contrasts = () => page.run(() => {
    const style = getComputedStyle(document.documentElement), read = name => style.getPropertyValue("--" + name).trim();
    const light = hex => [1, 3, 5].map(at => parseInt(hex.slice(at, at + 2), 16) / 255).map(part => part <= .04045 ? part / 12.92 : ((part + .055) / 1.055) ** 2.4)
      .reduce((sum, part, i) => sum + part * [.2126, .7152, .0722][i], 0);
    const contrast = (a, b) => { const [low, high] = [light(read(a)), light(read(b))].sort((x, y) => x - y); return (high + .05) / (low + .05); };
    const pairs = [["on-waiting", "waiting"]];
    for (const ink of ["ink", "ink-2"]) for (const back of ["surface", "canvas", "nested", "hover", "selected", "code"]) pairs.push([ink, back]);
    for (const back of ["surface", "canvas", "nested", "hover"]) pairs.push(["ink-3", back]);
    for (const actor of ["person", "claude", "codex", "other"]) pairs.push([actor, "surface"], [actor, "hover"], [actor, "selected"], ["on-actor", actor]);
    return { surface: read("surface"), low: pairs.map(([a, b]) => [a, b, +contrast(a, b).toFixed(2)]).filter(pair => pair[2] < 4.5) };
  });
  const day = await contrasts();
  await page.setDark(true);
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
