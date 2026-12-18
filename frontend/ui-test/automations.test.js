// Office & Automation (automations-ui.ts): the header button, systems, one-click starts, the autopilot switches and
// saved jobs. Also the red "key rejected" bar from brains.ts.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");
const path = require("path");
const DIST = path.resolve(__dirname, "..", "dist");

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => { if (/fonts\.googleapis|127\.0\.0\.1:51234/.test(e.message)) return; errors.push("jsdomError: " + (e.detail?.stack || e.message)); });
vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));

const sockets = [];
class FakeWS {
  static OPEN = 1;
  constructor(url) { this.url = url; this.readyState = 1; this.sent = []; sockets.push(this); setTimeout(() => this.onopen && this.onopen(), 0); }
  send(d) { this.sent.push(JSON.parse(d)); }
  close() {}
}
const dom = new JSDOM(fs.readFileSync(path.join(DIST, "index.html"), "utf8"), {
  runScripts: "dangerously", resources: "usable", url: "file://" + DIST.replace(/\\/g, "/").replace(/^([A-Za-z]):/, "/$1:") + "/index.html",
  pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(w) {
    const noop = () => {};
    w.hud = {
      pickPaths: async () => ["C:\\apps\\billing.exe"],
      config: async () => ({ token: "t", backend: "http://127.0.0.1:8000" }), setLayout: async (l) => l, hide: noop, show: noop, notify: noop,
      openConfig: noop, openExternal: noop, onLayout: noop, onListen: noop, onStop: noop, onTextAction: noop,
    };
    w.WebSocket = FakeWS;
    w.fetch = async () => ({ ok: false, json: async () => ({}), blob: async () => new Blob() });
    w.HTMLCanvasElement.prototype.getContext = () => new Proxy({}, { get: (t, k) => (k === "canvas" ? {} : k === "createRadialGradient" || k === "createLinearGradient" ? () => ({ addColorStop: noop }) : noop), set: () => true });
    w.matchMedia = () => ({ matches: false, addEventListener: noop, addListener: noop });
    w.AudioContext = class {};
    if (!w.CSS) w.CSS = {};
    if (!w.CSS.escape) w.CSS.escape = (s) => String(s).replace(/[^\w-]/g, (c) => "\\" + c);
  },
});
const w = dom.window, d = w.document;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, cond, extra = "") => { console.log((cond ? "PASS " : "FAIL ") + name + (cond ? "" : "  <-- " + extra)); if (!cond) failures++; };
const push = (m) => sockets[0].onmessage({ data: JSON.stringify(m) });
const click = (el) => el.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
const sent = (name) => sockets[0].sent.filter((m) => m.type === "action" && m.name === name);
const chats = () => sockets[0].sent.filter((m) => m.type === "chat");
const settings = { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "", proof_mode: "auto" };
const sys = (id, title, group, over = {}) => ({ id, title, group, blurb: title + " blurb", state: "ready", status: "Ready", setup: "", setup_say: "",
  starts: [{ label: "Start " + id, say: "Do " + id + " with tool_" + id }, { label: "Other " + id, say: "Other " + id }], ...over });
const payload = {
  type: "automations", groups: ["Money", "Documents & sheets", "Inbox"],
  systems: [
    sys("invoices", "Invoices & quotations", "Money", { state: "setup", status: "Needs your business details", setup: "Add your company name first.", setup_say: "Set up my business profile." }),
    sys("payroll", "Payroll from attendance", "Money", { status: "4 staff" }),
    sys("sheets", "Excel & Google Sheets", "Documents & sheets"),
    sys("whatsapp", "WhatsApp customer replies", "Inbox", { state: "off", status: "Autopilot checks are off" }),
  ],
  autopilot: { settings: { on: true, folders: ["downloads"], auto_apply: true, payroll: true, whatsapp: false, whatsapp_minutes: 10 },
    log: [{ when: "2026-12-16 09:10", text: "Bank statement hbl.csv: 12 matched", alert: false }, { when: "2026-12-16 09:30", text: "ALERT Autopilot couldn't finish a file: x.pdf", alert: true }], drafts: 2 },
  playbooks: [{ name: "daily orders", source: "outlook", enter_into: "SalesPro", runs: 3, last: "" }],
  batches: [{ id: "b1", name: "orders", rows: 10, done: 4 }],
};

(async () => {
  await new Promise((r) => (d.readyState === "complete" ? r() : w.addEventListener("load", r)));
  for (let i = 0; i < 40 && !sockets.length; i++) await wait(50);
  push({ type: "hello", stt: "none", brains: [], busy: false, greeting: "", settings, integrations: [], activity: false, setup: { done: true }, meeting: null,
    ai_accounts: { accounts: [], kinds: [], services: [] } });
  await wait(20);
  const btn = d.getElementById("autoBtn");
  check("an Office & Automation button is in the header, next to Settings", !!btn && btn.getAttribute("aria-label") === "Office & Automation" && btn.nextElementSibling?.id === "settingsBtn");
  check("no AI Accounts button on the main HUD until an account exists (experimental)", !d.getElementById("acctBtn"));
  click(btn);
  await wait(10);
  const sheet = d.getElementById("autoSheet");
  check("it opens the page and asks for the systems", !!sheet && !sheet.hidden && sent("automations_get").length >= 1);
  check("it shows Loading until the data arrives", /Loading/.test(sheet.textContent));
  check("it opens on the Today tab", sheet.querySelector('[data-tab="today"]').classList.contains("on"));
  click(sheet.querySelector('[data-tab="systems"]'));
  push(payload);
  await wait(10);
  check("every system gets a card, grouped by area", sheet.querySelectorAll(".zp-card").length === 4
    && [...sheet.querySelectorAll(".zp-group > h3")].map((h) => h.textContent).join("|") === "Money|Documents & sheets|Inbox");
  const stat = (label) => [...sheet.querySelectorAll(".zp-stat")].find((t) => t.querySelector("span").textContent === label)?.querySelector("b").textContent;
  check("the summary counts ready systems, setup, autopilot and drafts", stat("systems ready") === "2/4" && stat("need setting up") === "1" && stat("autopilot") === "On" && stat("WhatsApp drafts waiting") === "2");
  const inv = sheet.querySelector('[data-sys="invoices"]');
  check("a system that needs something says what, with a Set it up button", /Set up/.test(inv.querySelector(".zp-pill").textContent) && /Add your company name first/.test(inv.textContent) && !!inv.querySelector('[data-act="setup"]'));
  check("an off system says it's off", /Off/.test(sheet.querySelector('[data-sys="whatsapp"] .zp-pill').textContent));

  const search = sheet.querySelector("input[data-filter]");
  search.value = "payroll"; search.dispatchEvent(new w.Event("input", { bubbles: true }));
  check("the search narrows the systems", sheet.querySelectorAll(".zp-card").length === 1 && !!sheet.querySelector('[data-sys="payroll"]'));
  search.value = "zzz"; search.dispatchEvent(new w.Event("input", { bubbles: true }));
  check("no match says so", /Nothing matches/.test(sheet.textContent));
  search.value = ""; search.dispatchEvent(new w.Event("input", { bubbles: true }));

  click(sheet.querySelector('[data-sys="sheets"] [data-act="start"][data-i="0"]'));
  await wait(5);
  check("a start sends Zuvo the exact instruction and closes the page", chats().some((m) => m.text === "Do sheets with tool_sheets") && sheet.hidden);
  check("the instruction shows in the chat", /Do sheets with tool_sheets/.test(d.body.textContent));
  click(btn);
  await wait(5);
  push(payload);
  await wait(5);
  click(sheet.querySelector('[data-sys="invoices"] [data-act="setup"]'));
  check("Set it up sends the setup instruction", chats().some((m) => m.text === "Set up my business profile."));

  // ---- autopilot tab
  click(btn);
  await wait(5);
  push(payload);
  click(sheet.querySelector('[data-tab="autopilot"]'));
  await wait(5);
  check("the Autopilot tab shows the switches as they are", sheet.querySelector('input[data-set="on"]').checked && !sheet.querySelector('input[data-set="whatsapp"]').checked
    && sheet.querySelector('input[data-set="whatsapp_minutes"]').value === "10");
  check("it shows what the autopilot did, alerts marked", sheet.querySelectorAll(".zp-log li").length === 2 && sheet.querySelectorAll(".zp-log li.alert").length === 1 && /hbl\.csv/.test(sheet.textContent));
  const wa = sheet.querySelector('input[data-set="whatsapp"]');
  wa.checked = true; wa.dispatchEvent(new w.Event("change", { bubbles: true }));
  check("a switch sends just that change", sent("autopilot_set").some((m) => m.args.changes.whatsapp === true && Object.keys(m.args.changes).length === 1));
  const mins = sheet.querySelector('input[data-set="whatsapp_minutes"]');
  mins.value = "1"; mins.dispatchEvent(new w.Event("change", { bubbles: true }));
  check("minutes are kept at 3 or more", sent("autopilot_set").some((m) => m.args.changes.whatsapp_minutes === 3));
  click(sheet.querySelector('[data-act="run-now"]'));
  check("Run autopilot now asks the backend and shows it's checking", sent("autopilot_run_now").length === 1 && /Checking/.test(sheet.querySelector('[data-act="run-now"]').textContent));
  push(payload);
  await wait(5);
  check("the button comes back when the answer arrives", /Run autopilot now/.test(sheet.querySelector('[data-act="run-now"]').textContent));

  // ---- jobs tab
  click(sheet.querySelector('[data-tab="jobs"]'));
  await wait(5);
  check("saved jobs and batches show", /daily orders/.test(sheet.textContent) && /run 3×/.test(sheet.textContent) && /4 of 10 entered/.test(sheet.textContent));
  click(sheet.querySelector('[data-act="run-job"]'));
  check("Run starts the saved job", sent("office_playbook_run").some((m) => m.args.name === "daily orders") && sheet.hidden);

  // ---- one page at a time
  click(btn);
  await wait(5);
  w.acctOpen();
  await wait(5);
  check("opening AI Accounts closes this page", sheet.hidden && !d.getElementById("acctSheet").hidden);
  click(d.getElementById("acctSheet").querySelector('[data-act="close"]'));

  // ---- the rejected key bar (brains.ts)
  push({ type: "brain", provider: "gemini", status: [{ name: "groq", label: "Groq", model: "llama", configured: true, benched_for: 0, key_rejected: true },
    { name: "gemini", model: "gemini-2.5-flash", configured: true, benched_for: 0 }] });
  await wait(5);
  const bar = d.getElementById("keyBar");
  check("a rejected key puts a red bar on the HUD naming the provider", !!bar && /Groq rejected its API key/.test(bar.textContent));
  click(bar.querySelector("button"));
  check("Fix it opens Settings", !d.getElementById("settings").hidden);
  push({ type: "brain", provider: "groq", status: [{ name: "groq", label: "Groq", model: "llama", configured: true, benched_for: 0 }] });
  await wait(5);
  check("the bar goes away once the key works", !d.getElementById("keyBar"));

  // ---- the headline and the "Needs you" chips
  w.oaOpen("systems");
  push(payload);
  await wait(5);
  check("the systems tab opens with a one-line summary", /2 of 4 systems are ready, 1 still needs you, and the autopilot is on/.test(sheet.querySelector(".tdy-head")?.textContent || ""), sheet.querySelector(".tdy-head")?.textContent);
  const chip = sheet.querySelector('.oa-needs [data-act="setup-chip"][data-id="invoices"]');
  check("a system that needs setting up gets a chip at the top", !!chip && /Invoices/.test(chip.textContent));
  const before = chats().length;
  click(chip);
  check("the chip asks Zuvo to set it up and closes the page", chats().length === before + 1 && /business profile/.test(chats().at(-1).text) && sheet.hidden);

  // ---- the reverse engineering lab's own screen (relab_ui.py)
  sockets[0].sent.length = 0;
  w.oaLabOpen();
  const lab = d.getElementById("labSheet");
  check("Open the lab shows the lab page and asks the backend to start it", !!lab && !lab.hidden && sent("relab_ui_open").length === 1);
  push({ type: "relab_ui", url: "http://127.0.0.1:51234/" });
  await wait(5);
  const frame = lab.querySelector("iframe");
  check("the lab's UI loads in the page", !!frame && frame.getAttribute("src") === "http://127.0.0.1:51234/" && /127\.0\.0\.1:51234/.test(lab.textContent));
  push({ type: "relab_ui", url: "http://evil.example/" });
  await wait(5);
  check("only a 127.0.0.1 address is ever framed", !lab.querySelector("iframe") && /didn't open/.test(lab.textContent));
  push({ type: "relab_ui", error: "The reverse engineering lab isn't set up yet." });
  await wait(5);
  check("a lab that isn't set up says so", /isn't set up yet/.test(lab.textContent));
  click(lab.querySelector('[data-act="lab-browser"]'));
  check("Open in browser asks the backend", sent("relab_ui_browser").length === 1);
  click(lab.querySelector('[data-act="lab-close"]'));
  check("Close hides the lab page", lab.hidden);
  w.oaLabOpen();
  push({ type: "relab_ui", url: "http://127.0.0.1:51234/", count: 0, loaded: [], errors: [] });
  await wait(5);
  check("an empty lab says how to load a program", /Nothing is loaded yet/.test(lab.querySelector("[data-lab-note]").textContent) && !lab.querySelector("[data-lab-note]").hidden);
  const pickBtn = lab.querySelector('[data-act="lab-pick"]');
  check("the lab has an Open a program button", !!pickBtn);
  click(pickBtn);
  await wait(20);
  check("picking a program sends it to the lab", sent("relab_ui_load").some((m) => m.args.paths[0] === "C:\\apps\\billing.exe") && pickBtn.disabled);
  const frameBefore = lab.querySelector("iframe");
  push({ type: "relab_ui", url: "http://127.0.0.1:51234/", count: 1, loaded: ["billing.exe"], errors: [], reload: true });
  await wait(5);
  check("after loading, the lab reloads and says what opened", lab.querySelector("iframe") !== frameBefore && /Opened billing\.exe/.test(lab.textContent) && !pickBtn.disabled);
  push({ type: "relab_ui", url: "http://127.0.0.1:51234/", count: 1, loaded: [], errors: ["The lab couldn't open notes.txt: not a PE file"] });
  await wait(5);
  check("a program the lab can't read says why", lab.querySelector("[data-lab-note]").classList.contains("bad") && /not a PE file/.test(lab.textContent));
  w.oaLabClose();

  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} OFFICE PAGE CHECK(S) FAILED` : "\nALL OFFICE PAGE CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
