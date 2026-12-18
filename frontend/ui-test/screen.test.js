// The "Zuvo is using your screen" strip (renderer.ts screenChanged, backend screen_lease.py "screen" messages).
// It must show whenever anything holds the mouse and keyboard, even when the HUD was hidden to the tray.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");
const path = require("path");
const DIST = path.resolve(__dirname, "..", "dist");

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => { if (/fonts\.googleapis/.test(e.message)) return; errors.push("jsdomError: " + (e.detail?.stack || e.message)); });
vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));

const sockets = [];
const calls = []; // bridge calls in order: "show", "hide", "layout:<l>"
class FakeWS {
  static OPEN = 1;
  constructor(url) { this.url = url; this.readyState = 1; this.sent = []; sockets.push(this); setTimeout(() => this.onopen && this.onopen(), 0); }
  send(d) { this.sent.push(JSON.parse(d)); }
  close() {}
}
let hidden = false;
const dom = new JSDOM(fs.readFileSync(path.join(DIST, "index.html"), "utf8"), {
  runScripts: "dangerously", resources: "usable", url: "file://" + DIST.replace(/\\/g, "/").replace(/^([A-Za-z]):/, "/$1:") + "/index.html",
  pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(w) {
    const noop = () => {};
    w.hud = {
      config: async () => ({ token: "t", backend: "http://127.0.0.1:8000" }),
      setLayout: async (l) => { calls.push("layout:" + l); return l; },
      hide: () => { calls.push("hide"); hidden = true; }, show: () => { calls.push("show"); hidden = false; },
      notify: noop, openConfig: noop, openExternal: noop, onLayout: noop, onListen: noop, onStop: noop, onTextAction: noop,
    };
    Object.defineProperty(w.document, "hidden", { get: () => hidden, configurable: true });
    w.WebSocket = FakeWS;
    w.fetch = async () => ({ ok: false, json: async () => ({}), blob: async () => new Blob() });
    w.HTMLCanvasElement.prototype.getContext = () => new Proxy({}, { get: (t, k) => (k === "canvas" ? {} : k === "createRadialGradient" || k === "createLinearGradient" ? () => ({ addColorStop: noop }) : noop), set: () => true });
    w.matchMedia = () => ({ matches: false, addEventListener: noop, addListener: noop });
    w.AudioContext = class { constructor() {} };
  },
});
const w = dom.window, d = w.document;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, cond, extra = "") => { console.log((cond ? "PASS " : "FAIL ") + name + (cond ? "" : "  <-- " + extra)); if (!cond) failures++; };
const push = (m) => sockets[0].onmessage({ data: JSON.stringify(m) });
const title = () => d.getElementById("miniTitle").textContent;
const last = () => calls[calls.length - 1];

(async () => {
  await new Promise((r) => (d.readyState === "complete" ? r() : w.addEventListener("load", r)));
  for (let i = 0; i < 40 && !sockets.length; i++) await wait(50);
  push({ type: "hello", stt: "none", brains: [], busy: false, greeting: "", screen: { holder: "", waiting: [] },
    settings: { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "" },
    integrations: [], activity: false, setup: { done: true }, meeting: null });
  await wait(30);
  check("a free screen at hello changes nothing", !calls.includes("show") && !calls.includes("layout:mini"), calls.join());

  // 1. Your request takes the screen while the HUD is visible.
  calls.length = 0;
  push({ type: "screen", holder: "your request", held_for: 0, waiting: [] });
  await wait(20);
  check("taking the screen shows the HUD", calls.includes("show"), calls.join());
  check("and switches to the working strip", calls.includes("layout:mini"), calls.join());
  check("the strip says it is working on your screen", title() === "Working on your screen", title());
  push({ type: "screen", holder: "", held_for: 0, waiting: [] });
  await wait(20);
  check("giving the screen back returns to the panel", last() === "layout:panel", calls.join());
  check("a visible HUD is not hidden afterwards", !calls.includes("hide"), calls.join());

  // 2. The HUD was hidden to the tray: it must still appear, then go back to hidden.
  hidden = true;
  calls.length = 0;
  push({ type: "screen", holder: "a background job", held_for: 0, waiting: [] });
  await wait(20);
  check("a hidden HUD comes back while the screen is in use", calls[0] === "show" && !hidden, calls.join());
  check("the strip names who is using the screen", title() === "Using your screen: a background job", title());
  push({ type: "screen", holder: "", held_for: 0, waiting: [] });
  await wait(20);
  check("it goes back to hidden when the screen is free", last() === "hide" && hidden, calls.join());

  // 3. A team helper keeps the screen after your request ends: the strip stays.
  hidden = false;
  calls.length = 0;
  push({ type: "state", state: "thinking" });
  push({ type: "screen", holder: "helper 'Fill the sheet'", held_for: 0, waiting: [] });
  push({ type: "state", state: "executing" });
  await wait(20);
  check("executing keeps the helper's name", title() === "Using your screen: helper 'Fill the sheet'", title());
  push({ type: "state", state: "idle" });
  await wait(20);
  check("your request ending doesn't drop a helper's strip", !calls.includes("layout:panel"), calls.join());
  push({ type: "screen", holder: "", held_for: 0, waiting: [] });
  await wait(20);
  check("the strip closes when the helper lets go", last() === "layout:panel", calls.join());

  // 4. A HUD reloaded in the middle of a task picks the strip up from hello.
  calls.length = 0;
  push({ type: "hello", stt: "none", brains: [], busy: true, greeting: "", screen: { holder: "your request", waiting: [] },
    settings: { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "" },
    integrations: [], activity: false, setup: { done: true }, meeting: null });
  await wait(30);
  check("hello during a screen task shows the strip", calls.includes("layout:mini"), calls.join());

  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} FAILED` : "\nALL SCREEN STRIP CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
