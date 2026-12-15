// The update screen (update-ui.ts): "Updating Zuvo, one moment", the Update ready bar, Apply now, and what happens
// across a backend restart and a HUD reload. Backend side: hotpatch.update_view / loop / restart_backend.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");
const path = require("path");
const DIST = path.resolve(__dirname, "..", "dist");

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => {
  if (/fonts\.googleapis/.test(e.message)) return;
  if (/navigation/i.test(e.message)) return; // location.reload() isn't implemented in jsdom; the test spies on it
  errors.push("jsdomError: " + (e.detail?.stack || e.message));
});
vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));

const sockets = [];
class FakeWS {
  static OPEN = 1;
  constructor(url) { this.url = url; this.readyState = 1; this.sent = []; sockets.push(this); setTimeout(() => this.onopen && this.onopen(), 0); }
  send(d) { this.sent.push(JSON.parse(d)); }
  close() {}
}

function page(storage = {}) {
  sockets.length = 0;
  const dom = new JSDOM(fs.readFileSync(path.join(DIST, "index.html"), "utf8"), {
    runScripts: "dangerously", resources: "usable", url: "file://" + DIST.replace(/\\/g, "/").replace(/^([A-Za-z]):/, "/$1:") + "/index.html",
    pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      const noop = () => {};
      w.hud = {
        config: async () => ({ token: "t", backend: "http://127.0.0.1:8000" }), setLayout: async (l) => l, hide: noop, show: noop, notify: noop,
        openConfig: noop, openExternal: noop, onLayout: noop, onListen: noop, onStop: noop, onTextAction: noop,
      };
      w.WebSocket = FakeWS;
      w.fetch = async () => ({ ok: false, json: async () => ({}), blob: async () => new Blob() });
      w.HTMLCanvasElement.prototype.getContext = () => new Proxy({}, { get: (t, k) => (k === "canvas" ? {} : k === "createRadialGradient" || k === "createLinearGradient" ? () => ({ addColorStop: noop }) : noop), set: () => true });
      w.matchMedia = () => ({ matches: false, addEventListener: noop, addListener: noop });
      w.AudioContext = class {};
      // jsdom has no sessionStorage on file:// pages; Electron does. A stand-in that behaves the same.
      const store = new Map(Object.entries(storage));
      Object.defineProperty(w, "sessionStorage", { configurable: true, value: {
        getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k),
      } });
    },
  });
  return dom.window;
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, cond, extra = "") => { console.log((cond ? "PASS " : "FAIL ") + name + (cond ? "" : "  <-- " + extra)); if (!cond) failures++; };
const settings = { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "", proof_mode: "auto" };
const hello = { type: "hello", stt: "none", brains: [], busy: false, greeting: "", settings, integrations: [], activity: false, setup: { done: true }, meeting: null };

async function ready(w) {
  const d = w.document;
  await new Promise((r) => (d.readyState === "complete" ? r() : w.addEventListener("load", r)));
  for (let i = 0; i < 40 && !sockets.length; i++) await wait(50);
  const sock = sockets[sockets.length - 1];
  const push = (m) => sock.onmessage({ data: JSON.stringify(m) });
  push(hello);
  await wait(20);
  return { d, sock, push };
}

const screen = (d) => d.getElementById("updScreen");
const shown = (d) => !!screen(d) && !screen(d).hidden;
const saved = (w) => JSON.parse(w.sessionStorage.getItem("zuvo.update") || "null");

(async () => {
  // ---------------------------------------------------------------- 1. an update found while Zuvo is open
  let w = page();
  let { d, sock, push } = await ready(w);
  check("nothing shows when there's no update", !shown(d) && !d.getElementById("updBar"));
  push({ type: "update", phase: "ready", patch: 5, notes: "Fixes the Gmail filter" });
  await wait(10);
  const bar = d.getElementById("updBar");
  check("a ready update shows the bar", !!bar && !bar.hidden);
  check("the bar says what it fixes and how long it takes", /Gmail filter/.test(bar.textContent) && /30 seconds/.test(bar.textContent));
  bar.querySelector(".upd-now").click();
  check("Apply now asks the backend", sock.sent.some((m) => m.type === "action" && m.name === "hotpatch_apply_now"));
  push({ type: "update", phase: "ready", patch: 5, notes: "", text: "I'm in the middle of a task. Let it finish or stop it, then apply the update." });
  await wait(10);
  check("a busy backend's answer shows on the bar", /middle of a task/.test(bar.textContent) && !shown(d));
  bar.querySelector(".upd-later").click();
  check("Later hides the bar", bar.hidden);
  push({ type: "update", phase: "ready", patch: 5, notes: "Fixes the Gmail filter" });
  await wait(10);
  check("and the same update doesn't come back this session", bar.hidden);
  push({ type: "update", phase: "ready", patch: 6, notes: "" });
  await wait(10);
  check("a newer update does", !bar.hidden);

  // ---------------------------------------------------------------- 2. Apply now: restart, reconnect, reload once
  push({ type: "update", phase: "applying", patch: 6, notes: "Faster replies" });
  await wait(10);
  check("applying shows the update screen", shown(d) && /Updating Zuvo/.test(screen(d).textContent));
  check("it says Zuvo restarts itself", /restarting itself/.test(screen(d).textContent));
  check("and the bar goes away", bar.hidden);
  check("the screen is remembered across the restart", saved(w)?.phase === "applying" && saved(w)?.patch === 6);
  sock.onclose({ code: 1006 });
  await wait(10);
  check("when the backend goes away the screen stays and says so", shown(d) && /Restarting/.test(screen(d).textContent));
  let reloads = 0;
  try { Object.defineProperty(w.location, "reload", { value: () => { reloads++; }, configurable: true }); } catch { /* fall back to storage */ }
  push({ type: "update", phase: "finishing", patch: 6, notes: "Faster replies", wait: 20 });
  await wait(10);
  check("the first finishing after Apply now reloads the HUD for its new files", saved(w)?.reloaded === true && saved(w)?.phase === "finishing");
  if (reloads) check("exactly one reload", reloads === 1);
  w.close();

  // ---------------------------------------------------------------- 3. after the reload (or a normal start with a fresh patch)
  w = page({ "zuvo.update": JSON.stringify({ phase: "finishing", patch: 6, notes: "Faster replies", since: Date.now(), reloaded: true, wait: 20 }) });
  ({ d, sock, push } = await ready(w));
  check("a reloaded HUD puts the screen straight back", shown(d) && /checking the new version/.test(screen(d).textContent));
  push({ type: "update", phase: "finishing", patch: 6, notes: "Faster replies", wait: 20 });
  await wait(10);
  check("finishing does not reload a second time", saved(w)?.reloaded === true && shown(d));
  check("it shows what the update brings", /Faster replies/.test(screen(d).textContent));
  check("the screen is a dialog for screen readers", screen(d).getAttribute("role") === "dialog" && screen(d).getAttribute("aria-modal") === "true");
  push({ type: "update", phase: "done", patch: 6, notes: "Faster replies", text: "Zuvo updated itself (patch 6)." });
  await wait(10);
  check("done says Zuvo is updated", shown(d) && /Zuvo is updated/.test(screen(d).textContent) && screen(d).dataset.state === "ok");
  check("and forgets the update", saved(w) === null);
  await wait(4200);
  check("then closes by itself", !shown(d));
  w.close();

  // ---------------------------------------------------------------- 4. a patch that didn't work on this PC
  w = page();
  ({ d, sock, push } = await ready(w));
  push({ type: "update", phase: "finishing", patch: 7, notes: "", rolled_back: true, wait: 20 });
  await wait(10);
  check("a rollback at start shows the screen", shown(d) && /previous version back/.test(screen(d).textContent));
  push({ type: "update", phase: "rolled_back", patch: 7, notes: "", text: "An update didn't work on this PC" });
  await wait(10);
  check("then says honestly it went back", /Back on the previous version/.test(screen(d).textContent) && screen(d).dataset.state === "warn");
  screen(d).querySelector(".upd-hide").click();
  check("Close closes it", !shown(d));
  w.close();

  // ---------------------------------------------------------------- 5. the restart happened but the patch didn't go in
  w = page({ "zuvo.update": JSON.stringify({ phase: "applying", patch: 8, notes: "", since: Date.now() }) });
  ({ d, sock, push } = await ready(w));
  push({ type: "update", phase: "ready", patch: 8, notes: "" });
  await wait(10);
  check("if the patch is still waiting after the restart, it says it applies next start", /next time Zuvo starts/.test(screen(d).textContent) && saved(w) === null);
  w.close();

  // ---------------------------------------------------------------- 6. back online and the backend says nothing
  w = page({ "zuvo.update": JSON.stringify({ phase: "finishing", patch: 9, notes: "", since: Date.now(), reloaded: true, wait: 20 }) });
  ({ d, sock, push } = await ready(w));
  check("a remembered update shows while waiting for the backend", shown(d));
  await wait(8300);
  check("with no word from the backend it closes as updated instead of spinning forever", /Zuvo is updated/.test(screen(d).textContent) && saved(w) === null);
  w.close();

  // ---------------------------------------------------------------- 7. stale state and plain notes
  w = page({ "zuvo.update": JSON.stringify({ phase: "applying", patch: 3, notes: "", since: Date.now() - 20 * 60000 }) });
  ({ d, sock, push } = await ready(w));
  check("an update screen left from long ago is dropped", !shown(d) && saved(w) === null);
  push({ type: "update", phase: "idle", text: "There's no update waiting." });
  await wait(10);
  check("idle with a note puts the note in the chat", /no update waiting/.test(d.getElementById("stream").textContent));
  w.close();

  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} UPDATE SCREEN CHECK(S) FAILED` : "\nALL UPDATE SCREEN CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
