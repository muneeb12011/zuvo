// AI Accounts (accounts-ui.ts): the header button, the sheet, account cards, asking from a card, rules and adding.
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
const settings = { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "", proof_mode: "auto" };
const kinds = ["chat", "writing", "code", "research", "review", "ideas", "translate"];
const services = [{ id: "chatgpt", name: "ChatGPT" }, { id: "claude", name: "Claude" }, { id: "gemini", name: "Gemini" }, { id: "custom", name: "Other chat" }];
const acct = (over) => ({ id: "a1", label: "Work Claude", service: "claude", service_name: "Claude", url: "https://claude.ai/new", default: true,
  cap: 40, today: 3, last_used: 0, state: "ready", task: "", started: 0, error: "", last_reply: "", rules: [], ...over });

(async () => {
  await new Promise((r) => (d.readyState === "complete" ? r() : w.addEventListener("load", r)));
  for (let i = 0; i < 40 && !sockets.length; i++) await wait(50);
  push({ type: "hello", stt: "none", brains: [], busy: false, greeting: "", settings, integrations: [], activity: false, setup: { done: true }, meeting: null,
    ai_accounts: { accounts: [], kinds, services } });
  await wait(20);
  check("no AI Accounts button on the main HUD before any account (experimental)", !d.getElementById("acctBtn"));
  w.acctHeaderButton(); // what someone who already connected an account gets
  const btn = d.getElementById("acctBtn");
  check("an AI Accounts button is in the header", !!btn && btn.getAttribute("aria-label") === "AI Accounts");
  click(btn);
  await wait(10);
  const sheet = d.getElementById("acctSheet");
  check("the page is honest about the sites' terms up front", /Good to know\./.test(sheet.querySelector(".acct-exp").textContent) && /limited/.test(sheet.querySelector(".acct-exp").textContent)
    && !/Experimental/.test(sheet.textContent));
  check("it opens the AI Accounts page", !!sheet && !sheet.hidden);
  check("opening it asks for a fresh status", sent("ai_accounts_refresh").length >= 1);
  check("with no accounts it explains what to do", /No accounts yet/.test(sheet.textContent) && /ask Claude to review this/.test(sheet.textContent));
  check("the page has Accounts, Ask all, Connect and Who handles what tabs", [...sheet.querySelectorAll(".zp-tabs [data-tab]")].map((b) => b.dataset.tab).join() === "accounts,council,connect,rules");
  check("it says there are no API keys", /No API keys/.test(sheet.textContent));
  check("it is honest about the sites' terms", /don't allow automated use/.test(sheet.textContent) && /never automatic/.test(sheet.textContent));

  // ---- adding
  click(sheet.querySelector('.zp-empty [data-act="add"]'));
  await wait(10);
  check("Connect your first AI opens the Connect tab with a tile per service", sheet.querySelectorAll(".acct-tile").length === 4
    && sheet.querySelector('.zp-tabs [data-tab="connect"]').classList.contains("on"));
  click(sheet.querySelector('.acct-tile[data-service="custom"]'));
  await wait(5);
  let form = sheet.querySelector("form[data-form=add]");
  check("an address box appears for any other chat site", !!form && !form.querySelector(".acct-url").hidden);
  click(sheet.querySelector('.acct-tile[data-service="claude"]'));
  await wait(5);
  form = sheet.querySelector("form[data-form=add]");
  check("picking a service shows a short form and the sign-in steps", form.querySelector(".acct-url").hidden && /Connect Claude/.test(form.textContent) && /never sees your password/.test(form.textContent));
  form.querySelector("input[name=label]").value = "Work Claude";
  form.dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true }));
  check("Connect sends the service and name", sent("ai_account_add").some((m) => m.args.service === "claude" && m.args.label === "Work Claude" && m.args.cap === 40));
  check("after connecting it goes back to the accounts", sheet.querySelector('.zp-tabs [data-tab="accounts"]').classList.contains("on"));

  // ---- the board
  push({ type: "ai_accounts", kinds, services, accounts: [
    acct({ rules: ["writing"] }),
    acct({ id: "a2", label: "Claude 2", default: false, state: "limit", error: "Claude 2 says it has reached its usage limit." }),
    acct({ id: "a3", label: "GPT", service: "chatgpt", service_name: "ChatGPT", state: "working", task: "Write tests for the parser", started: Date.now() / 1000 - 12 }),
    acct({ id: "a4", label: "Gemini", service: "gemini", service_name: "Gemini", state: "needs you", error: "Gemini is showing a 'verify you're human' check." }),
  ] });
  await wait(10);
  const cards = sheet.querySelectorAll(".acct-card");
  check("every account gets a card", cards.length === 4);
  const stat = (label) => [...sheet.querySelectorAll(".zp-stat")].find((t) => t.querySelector("span").textContent === label)?.querySelector("b").textContent;
  check("the summary counts who is working and who needs you", stat("accounts") === "4" && stat("working") === "1" && stat("need you") === "1" && stat("at their limit") === "1");
  check("accounts are grouped by service", [...sheet.querySelectorAll(".acct-group > h3")].map((h) => h.textContent.replace(/\s+/g, " ").trim()).join("|") === "GPTChatGPT 1 account|CClaude 2 accounts|GGemini 1 account");
  const gpt = sheet.querySelector('[data-acct="a3"]');
  check("a working account says what it is doing now", /Working/.test(gpt.textContent) && /Write tests for the parser/.test(gpt.textContent) && /12s/.test(gpt.textContent));
  check("a limited account says so", /Limit reached/.test(sheet.querySelector('[data-acct="a2"]').textContent));
  check("a human check is shown as needing you", /Needs you/.test(sheet.querySelector('[data-acct="a4"]').textContent));
  check("today's questions show against the cap", /3\/40 today/.test(cards[0].textContent));
  check("the rule shows on the account that handles it", /Handles: writing/.test(sheet.querySelector('[data-acct="a1"]').textContent));
  check("Make default appears only where there are two of a service", !!sheet.querySelector('[data-acct="a2"] [data-act="default"]') && !sheet.querySelector('[data-acct="a3"] [data-act="default"]'));

  // ---- asking from a card
  const box = sheet.querySelector('textarea[data-ask="a1"]');
  box.value = "Review my cover letter";
  sheet.querySelector('input[data-new="a1"]').checked = true;
  click(sheet.querySelector('[data-act="ask"][data-id="a1"]'));
  await wait(10);
  check("Ask sends the question to that account", sent("ai_account_ask").some((m) => m.args.id === "a1" && m.args.prompt === "Review my cover letter" && m.args.new_chat === true));
  check("the card shows it is waiting for the answer", /Waiting for Work Claude/.test(sheet.querySelector('[data-acct="a1"]').textContent));
  push({ type: "ai_account_reply", id: "a1", prompt: "Review my cover letter", text: "Tighten the first paragraph." });
  await wait(10);
  check("the answer appears on the card", /Tighten the first paragraph/.test(sheet.querySelector('[data-acct="a1"]').textContent));
  push({ type: "ai_account_reply", id: "a2", prompt: "x", error: "Claude 2 says it has reached its usage limit." });
  await wait(10);
  check("a failed ask says why", /reached its usage limit/.test(sheet.querySelector('[data-acct="a2"] .acct-answer').textContent));
  const typed = sheet.querySelector('textarea[data-ask="a3"]');
  typed.value = "half-typed question";
  push({ type: "ai_accounts", kinds, services, accounts: [acct({}), acct({ id: "a3", label: "GPT", service: "chatgpt", service_name: "ChatGPT" })] });
  await wait(10);
  check("a live update keeps what you were typing", sheet.querySelector('textarea[data-ask="a3"]').value === "half-typed question");

  // ---- switching, rules, removing
  click(sheet.querySelector('[data-act="open"][data-id="a3"]'));
  check("Open brings that account up (the instant switch)", sent("ai_account_open").some((m) => m.args.id === "a3"));
  click(sheet.querySelector('.zp-tabs [data-tab="rules"]'));
  await wait(5);
  const rule = sheet.querySelector('select[data-rule="code"]');
  check("there is a rule for each kind of work", sheet.querySelectorAll("select[data-rule]").length === kinds.length);
  rule.value = "a3"; rule.dispatchEvent(new w.Event("change", { bubbles: true }));
  check("choosing who handles code sends the rule", sent("ai_account_rule").some((m) => m.args.kind === "code" && m.args.id === "a3"));
  const fb = sheet.querySelector("input[data-fallback]");
  check("the Backup brain switch is on by default and says what it does", !!fb && fb.checked && /Backup brain/.test(sheet.textContent) && /keys run out/.test(sheet.textContent));
  fb.checked = false; fb.dispatchEvent(new w.Event("change", { bubbles: true }));
  check("turning Backup brain off tells Zuvo", sent("ai_accounts_fallback").some((m) => m.args.on === false));
  push({ type: "ai_accounts", kinds, services, fallback: false, accounts: [acct({}), acct({ id: "a3", label: "GPT", service: "chatgpt", service_name: "ChatGPT" })] });
  await wait(5);
  check("the switch follows the saved setting", !sheet.querySelector("input[data-fallback]").checked);

  // ---- ask all (council)
  push({ type: "ai_accounts", kinds, services, accounts: [acct({}), acct({ id: "a2", label: "Claude 2", default: false }),
    acct({ id: "a3", label: "GPT", service: "chatgpt", service_name: "ChatGPT" })] });
  click(sheet.querySelector('.zp-tabs [data-tab="council"]'));
  await wait(5);
  const picks = [...sheet.querySelectorAll("input[data-council]")];
  check("Ask all lists every account and picks one per service", picks.length === 3
    && picks.filter((x) => x.checked).map((x) => x.dataset.council).sort().join() === "a1,a3");
  const q = sheet.querySelector("textarea[data-council-prompt]");
  q.value = "Which laptop for video editing?";
  click(sheet.querySelector('[data-act="council-ask"]'));
  await wait(5);
  check("Ask all sends one question to the picked accounts", sent("ai_council_ask").some((m) => m.args.prompt === "Which laptop for video editing?" && m.args.ids.join() === "a1,a3"));
  check("each picked AI gets a column while it thinks", sheet.querySelectorAll(".acct-col.busy").length === 2 && sheet.querySelector('[data-act="council-ask"]').disabled);
  push({ type: "ai_council", prompt: "Which laptop for video editing?", results: [
    { id: "a1", label: "Work Claude", service: "claude", service_name: "Claude", text: "A MacBook Pro.", seconds: 8.2 },
    { id: "a3", label: "GPT", service: "chatgpt", service_name: "ChatGPT", error: "GPT hit its limit.", seconds: 1 }] });
  await wait(5);
  check("the answers sit side by side with their time", sheet.querySelectorAll(".acct-col").length === 2 && /8\.2 s/.test(sheet.textContent) && /A MacBook Pro/.test(sheet.textContent));
  check("an account that couldn't answer says why", /GPT hit its limit/.test(sheet.querySelector(".acct-col.bad").textContent));
  check("Compare and merge needs two answers", !sheet.querySelector('[data-act="council-merge"]'));
  push({ type: "ai_council", prompt: "Which laptop for video editing?", results: [
    { id: "a1", label: "Work Claude", service: "claude", service_name: "Claude", text: "A MacBook Pro.", seconds: 8.2 },
    { id: "a3", label: "GPT", service: "chatgpt", service_name: "ChatGPT", text: "An ASUS ProArt.", seconds: 6 }] });
  await wait(5);
  click(sheet.querySelector('[data-act="council-merge"]'));
  await wait(5);
  const chat = sockets[0].sent.filter((m) => m.type === "chat").pop();
  check("Compare and merge hands both answers to Zuvo", !!chat && /Compare their answers/.test(chat.text) && /MacBook Pro/.test(chat.text) && /ASUS ProArt/.test(chat.text));
  check("and closes the page so you see Zuvo's answer", sheet.hidden);
  click(btn);
  await wait(5);
  click(sheet.querySelector('.zp-tabs [data-tab="accounts"]'));
  await wait(5);
  click(sheet.querySelector('[data-act="ask-remove"][data-id="a3"]'));
  await wait(5);
  check("Remove asks again before signing the account out", sent("ai_account_remove").length === 0 && !!sheet.querySelector('[data-act="remove"][data-id="a3"]'));
  click(sheet.querySelector('[data-act="remove"][data-id="a3"]'));
  check("the second click removes it", sent("ai_account_remove").some((m) => m.args.id === "a3"));
  click(sheet.querySelector('[data-act="close"]'));
  check("Close closes the page", sheet.hidden && btn.getAttribute("aria-expanded") === "false");

  check("no runtime errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} AI ACCOUNTS CHECK(S) FAILED` : "\nALL AI ACCOUNTS CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})();
