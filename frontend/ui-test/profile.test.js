// Who you are (profile-ui.ts): the field and computer-level questions, field-based suggestions, and the one-time
// "What kind of work do you do?" card for installs from before the question. Zuvo must not assume a developer.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");
const path = require("path");
const DIST = path.resolve(__dirname, "..", "dist");

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => { if (/fonts\.googleapis/.test(e.message)) return; errors.push("jsdomError: " + (e.detail?.stack || e.message)); });
vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));

const sockets = [];
class FakeWS {
  static OPEN = 1;
  constructor(url) { this.url = url; this.readyState = 1; this.sent = []; sockets.push(this); setTimeout(() => this.onopen && this.onopen(), 0); }
  send(d) { this.sent.push(JSON.parse(d)); }
  close() {}
}

function page() {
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
      const store = new Map();
      Object.defineProperty(w, "localStorage", { configurable: true, value: {
        getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) } });
    },
  });
  return dom.window;
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const check = (name, cond, extra = "") => { console.log((cond ? "PASS " : "FAIL ") + name + (cond ? "" : "  <-- " + extra)); if (!cond) failures++; };
const settings = { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "", proof_mode: "auto" };

const FIELDS = [
  { id: "software", label: "Software & IT", hint: "Developer, IT support, data, DevOps", goals: ["Coding help", "Fixing errors"], tools: ["Python", "VS Code"] },
  { id: "business", label: "Business owner / shop", hint: "Shop, trading, a small company", goals: ["Invoices and quotes", "Stock and orders"], tools: ["Excel", "WhatsApp"] },
  { id: "student", label: "Student", hint: "School, college or university", goals: ["Study plans", "Exam prep"], tools: ["Google Docs", "PowerPoint"] },
  { id: "other", label: "Something else", hint: "Tell me in your own words below", goals: [], tools: [] },
];
const LEVELS = [{ id: "new", label: "New to computers" }, { id: "basic", label: "I know the basics" },
  { id: "comfortable", label: "Comfortable" }, { id: "expert", label: "Power user" }];
const EXTRA = Array.from({ length: 14 }, (_, i) => ({ id: `extra${i}`, label: `Extra field ${i}`, hint: "more", goals: [`Goal ${i}`], tools: [`Tool ${i}`] }));
const MANY = [...FIELDS.slice(0, 3), ...EXTRA, FIELDS[3]];  // 18 fields, "other" last, like the real list
const EXPERIENCES = [{ id: "beginner", label: "Beginner" }, { id: "intermediate", label: "Intermediate" },
  { id: "advanced", label: "Advanced" }, { id: "expert", label: "Expert" }];
const PURPOSES = ["Get my work done faster", "Learn something new", "Grow my business", "Just exploring"];
const profile = (over = {}) => ({
  field: "", level: "", role: "", work: "", stack: [], focus: [], tone: "friendly", about: "",
  tones: [{ id: "friendly", label: "Friendly", hint: "Warm" }], fields: FIELDS, levels: LEVELS,
  experience: "", purpose: [], experiences: EXPERIENCES, purpose_suggestions: PURPOSES,
  focus_suggestions: ["Emails", "Spreadsheets", "Coding"], stack_suggestions: ["Chrome", "WhatsApp", "VS Code"],
  role_suggestions: ["Shop owner", "Student"], ...over,
});

async function ready(w, prof, setupDone = true) {
  const d = w.document;
  await new Promise((r) => (d.readyState === "complete" ? r() : w.addEventListener("load", r)));
  for (let i = 0; i < 40 && !sockets.length; i++) await wait(50);
  const sock = sockets[sockets.length - 1];
  const push = (m) => sock.onmessage({ data: JSON.stringify(m) });
  push({ type: "hello", stt: "none", brains: [], busy: false, greeting: "", settings, integrations: [], activity: false,
    setup: { done: setupDone, profile: prof }, meeting: null, profile: prof });
  await wait(20);
  return { d, sock, push, sent: (name) => sock.sent.filter((m) => m.type === "action" && m.name === name) };
}

const click = (w, el) => el.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
const chips = (root) => [...root.querySelectorAll(".pfChip")].map((b) => b.textContent);

(async () => {
  // ---------------------------------------------------------------- an older install that never said what it does
  let w = page();
  let { d, sent } = await ready(w, profile({ role: "", stack: [] }));
  await wait(1700);
  const card = d.getElementById("pfNudge");
  check("an install that never said what it does is asked once, in the conversation", !!card && /What kind of work do you do/.test(card.textContent));
  check("the card lists every field to pick from", card.querySelectorAll(".pfFieldCard").length === FIELDS.length);
  click(w, card.querySelector('[data-field="business"]'));
  check("one tap saves the field", sent("profile_save").some((m) => m.args.values.field === "business"));
  check("and confirms in plain words", /Got it: Business owner/.test(d.getElementById("pfNudge").textContent));
  w.close();

  w = page();
  ({ d, sent } = await ready(w, profile()));
  await wait(1700);
  click(w, d.querySelector("#pfNudge .obLink"));
  check("Not now closes it", !d.getElementById("pfNudge"));
  const ls = w.localStorage.getItem("zuvo.fieldNudge");
  check("and it isn't asked again for a week", Number(ls) > Date.now() + 6 * 864e5);
  w.close();

  // ---------------------------------------------------------------- someone who already answered
  w = page();
  ({ d } = await ready(w, profile({ field: "student" })));
  await wait(1700);
  check("someone who already said what they do is never nagged", !d.getElementById("pfNudge"));

  // ---------------------------------------------------------------- Settings > About you
  const ed = d.getElementById("profileEditor");
  check("About you asks what kind of work you do", /What kind of work do you do/.test(ed.textContent) && ed.querySelectorAll(".pfFieldCard").length === FIELDS.length);
  check("the saved field is selected", ed.querySelector('[data-field="student"]').getAttribute("aria-checked") === "true");
  check("its suggestions are a student's, not a developer's", chips(ed).includes("Study plans") && chips(ed).includes("Google Docs") && !chips(ed).includes("Python"));
  check("it asks how comfortable you are with computers", /How comfortable are you with computers/.test(ed.textContent) && ed.querySelectorAll("[data-level]").length === 4);
  click(w, ed.querySelector('[data-field="business"]'));
  check("picking another field swaps the suggestions", chips(ed).includes("Invoices and quotes") && chips(ed).includes("Excel") && !chips(ed).includes("Study plans"));
  click(w, ed.querySelector('[data-level="new"]'));
  check("the level can be picked", ed.querySelector('[data-level="new"]').getAttribute("aria-checked") === "true");
  const sock = sockets[sockets.length - 1];
  click(w, d.getElementById("profileSave"));
  const saved = sock.sent.filter((m) => m.type === "action" && m.name === "profile_save").pop();
  check("Save sends the field and the level", saved && saved.args.values.field === "business" && saved.args.values.level === "new");
  click(w, ed.querySelector('[data-field="business"]'));
  check("tapping the picked field again un-picks it and brings back the general list", chips(ed).includes("Emails") && !chips(ed).includes("Invoices and quotes"));
  w.close();

  // ---------------------------------------------------------------- first run
  w = page();
  ({ d } = await ready(w, profile(), false));
  const step = d.querySelector('.obStep[data-step="2"]');
  check("setup step 2 asks who you are and what you want to do", /Who are you, and what do you want to do/.test(step.textContent));
  check("it says anyone can use Zuvo, not only developers", /shop owner, a student, a teacher, a developer/.test(step.textContent));
  check("the setup step has the field list too", d.querySelectorAll("#obProfile .pfFieldCard").length === FIELDS.length);
  w.close();

  // ---------------------------------------------------------------- the longer list, experience and purpose
  w = page();
  ({ d } = await ready(w, profile({ fields: MANY, field: "extra12" })));
  const ed2 = d.getElementById("profileEditor");
  let cards = ed2.querySelectorAll(".pfFieldCard");
  check("a long field list starts short, with More fields", cards.length === 13 && /More fields \(5\)/.test(ed2.textContent), String(cards.length));
  check("a saved field further down the list is still shown", !!ed2.querySelector('[data-field="extra12"]') && !!ed2.querySelector('[data-field="other"]'));
  click(w, ed2.querySelector(".pfFieldMore"));
  check("More fields shows them all", ed2.querySelectorAll(".pfFieldCard").length === MANY.length && /Fewer/.test(ed2.textContent));
  check("it asks how experienced you are in your field", /How experienced are you in your field/.test(ed2.textContent) && ed2.querySelectorAll("[data-experience]").length === 4);
  check("it asks what brings you to Zuvo, with choices", /What brings you to Zuvo/.test(ed2.textContent) && chips(ed2).includes("Learn something new"));
  click(w, ed2.querySelector('[data-experience="beginner"]'));
  click(w, [...ed2.querySelectorAll(".pfChip")].find((b) => b.textContent === "Learn something new"));
  const own = [...ed2.querySelectorAll(".pfChipInput")].find((i) => /own words/.test(i.placeholder));
  own.value = "Pass my driving theory test";
  own.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  const sock2 = sockets[sockets.length - 1];
  click(w, d.getElementById("profileSave"));
  const saved2 = sock2.sent.filter((m) => m.type === "action" && m.name === "profile_save").pop();
  check("Save sends the experience and what brings you, your own words too", saved2 && saved2.args.values.experience === "beginner"
    && saved2.args.values.purpose.includes("Learn something new") && saved2.args.values.purpose.includes("Pass my driving theory test"), JSON.stringify(saved2?.args?.values));
  w.close();

  w = page();
  ({ d } = await ready(w, profile({ fields: MANY })));
  await wait(1700);
  const nudge = d.getElementById("pfNudge");
  check("the one-time card starts short too", nudge.querySelectorAll(".pfFieldCard:not([hidden])").length === 12 && !!nudge.querySelector(".pfFieldMore"));
  click(w, nudge.querySelector(".pfFieldMore"));
  check("and opens up to every field", nudge.querySelectorAll(".pfFieldCard:not([hidden])").length === MANY.length);
  w.close();

  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} PROFILE CHECK(S) FAILED` : "\nALL PROFILE CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
