// Uses the live page in a real headless Chrome while swimlanes.py changes its data: reloading, keeping
// your place, and an exported copy.
//   node --test tests/live_page.test.mjs
// Set CHROME to the browser's path if it isn't found. Everything happens in temporary folders.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, beforeEach, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { findChrome, openBrowser } from "./browser.mjs";

const repo = fileURLToPath(new URL("..", import.meta.url));
const skip = findChrome() ? false : "Chrome wasn't found";
const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
let browser, folder, home, live, number = 0;

const run = (script, ...options) => execFileSync(python, [join(repo, script), ...options],
  { env: { ...process.env, SWIMLANES_HOME: home }, stdio: ["ignore", "pipe", "pipe"], encoding: "utf8" });
const swimlanes = (...options) => run("swimlanes.py", ...options);
const prompt = (session, text) => swimlanes("prompt", "--agent", "Claude", "--session", session, "--text", text);

before(async () => {
  if (skip) return;
  folder = mkdtempSync(join(tmpdir(), "swimlane-live-"));
  browser = await openBrowser();
});
after(async () => {
  if (skip) return;
  await browser.close();
  rmSync(folder, { recursive: true, force: true });
});
beforeEach(() => {
  if (skip) return;
  home = join(folder, `home ${number += 1}`);
  mkdirSync(home);
  live = join(home, "swimlanes.html");
  run(join("samples", "build_preview.py"), "--output", live);
});

const open = (options, file = live) => browser.newPage(pathToFileURL(file).href, options);
const later = ms => new Promise(done => setTimeout(done, ms));
const goals = page => page.run(() => [...document.querySelectorAll(".row .goal")].map(goal => goal.textContent));
const rowOf = async (page, words) => (await goals(page)).findIndex(goal => goal.includes(words));
const expand = async (page, words, all = false) => page.click(`.row:nth-child(${await rowOf(page, words) + 1}) .twist`, 0, all);
const heading = page => page.run(() => document.querySelector("#pane h2")?.textContent);

const mark = page => page.run(() => { window.sameLoad = true; });
async function wasReloaded(page, wait = 10000) {
  for (const end = Date.now() + wait; Date.now() < end; await later(50)) {
    try { if (await page.run(() => !window.sameLoad && document.readyState === "complete")) { await later(100); return true; } } catch { /* between two pages */ }
  }
  return false;
}
async function clickRefresh(page) {
  await mark(page);
  await page.click("#refresh");
  assert.ok(await wasReloaded(page), "the Refresh button reloads");
}
/** Let the page think this many seconds have passed since it was loaded. */
const age = (page, seconds) => page.run(ms => { const real = Date.now.bind(Date); Date.now = () => real() + ms; }, seconds * 1000);
const comeBack = page => page.run(() => { window.dispatchEvent(new Event("focus")); });

/** What a person would notice if it changed. */
const place = page => page.run(() => {
  const list = document.getElementById("list"), top = list.getBoundingClientRect().top;
  const first = [...list.children].find(row => row.getBoundingClientRect().bottom > top + 1);
  return {
    folder: document.querySelector(".folder[aria-current]").dataset.folder, order: document.getElementById("order").textContent,
    query: document.getElementById("query").value, chips: [...document.querySelectorAll(".chip")].map(chip => chip.textContent),
    open: [...document.querySelectorAll('.row[aria-expanded="true"] .goal')].map(goal => goal.textContent),
    reading: document.querySelector("#pane h2")?.textContent, plain: Boolean(document.querySelector("#pane pre.plain")),
    selected: document.querySelector('.row[aria-selected="true"] .goal')?.textContent, tab: document.querySelector('.row[tabindex="0"] .goal')?.textContent,
    first: first?.querySelector(".goal")?.textContent, offset: first && Math.round(first.getBoundingClientRect().top - top),
    paneTop: Math.round(document.querySelector(".fields")?.scrollTop ?? -1), paneSize: Math.round(document.getElementById("pane").offsetHeight),
  };
});

test("coming back to the tab after 30 seconds loads what is new and keeps your place", { skip }, async () => {
  const page = await open({ height: 620 }), other = await open();
  await page.send("Page.bringToFront");
  await page.click("#sort");
  await expand(page, "recipe importer", true);
  await expand(page, "Speed up");
  await page.click(".row .goal", await rowOf(page, "Choose between two ways"));
  await page.click(".field-top .act");
  await page.run(() => { document.getElementById("split").focus(); });
  await page.press("ArrowUp");
  await page.run(() => { document.getElementById("list").scrollTop = 1003; document.querySelector(".fields").scrollTop = 77; });
  const before = await place(page);
  assert.ok(before.open.length > 30 && before.offset < 0 && before.paneTop === 77 && before.plain, JSON.stringify(before));

  prompt("new", "A brand new swimlane");
  await mark(page);
  await other.send("Page.bringToFront");
  assert.equal(await page.run(() => document.visibilityState), "hidden");
  await page.send("Page.bringToFront");
  assert.equal(await wasReloaded(page, 1000), false, "the page is too new to reload");
  await other.send("Page.bringToFront");
  await age(page, 31);
  assert.equal(await wasReloaded(page, 700), false, "nobody is looking at it");
  await page.send("Page.bringToFront");
  assert.ok(await wasReloaded(page));
  assert.deepEqual(await place(page), before);
  assert.ok((await goals(page)).includes("A brand new swimlane"));
  assert.deepEqual([page.problems, other.problems], [[], []]);
});

test("a new swimlane above doesn't push the list down, and shows when you are at the top", { skip }, async () => {
  const page = await open({ height: 330 });
  await page.run(() => { document.getElementById("list").scrollTop = 100; });
  const before = await place(page);
  prompt("one", "The first new one");
  await clickRefresh(page);
  assert.deepEqual(await place(page), before);
  await page.run(() => { document.getElementById("list").scrollTop = 0; });
  prompt("two", "The second new one");
  await clickRefresh(page);
  assert.equal((await place(page)).first, "The second new one");
});

test("search, filters and what was opened by hand while searching are kept", { skip }, async () => {
  const page = await open();
  await page.click(".twist", 0);
  const unsearched = await place(page);
  await page.click("#filter");
  await page.run(() => { const pick = document.querySelector('[data-filter="actor"]'); pick.value = "Claude"; pick.dispatchEvent(new Event("change", { bubbles: true })); });
  await page.press("Escape");
  await page.click("#query");
  await page.type("page");
  await page.press("Enter");
  await expand(page, "Speed up"); // folds away a match
  const before = await place(page), found = await goals(page);
  assert.deepEqual([before.query, before.chips], ["page", ["Actor: Claude"]]);
  await clickRefresh(page);
  assert.deepEqual(await place(page), before);
  assert.deepEqual(await goals(page), found);
  assert.ok(await page.run(() => document.querySelectorAll("#list mark").length) > 0);
  await page.click("#filter");
  assert.equal(await page.run(() => document.querySelector('[data-filter="actor"]').value), "Claude", "the panel shows the filter");
  await clickRefresh(page);
  assert.equal(await page.run(() => document.getElementById("filters").hidden), true, "clicking outside closed it");
  await page.click("#clear-query");
  await page.click(".chip");
  assert.deepEqual(await place(page), { ...unsearched, tab: (await place(page)).tab }, "clearing the search still puts back what was open before it");
  assert.deepEqual(page.problems, []);
});

test("nodes that were renamed, moved or archived in the meantime are found again", { skip }, async () => {
  prompt("s1", "please look at why the login page fails");
  swimlanes("handoff", "--session", "s1", "--text", "It was the token check. Shall I fix it?");
  prompt("s1", "yes and also draw a new logo for the shop");
  const page = await open();
  await page.click(".twist", 0, true);
  await page.click(".row .goal", 2);
  assert.equal(await heading(page), "yes and also draw a new logo for the shop");

  swimlanes("update", "--session", "s1", "--goal", "Draw a new logo");
  await clickRefresh(page);
  assert.equal(await heading(page), "Draw a new logo", "renamed");
  assert.equal((await place(page)).selected, "Draw a new logo");
  assert.equal((await place(page)).open.length, 2);

  swimlanes("new-lane", "--session", "s1");
  await clickRefresh(page);
  assert.equal(await heading(page), "Draw a new logo", "moved");
  assert.equal((await goals(page))[0], "Draw a new logo");
  assert.deepEqual((await place(page)).open, ["please look at why the login page fails"], "the swimlane it left is still expanded");

  prompt("s2", "a root whose goal is set later");
  await clickRefresh(page);
  await page.click(".row .goal", 0);
  swimlanes("handoff", "--session", "s2", "--text", "Done");
  swimlanes("update", "--session", "s2", "--goal", "Tidy the shelves");
  await clickRefresh(page);
  assert.equal(await heading(page), "Tidy the shelves", "the swimlane itself was renamed");

  const { swimlaneName } = JSON.parse(swimlanes("show", "--session", "s2", "--json"));
  await page.click(".twist", 0);
  await page.click(".row .goal", 1);
  swimlanes("done", swimlaneName);
  await clickRefresh(page);
  assert.equal((await place(page)).folder, "active");
  assert.equal(await heading(page), "Done", "what you are reading stays open");
  assert.equal(await rowOf(page, "Tidy the shelves"), -1);
  await page.click(".facts .link");
  assert.equal(await heading(page), "Tidy the shelves", "its links still work");
  await page.click(".x");
  assert.equal(await heading(page), undefined);
  assert.deepEqual(page.problems, []);
});

test("it doesn't reload while you are typing or have text selected, and catches up afterwards", { skip }, async () => {
  const page = await open();
  await page.click("#query");
  await age(page, 31);
  await mark(page);
  await comeBack(page);
  await page.type("che", 100);
  assert.equal(await wasReloaded(page, 1200), false, "typing, then a pause");
  await page.press("ArrowDown"); // into the list
  assert.ok(await wasReloaded(page), "finished typing");
  assert.equal((await place(page)).query, "che");
  assert.ok(await page.run(() => document.activeElement.matches(".row")), "the keyboard is still in the list");

  await page.click("#clear-query");
  await page.click(".row .goal", 0);
  await page.run(() => getSelection().selectAllChildren(document.querySelector("#pane .text")));
  await age(page, 31);
  await mark(page);
  await comeBack(page);
  assert.equal(await wasReloaded(page, 1000), false, "text is selected");
  await page.click(".row .goal", 1);
  assert.ok(await wasReloaded(page), "nothing is selected any more");
  assert.equal(await heading(page), (await goals(page))[1], "the click that ended the selection counted");

  // Words left in the search box from before don't hold it up, and the cursor stays where it was.
  await page.click("#query");
  await page.type("page");
  await page.press("ArrowLeft");
  await page.press("ArrowLeft");
  await age(page, 31);
  await mark(page);
  await comeBack(page);
  assert.ok(await wasReloaded(page));
  await page.type("X");
  assert.equal((await place(page)).query, "paXge");
  assert.deepEqual(page.problems, []);
});

test("the arrow keys carry on from the same row after a click and a reload", { skip }, async () => {
  const page = await open();
  await page.click(".row .goal", 2);
  await age(page, 31);
  await mark(page);
  await comeBack(page);
  assert.ok(await wasReloaded(page));
  await page.press("ArrowDown");
  assert.equal(await heading(page), (await goals(page))[3]);
});

test("it says when the data was loaded, at every width", { skip }, async () => {
  const page = await open();
  assert.match(await page.run(() => document.getElementById("loaded").textContent), /^Loaded \d+[:.]\d\d/);
  for (const width of [1600, 1280, 1100, 1010, 900, 700, 520, 360]) {
    await page.resize(width, 700);
    assert.ok(await page.run(() => ["#time", "#refresh", "#query"].every(name => {
      const box = document.querySelector(name).getBoundingClientRect();
      return box.width >= 30 && box.left >= 0 && box.right <= innerWidth;
    }) && document.querySelector(".bar").scrollWidth <= document.querySelector(".bar").clientWidth), `at ${width} pixels`);
  }
});

test("the theme can be changed even when reading and saving preferences are blocked", { skip }, async () => {
  const page = await open({ width: 360, dark: true });
  await page.send("Page.addScriptToEvaluateOnNewDocument", { source: 'Object.defineProperty(window, "localStorage", { get() { throw new DOMException("refused", "SecurityError"); } });' });
  await clickRefresh(page);
  const scheme = () => page.run(() => getComputedStyle(document.documentElement).colorScheme);
  assert.equal(await scheme(), "light");
  await page.click('#themes [value="dark"]');
  assert.equal(await scheme(), "dark");
  assert.equal((await goals(page)).length, 8);
  assert.deepEqual(page.problems, []);
});

test("your place is kept even where the browser refuses storage", { skip }, async () => {
  const page = await open();
  await page.send("Page.addScriptToEvaluateOnNewDocument", { source: 'Object.defineProperty(window, "sessionStorage", { get() { throw new DOMException("refused", "SecurityError"); } });' });
  await mark(page);
  await page.send("Page.reload");
  assert.ok(await wasReloaded(page));
  await page.click(".folder", 1);
  await page.click(".row .goal", 1);
  const before = await place(page);
  await clickRefresh(page);
  assert.deepEqual(await place(page), before);
  assert.deepEqual(page.problems, []);
});

test("a saved place that makes no sense is ignored", { skip }, async () => {
  const page = await open(), fresh = await place(page);
  for (const saved of ["{", "[]", "7", '{"expanded":5,"folder":"x","filters":7}', '{"seen":[1],"current":{},"open":["a"],"query":{}}', '{"filters":{"pushed":"maybe"},"filtering":true}']) {
    // The page saves its place as it goes away, so put the bad one in after that.
    await page.run(saved => { window.addEventListener("pagehide", () => { for (const key of Object.keys(sessionStorage)) sessionStorage[key] = saved; }); }, saved);
    await clickRefresh(page);
    assert.equal((await goals(page)).length, 8, saved);
  }
  await page.run(() => { window.addEventListener("pagehide", () => sessionStorage.clear()); });
  await clickRefresh(page);
  assert.deepEqual(await place(page), fresh);
  assert.deepEqual(page.problems, []);
});

test("an exported copy opens with nothing beside it and shares nothing with the live page", { skip }, async () => {
  prompt("s1", "Only in this history");
  const page = await open(), away = join(folder, "another computer");
  const fresh = await place(page);
  await page.click('#themes [value="dark"]');
  await clickRefresh(page);
  assert.equal(await page.run(() => getComputedStyle(document.documentElement).colorScheme), "dark");
  await page.click(".twist", 0);
  mkdirSync(away, { recursive: true });
  swimlanes("export", join(folder, "sent.html"));
  copyFileSync(join(folder, "sent.html"), join(away, "from a friend.html"));
  assert.deepEqual(readdirSync(away), ["from a friend.html"]);
  const copy = await open({}, join(away, "from a friend.html"));
  assert.equal(await copy.run(() => getComputedStyle(document.documentElement).colorScheme), "light");
  assert.deepEqual(await place(copy), fresh);
  await copy.click(".row .goal", 0);
  assert.equal(await heading(copy), "Only in this history");
  await clickRefresh(copy);
  assert.equal(await heading(copy), "Only in this history");
  assert.deepEqual(new Set(copy.requests), new Set([pathToFileURL(join(away, "from a friend.html")).href]));
  assert.deepEqual(copy.problems, []);

  // The same tab, on the live page's address: the copy's place isn't used there.
  await mark(copy);
  await copy.send("Page.navigate", { url: pathToFileURL(live).href });
  assert.ok(await wasReloaded(copy));
  assert.equal(await heading(copy), undefined);
});

test("a large history reloads in under two seconds with your place kept", { skip }, async () => {
  run(join("samples", "build_preview.py"), "--lanes", "500", "--nodes", "40", "--output", live);
  const page = await open();
  for (const lane of [300, 200, 100]) await page.click(".twist", lane, true);
  await page.click(".row .goal", 330);
  const before = await place(page);
  prompt("new", "Something new");
  await clickRefresh(page);
  assert.deepEqual(await place(page), before);
  const ready = await page.run(() => performance.getEntriesByType("navigation")[0].loadEventEnd);
  console.log(`# ready ${Math.round(ready)} ms after a reload`);
  assert.ok(ready < (process.env.CI ? 6000 : 2000), `ready after ${Math.round(ready)} ms`);
});

/** Headless Chrome can't show its folder window, so this stands in for it. It keeps what the page writes. */
const lendFolder = (page, name = "agent-swimlanes") => page.run((label, html) => {
  window.written = [];
  window.picked = 0;
  const pending = { getFileHandle: async file => ({ createWritable: async () => {
    let body = "";
    return { write: async part => { body += part; }, close: async () => { window.written.push({ file, body }); } };
  } }) };
  window.showDirectoryPicker = async () => {
    window.picked += 1;
    return {
      name: label, queryPermission: async () => window.refuse ? "prompt" : "granted", requestPermission: async () => "denied",
      getFileHandle: async () => ({ getFile: async () => ({ text: async () => html }) }),
      getDirectoryHandle: async (folder, options) => { if (folder !== "pending" || !options.create) throw new Error(folder); return pending; },
    };
  };
}, name, readFileSync(live, "utf8"));
const toast = page => page.run(() => document.getElementById("toast").textContent);
async function says(page, words) {
  for (let tries = 0; tries < 100 && !words.test(await toast(page)); tries += 1) await later(50);
  assert.match(await toast(page), words);
}
/** The page looks for a remembered folder before it asks for one. */
async function asks(page) {
  for (let tries = 0; tries < 100 && !await page.run(() => document.getElementById("choose").open); tries += 1) await later(50);
  assert.ok(await page.run(() => document.getElementById("choose").open), "it asks for the folder");
}
/** Put what the page wrote into the real pending folder, as the browser would. */
async function deliver(page) {
  mkdirSync(join(home, "pending"), { recursive: true });
  for (const { file, body } of await page.run(() => window.written)) writeFileSync(join(home, "pending", file), body);
}
const counts = page => page.run(() => [...document.querySelectorAll(".folder .count")].map(item => Number(item.textContent)));

test("Mark Done and Reopen leave changes that the next writer applies", { skip }, async () => {
  const page = await open();
  const words = "nightly stock count", [active, archived] = await counts(page);
  await lendFolder(page);
  await page.click('.row [data-act="mark"]', await rowOf(page, words));
  await asks(page);
  assert.ok(await page.run(home => document.querySelector("#choose code").textContent.endsWith(home), home.split(/[\\/]/).pop()), "it names its own folder");
  await page.click(".main-act");
  await says(page, /Marked done/);
  assert.deepEqual(await counts(page), [active - 1, archived + 1]);
  assert.equal(await rowOf(page, words), -1);
  await deliver(page);

  // Nothing has been saved since, so the file still says active. The page remembers.
  await clickRefresh(page);
  assert.deepEqual(await counts(page), [active - 1, archived + 1]);
  assert.match(swimlanes("list", "--done"), /build-a-nightly-stock-count/, "agents see it at once");

  prompt("another-session", "Something new");
  assert.deepEqual(readdirSync(join(home, "pending")), []);
  await clickRefresh(page);
  assert.deepEqual(await counts(page), [active, archived + 1]);

  await lendFolder(page);
  await page.click(".folder", 1);
  await page.click(".row .goal", await rowOf(page, words));
  await page.click('.pane [data-act="mark"]');
  await asks(page);
  await page.click(".main-act");
  await says(page, /Reopened/);
  assert.equal(await heading(page), undefined, "it left this folder, so the pane closes");
  await deliver(page);
  prompt("another-session", "And more");
  await clickRefresh(page);
  assert.deepEqual(await counts(page), [active + 1, archived]);
  assert.doesNotMatch(swimlanes("list", "--done"), /build-a-nightly-stock-count/);
  assert.deepEqual(page.problems, []);
});

test("marking asks for the folder once, and changes nothing without it", { skip }, async () => {
  const page = await open(), before = await counts(page);
  await lendFolder(page);
  const first = '.row [data-act="mark"]';
  await page.click(first);
  await asks(page);
  await page.press("Escape");
  assert.equal(await page.run(() => document.getElementById("choose").open), false);
  assert.deepEqual(await counts(page), before);

  await page.run(() => { window.refuse = true; });
  await page.click(first);
  await asks(page);
  await page.click(".main-act");
  await says(page, /wasn.t allowed/);
  assert.deepEqual(await counts(page), before);
  assert.deepEqual(await page.run(() => window.written), []);

  // Coming back from the browser's own window doesn't reload the page in the middle of a change.
  await page.run(() => { window.refuse = false; });
  await page.click(first);
  await asks(page);
  await age(page, 60);
  await mark(page);
  await comeBack(page);
  assert.equal(await wasReloaded(page, 900), false);
  await page.press("Escape");
  assert.ok(await wasReloaded(page), "it catches up afterwards");

  await lendFolder(page);
  await page.click(first);
  await asks(page);
  await page.click(".main-act");
  await says(page, /Marked done/);
  await page.click(first);
  await says(page, /Marked done/);
  for (let tries = 0; tries < 100 && await page.run(() => window.written.length) < 2; tries += 1) await later(50);
  assert.equal(await page.run(() => window.picked), 1);
  assert.deepEqual(await counts(page), [before[0] - 2, before[1] + 2]);
  assert.deepEqual(page.problems, []);
});

test("a folder that isn't the tracker's is refused", { skip }, async () => {
  const page = await open();
  await lendFolder(page, "Downloads");
  await page.run(() => {
    const real = window.showDirectoryPicker;
    window.showDirectoryPicker = async () => ({ ...await real(), getFileHandle: async () => { throw new Error("no such file"); } });
  });
  await page.click('.row [data-act="mark"]');
  await asks(page);
  await page.click(".main-act");
  for (let tries = 0; tries < 100 && !await page.run(() => document.querySelector("#choose .wrong")); tries += 1) await later(50);
  assert.match(await page.run(() => document.querySelector("#choose .wrong").textContent), /Downloads.+isn.t the swimlanes folder/);
  assert.deepEqual(await page.run(() => window.written), []);
});

test("a copy, and a browser that can't write to folders, have no button that marks a swimlane done", { skip }, async () => {
  const buttons = page => page.run(() => [...document.querySelectorAll(".row:first-child .act")].map(button => button.title));
  assert.deepEqual(await buttons(await open()), ["Mark Done", "Copy Resume Command", "Copy Details"]);
  const copy = join(home, "copy.html");
  copyFileSync(live, copy);
  assert.deepEqual(await buttons(await open({}, copy)), ["Copy Resume Command", "Copy Details"]);
});

test("a link opens its swimlane, and a reload keeps where you went next", { skip }, async () => {
  prompt("s1", "please look at why the login page fails");
  swimlanes("handoff", "--session", "s1", "--text", "It was the token check.");
  prompt("s2", "draw a new logo");
  const address = session => pathToFileURL(join(home, "links", session + ".html")).href;
  const page = await browser.newPage(address("s1"));
  for (let tries = 0; tries < 100 && !await page.run(() => Boolean(document.querySelector("#pane h2"))).catch(() => false); tries += 1) await later(50);
  assert.equal(await heading(page), "please look at why the login page fails");
  const seen = await place(page);
  assert.equal(seen.selected, "please look at why the login page fails");
  assert.deepEqual(seen.open, ["please look at why the login page fails"], "it is expanded");

  await page.click(".row .goal", await rowOf(page, "draw a new logo"));
  await clickRefresh(page);
  assert.equal(await heading(page), "draw a new logo", "the first link isn't followed again");

  // A finished swimlane is in the other folder, and a search could be hiding it.
  const { swimlaneName } = JSON.parse(swimlanes("show", "--session", "s1", "--json"));
  swimlanes("done", swimlaneName);
  const archived = await open({}, live);
  await archived.run(() => { const box = document.getElementById("query"); box.value = "logo"; box.dispatchEvent(new Event("input")); });
  await archived.run(name => { location.hash = name; }, swimlaneName);
  await later(200);
  assert.equal(await heading(archived), "please look at why the login page fails");
  assert.equal((await place(archived)).folder, "archived");
  assert.equal((await place(archived)).query, "");

  await archived.run(() => { location.hash = "no-such-swimlane"; });
  await later(200);
  assert.match(await toast(archived), /isn.t here/);
  assert.deepEqual([...page.problems, ...archived.problems], []);
});

test("the address names what is open, so a bookmark opens it again", { skip }, async () => {
  const page = await open(), address = () => page.run(() => location.href), plain = await address();
  // Chrome slows a tab that isn't in front, so bring this one back after opening another, and don't count on a fixed time.
  const becomes = async (right, why) => {
    for (const end = Date.now() + 5000; Date.now() < end && !right(await address()); ) await later(50);
    assert.ok(right(await address()), `${why}: ${await address()}`);
  };
  const entries = await page.run(() => history.length);
  assert.ok(!plain.includes("#"));

  // A node inside a swimlane, not only a swimlane.
  await page.click(".row .twist");
  await page.click(".row.child .goal");
  await becomes(now => now.startsWith(plain + "#"), "it names the node");
  const bookmark = await address(), seen = await place(page);
  const again = await browser.newPage(bookmark);
  assert.equal((await place(again)).selected, seen.selected);
  assert.equal(await again.run(() => location.href), bookmark);

  // Each step with the arrow keys counts, and a reload straight after one doesn't lose it.
  await page.send("Page.bringToFront");
  await page.press("ArrowDown");
  await clickRefresh(page);
  const next = await address();
  assert.notEqual(next, bookmark);
  assert.equal((await place(await browser.newPage(next))).selected, (await place(page)).selected);

  await page.send("Page.bringToFront");
  // A bookmark opened in the same tab is followed, and nothing was added to the Back button.
  await page.run(address => { location.href = address; }, bookmark);
  await later(200);
  assert.equal((await place(page)).selected, seen.selected);
  assert.equal(await page.run(() => history.length), entries + 1, "only the bookmark itself");

  // A link to nothing leaves the open node open, and the address goes back to naming it.
  await page.run(() => { location.hash = "no-such-swimlane"; });
  await becomes(now => now === bookmark, "it names the open node again");

  await page.click("#pane .x");
  await becomes(now => now === plain, "closing the pane takes the name off");
  assert.deepEqual([...page.problems, ...again.problems], []);
});
