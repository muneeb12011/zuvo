// Receipts under the reply (receipt-ui.ts, backend receipts.py).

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
  let copied = "";
  Object.defineProperty(w.navigator, "clipboard", { value: { writeText: async (t) => { copied = t; } }, configurable: true });
  push({ type: "hello", stt: "none", brains: [], busy: false, greeting: "",
    settings: { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "" },
    integrations: [], activity: false, setup: { done: true }, meeting: null });
  await wait(30);
  const rc = { id: "abc123def456", goal: "rename the invoices", status: "completed", seconds: 12.4,
    steps: [{ label: "rename path: path=a.pdf", ok: true, changed: true }, { label: "click element", ok: false, changed: false }],
    more_steps: 0, changed: 1, failed: 1, can_undo: true, check: { state: "checked", reason: "Both files have the new names." },
    before: "AAAA", after: "BBBB", model_calls: 3, when: "18 Dec 15:40" };
  push({ type: "receipt", receipt: rc });
  await wait(20);
  const card = () => d.querySelector('.receipt[data-receipt="abc123def456"]');
  check("a receipt card appears in the chat", !!card());
  check("it says it was checked", card().querySelector(".rcp-badge").textContent === "Checked: done" && card().querySelector(".rcp-badge").classList.contains("rcp-checked"));
  check("it shows time, steps, changes and failures", /12 s · 2 steps · 1 changed · 1 failed/.test(card().querySelector(".rcp-meta").textContent), card().querySelector(".rcp-meta").textContent);
  check("it gives the checker's reason", /new names/.test(card().textContent));
  check("before and after screenshots", card().querySelectorAll(".rcp-shot img").length === 2);
  check("failed steps are marked", card().querySelector("li.rcp-failed")?.textContent === "click element");
  push({ type: "receipt", receipt: rc });
  await wait(10);
  check("the same receipt is never shown twice", d.querySelectorAll(".receipt").length === 1);
  const undo = card().querySelector(".rcp-undo");
  undo.click();
  check("Undo all sends receipt_undo", JSON.stringify(sockets[0].sent.at(-1)) === JSON.stringify({ type: "action", name: "receipt_undo", args: { id: "abc123def456" } }), JSON.stringify(sockets[0].sent.at(-1)));
  push({ type: "receipt_undone", id: "abc123def456" });
  await wait(10);
  check("then it says Undone", undo.textContent === "Undone" && undo.disabled);
  card().querySelector(".rcp-copy").click();
  check("Copy summary asks the backend for the text", sockets[0].sent.at(-1).name === "receipt_share");
  push({ type: "receipt_share", id: "abc123def456", text: "Zuvo: rename the invoices" });
  await wait(20);
  check("and copies it to the clipboard", copied === "Zuvo: rename the invoices", copied);
  push({ type: "receipt", receipt: { ...rc, id: "zzz", can_undo: false, before: "", after: "", check: { state: "not_checked", reason: "" }, model_calls: 0 } });
  await wait(10);
  const c2 = d.querySelector('.receipt[data-receipt="zzz"]');
  check("nothing to undo means no Undo button", c2 && !c2.querySelector(".rcp-undo"));
  check("a replayed task says it used no AI", /no AI calls/.test(c2.querySelector(".rcp-meta").textContent));
  // The automation finder's idea card (automine-ui.ts)
  const idea = { id: "idea01", kind: "pingpong", title: "Copying between Gmail ('Inbox') and Excel ('Leads.xlsx')?",
    detail: "On Tuesday you went back and forth 23 times in 14 minutes.", ask: "Take over moving rows from Gmail to Excel." };
  push({ type: "automation_idea", idea });
  push({ type: "automation_idea", idea });
  await wait(10);
  const ic = () => d.querySelectorAll('.msg.idea');
  check("an idea card appears once", ic().length === 1 && /Copying between Gmail/.test(ic()[0].textContent));
  ic()[0].querySelector(".ami-take").click();
  const sent = sockets[0].sent.at(-1);
  check("Take it over sends the ready request as a chat message", sent.type === "chat" && sent.text === idea.ask, JSON.stringify(sent));
  check("and the card's buttons are spent", [...ic()[0].querySelectorAll("button")].every((b) => b.disabled));
  push({ type: "automation_idea", idea: { ...idea, id: "idea02" } });
  await wait(10);
  ic()[1].querySelector(".ami-dismiss").click();
  check("Not useful dismisses it for good", JSON.stringify(sockets[0].sent.at(-1)) === JSON.stringify({ type: "action", name: "automation_idea_dismiss", args: { id: "idea02" } }));
  push({ type: "automation_idea_dismissed", id: "idea02" });
  await wait(10);
  check("and says so", /won't suggest this one again/.test(ic()[1].textContent));
  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} FAILED` : "\nALL RECEIPT CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
