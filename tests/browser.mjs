// Drives a headless Chrome with a throwaway profile, using nothing but Node (22 or later).
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

/** The browser to test with: $CHROME, or the usual place on each system. */
export function findChrome() {
  const places = [
    process.env.CHROME,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    ...["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"].map(name => process.env[name] && join(process.env[name], "Google/Chrome/Application/chrome.exe")),
  ];
  return places.find(place => place && existsSync(place)) || null;
}

export async function openBrowser() {
  const profile = mkdtempSync(join(tmpdir(), "swimlane-browser-"));
  const chrome = spawn(findChrome(), ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
    "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", ...(process.env.CI ? ["--no-sandbox"] : []), "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
  const exited = new Promise(resolve => chrome.once("exit", resolve));
  const address = await new Promise((resolve, reject) => {
    let seen = "";
    const timer = setTimeout(() => reject(new Error("Chrome didn't start:\n" + seen)), 60000);
    chrome.stderr.on("data", part => {
      seen += part;
      const match = /ws:\/\/\S+/.exec(seen);
      if (match) { clearTimeout(timer); resolve(match[0]); }
    });
    chrome.once("exit", () => reject(new Error("Chrome stopped:\n" + seen)));
  });

  const socket = new WebSocket(address);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  const waiting = new Map(), listeners = [];
  let last = 0;
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      const { resolve, reject } = waiting.get(message.id);
      waiting.delete(message.id);
      if (message.error) reject(new Error(message.error.message)); else resolve(message.result);
    } else for (const listener of listeners) listener(message);
  };
  const call = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    waiting.set(last += 1, { resolve, reject });
    socket.send(JSON.stringify({ id: last, method, params, sessionId }));
  });

  // On macOS a headless Chrome keeps a clipboard of its own. Elsewhere this may replace what you last copied.
  await call("Browser.grantPermissions", { permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] });

  async function newPage(url, { width = 1280, height = 800, dark = false } = {}) {
    const { targetId } = await call("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await call("Target.attachToTarget", { targetId, flatten: true });
    const send = (method, params) => call(method, params, sessionId);
    const problems = [], requests = [];
    let loaded;
    listeners.push(({ method, params, sessionId: from }) => {
      if (from !== sessionId) return;
      if (method === "Runtime.exceptionThrown") problems.push(params.exceptionDetails.exception?.description || params.exceptionDetails.text);
      if (method === "Log.entryAdded" && params.entry.level === "error") problems.push(params.entry.text);
      if (method === "Network.requestWillBeSent" && !params.request.url.startsWith("data:")) requests.push(params.request.url);
      if (method === "Page.loadEventFired") loaded();
    });
    for (const domain of ["Page", "Runtime", "Log", "Network"]) await send(domain + ".enable");
    const resize = (w, h) => send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 2, mobile: false });
    const setDark = on => send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: on ? "dark" : "light" }] });
    await resize(width, height);
    await setDark(dark);
    const load = new Promise(resolve => { loaded = resolve; });
    await send("Page.navigate", { url });
    await load;

    /** Run a function inside the page. Its arguments and result travel as JSON. */
    const run = async (work, ...values) => {
      const { result, exceptionDetails } = await send("Runtime.evaluate", {
        expression: `(${work})(...${JSON.stringify(values)})`, awaitPromise: true, returnByValue: true, userGesture: true });
      if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
      return result.value;
    };
    // Rows off screen are drawn on demand, so let the first frames finish.
    await run(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(null)))));
    const mouse = (type, x, y, more = {}) => send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1, ...more });
    async function click(selector, index = 0, shift = false) {
      // Rows get their real height once they are on screen, which can move the target. Wait until it stays put.
      const at = await run(async (css, n) => {
        const frame = () => new Promise(done => { requestAnimationFrame(done); setTimeout(done, 100); }); // a hidden tab has no frames
        let before, at, still = 0;
        for (let tries = 0; tries < 100 && still < 2; tries += 1) {
          const found = document.querySelectorAll(css)[n];
          if (!found) return null;
          found.scrollIntoView({ block: "nearest" });
          const box = found.getBoundingClientRect();
          at = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
          const top = document.elementFromPoint(at.x, at.y);
          at.hit = Boolean(top && (found.contains(top) || top.contains(found)));
          still = at.hit && before?.x === at.x && before.y === at.y ? still + 1 : 0;
          before = at;
          await frame();
        }
        return at;
      }, selector, index);
      if (!at) throw new Error(`Nothing to click: ${selector} [${index}]`);
      if (!at.hit) throw new Error(`Something covers it: ${selector} [${index}]`);
      const modifiers = shift ? 8 : 0;
      await mouse("mouseMoved", at.x, at.y, { button: "none" });
      await mouse("mousePressed", at.x, at.y, { modifiers });
      await mouse("mouseReleased", at.x, at.y, { modifiers });
    }
    const codes = { ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40, Enter: 13, Escape: 27, Home: 36, End: 35, Tab: 9 };
    async function press(key, shift = false) {
      const event = { key, code: key, windowsVirtualKeyCode: codes[key], modifiers: shift ? 8 : 0, ...(key === "Enter" ? { text: "\r" } : {}) };
      await send("Input.dispatchKeyEvent", { type: event.text ? "keyDown" : "rawKeyDown", ...event });
      await send("Input.dispatchKeyEvent", { type: "keyUp", ...event, text: undefined });
    }
    /** Type into whatever has the focus, one key at a time. */
    async function type(words, pause = 0) {
      for (const letter of words) {
        await send("Input.dispatchKeyEvent", { type: "keyDown", key: letter, text: letter });
        await send("Input.dispatchKeyEvent", { type: "keyUp", key: letter });
        if (pause) await new Promise(done => setTimeout(done, pause));
      }
    }
    const screenshot = async () => Buffer.from((await send("Page.captureScreenshot", { format: "png" })).data, "base64");
    // Windows stores copied lines with \r\n.
    const clipboard = async () => (await run(() => navigator.clipboard.readText())).replaceAll("\r\n", "\n");
    return { run, click, press, type, mouse, resize, setDark, screenshot, clipboard, problems, requests, send };
  }

  async function close() {
    call("Browser.close").catch(() => {});
    const timer = setTimeout(() => chrome.kill(), 5000);
    await exited;
    clearTimeout(timer);
    chrome.stderr.destroy(); // Chrome's updater can outlive it and hold this open, which would keep Node waiting
    rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  }
  return { newPage, close };
}
