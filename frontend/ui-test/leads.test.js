// Lead hunt card (leads-ui.ts, backend leadbook.py).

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
  push({ type: "hello", stt: "none", brains: [], busy: false, greeting: "",
    settings: { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "" },
    integrations: [], activity: false, setup: { done: true }, meeting: null });
  await wait(30);
  const leads = [];
  for (let i = 0; i < 8; i++) leads.push({ id: i + 1, title: `React dev #${i}`, company: `Shop ${i}`, url: `https://example.com/${i}`, score: 80 - i * 5, stage: "found", location: "Remote" });
  leads[0].stage = "replied"; leads[1].stage = "in_review";
  leads[2].url = "javascript:alert(1)";
  leads[3].title = "<img src=x onerror=alert(1)>";
  const hunt = { id: "hunt-20261218-161000", made: 1797600000, asked: 8, search: "", exports: { pdf: "C:/x.pdf" },
    counts: { total: 8, found: 6, drafted: 0, in_review: 1, sent: 2, applied: 1, replied: 1, won: 0, skipped: 0, contacted: 4, reply_rate: 25 }, leads };
  push({ type: "leads_hunt", hunt });
  await wait(20);
  const card = () => d.querySelector('.leads-hunt[data-hunt="hunt-20261218-161000"]');
  check("a lead hunt card appears in the chat", !!card());
  check("it says how many leads", card().querySelector(".ldh-head b").textContent === "8 leads");
  const tiles = [...card().querySelectorAll(".ldh-tile")].map((t) => t.textContent);
  check("pipeline tiles: sent, applied, in review, replied, reply rate", JSON.stringify(tiles) === JSON.stringify(["2sent", "1applied", "1in review", "1replied", "25%reply rate"]), JSON.stringify(tiles));
  check("only the best 5 are listed, with a 'more' line", card().querySelectorAll(".ldh-list li").length === 6 && /3 more/.test(card().textContent));
  check("stages are shown", card().querySelector(".ldh-replied")?.textContent === "Replied" && !!card().querySelector(".ldh-in_review"));
  check("links open safely", card().querySelector(".ldh-lead a")?.getAttribute("rel") === "noopener noreferrer");
  check("non-https links are not clickable", ![...card().querySelectorAll(".ldh-lead a")].some((a) => /^javascript/i.test(a.getAttribute("href"))));
  check("lead text is never HTML", !card().querySelector(".ldh-lead img") && /<img src=x/.test(card().textContent));
  const btns = [...card().querySelectorAll(".ldh-actions button")];
  check("Open PDF when it was already saved", btns[0].textContent === "Open PDF");
  btns[0].click();
  check("Open PDF asks the backend to open it", JSON.stringify(sockets[0].sent.at(-1)) === JSON.stringify({ type: "action", name: "leads_export", args: { hunt: hunt.id, kind: "pdf" } }));
  btns[2].click();
  check("Google Sheet export", sockets[0].sent.at(-1).args.kind === "sheet");
  btns[3].click();
  check("Check replies asks for the tracker", sockets[0].sent.at(-1).type === "chat" && /lead_tracker/.test(sockets[0].sent.at(-1).text));
  push({ type: "leads_hunt", hunt: { ...hunt, exports: { pdf: "C:/x.pdf", sheet: "https://docs.google.com/x" }, counts: { ...hunt.counts, replied: 2 } } });
  await wait(10);
  check("an update replaces the card instead of adding another", d.querySelectorAll(".leads-hunt").length === 1);
  check("and shows the new counts and links", /2replied/.test(card().textContent) && /Open Google Sheet/.test(card().textContent));
  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} FAILED` : "\nALL LEADS CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
