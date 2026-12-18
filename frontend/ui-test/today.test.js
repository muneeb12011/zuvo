// Today screen (today-ui.ts, backend ledger.py) and the speed badge on learned tasks (skills-ui.ts).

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
  await wait(40);
  check("no new button on the main HUD", !d.getElementById("todayBtn"));
  const btn = d.getElementById("autoBtn");
  btn.click();
  const sheet = () => d.getElementById("autoSheet");
  const tab = d.querySelector('#autoSheet [data-tab="today"]');
  check("Today is the first tab of the Office & Automation page", !!tab && tab.classList.contains("on") && d.querySelector("#autoSheet [data-tab]") === tab);
  check("opening it asks for today's data", sockets[0].sent.some((m) => m.type === "action" && m.name === "ledger_get"));
  const ledger = {
    date: "Friday 18 December", done_count: 2,
    done: [{ id: "a", goal: "<b>invoice</b> for Ali", when: "10:15", check: "checked", can_undo: true, failed: false },
      { id: "b", goal: "send report", when: "11:00", check: "failed", can_undo: false, failed: true }],
    waiting: [{ kind: "whatsapp", count: 3, text: "3 WhatsApp replies drafted", say: "Show my drafted WhatsApp replies with whatsapp_drafts." }],
    money: { symbol: "Rs", sales_today: "12500", sales_count: 2, owed_invoices: "40000", owed_khata: "5000", khata_people: 1 },
    saved_minutes: 45, saved_worth: "", hourly_rate: "",
    learned: { skills: 4, new_today: 1, best: { name: "monthly report", speed: "First time 48 s, now 6 s" } },
  };
  push({ type: "ledger", ledger });
  await wait(20);
  const body = () => d.getElementById("autoBody");
  const stats = [...body().querySelectorAll(".zp-stat")].map((s) => s.textContent);
  check("tiles: jobs, time saved, waiting, owed", stats[0] === "2jobs done today" && /45 min/.test(stats[1]) && stats[2] === "3waiting for you" && stats[3] === "Rs 45,000owed to you", JSON.stringify(stats));
  check("job goals are text, not HTML", !body().querySelector(".zp-log b") && /<b>invoice<\/b> for Ali/.test(body().textContent));
  check("failed jobs are marked", body().querySelectorAll(".zp-log li.alert").length === 1);
  check("money rows: sales, invoices, khata", /Sales today/.test(body().textContent) && /Owed on invoices/.test(body().textContent) && /Udhaar in the khata/.test(body().textContent));
  check("the speed badge of the best learned task", /First time 48 s, now 6 s/.test(body().textContent));
  const rate = body().querySelector("input[data-rate]");
  rate.value = "1500";
  rate.dispatchEvent(new w.Event("change", { bubbles: true }));
  check("setting the hourly rate saves it", JSON.stringify(sockets[0].sent.at(-1)) === JSON.stringify({ type: "action", name: "ledger_rate", args: { value: "1500" } }));
  push({ type: "ledger", ledger: { ...ledger, saved_worth: "1125", hourly_rate: "1500" } });
  await wait(20);
  check("then time saved shows in rupees", /Rs 1,125/.test(body().querySelector(".zp-stat.ok").textContent));
  body().querySelector('[data-act="tdy-say"]').click();
  const said = sockets[0].sent.at(-1);
  check("Show on a waiting item asks Zuvo for it and closes", said.type === "chat" && /whatsapp_drafts/.test(said.text) && sheet().hidden);
  btn.click();
  push({ type: "ledger", ledger });
  await wait(10);
  body().querySelector('[data-act="tdy-remind"]').click();
  check("Remind them asks for khata reminders, not a send", /khata_remind/.test(sockets[0].sent.at(-1).text) && /before sending/.test(sockets[0].sent.at(-1).text));
  check("and closes the page", sheet().hidden);
  push({ type: "ledger", ledger, open: true });
  await wait(10);
  check("asking by voice opens the page on Today", !sheet().hidden && d.querySelector('#autoSheet [data-tab="today"]').classList.contains("on"));
  d.querySelector('#autoSheet [data-tab="systems"]').click();
  await wait(10);
  check("the other tabs still work", !body().querySelector("input[data-rate]"));
  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} FAILED` : "\nALL TODAY CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
