/**
 * AI Accounts: the user's own ChatGPT, Claude, Gemini, Grok, DeepSeek, Perplexity and Copilot web accounts, side by
 * side in Zuvo. Each runs in its own private Chrome window that Zuvo drives in the background (ai_accounts.py).
 *
 * The page has three tabs: Accounts (grouped by service), Connect an AI (a tile per service, then a short form) and
 * Who handles what. It shows a card per account (live state, what it is doing, the last answer, today's questions against its
 * daily cap), an Ask box per card, Open / Hide (the instant switch), default-per-service, remove, and the rules that
 * say which account handles which kind of work.
 *
 * "Ask all" sends one question to several accounts at once and shows the answers side by side, with a button that
 * hands them to Zuvo to compare and merge. The rules tab has the "Backup brain" switch (ai_accounts.fallback_answer).
 *
 * Backend: WS actions ai_accounts_refresh, ai_account_add, ai_account_update, ai_account_remove, ai_account_open,
 * ai_account_hide, ai_account_ask, ai_account_rule, ai_council_ask, ai_accounts_fallback; events ai_accounts (the
 * whole board), ai_account_reply and ai_council.
 *
 * Plain script like proof-ui.ts: no import/export, every top-level name starts with `acct`, and it calls renderer.ts's
 * `send` only inside functions. renderer.ts passes every message to acctHandle().
 */

interface AcctView {
  id: string; label: string; service: string; service_name: string; url: string; default: boolean; cap: number;
  today: number; last_used: number; state: string; task: string; started: number; error: string; last_reply: string;
  rules: string[];
}
interface AcctPayload { accounts: AcctView[]; kinds: string[]; services: { id: string; name: string }[]; fallback?: boolean }
interface AcctCouncilRow { id: string; label: string; service: string; service_name: string; text?: string; error?: string; seconds?: number }

const acctUi = {
  data: { accounts: [], kinds: [], services: [] } as AcctPayload,
  replies: {} as Record<string, { prompt: string; text?: string; error?: string; asking?: boolean }>,
  tab: "accounts" as "accounts" | "council" | "connect" | "rules",
  council: { prompt: "", asking: false, results: [] as AcctCouncilRow[], error: "", picked: [] as string[] },
  picked: "",
  confirmRemove: "",
  timer: 0 as number,
};

const ACCT_COLORS: Record<string, string> = {
  chatgpt: "#10a37f", claude: "#d97757", gemini: "#4f8cff", grok: "#d9d9d9", deepseek: "#4d6bfe",
  perplexity: "#20b8cd", copilot: "#8b6cf6", custom: "#d4ff3f",
};

const ACCT_BADGES: Record<string, string> = {
  chatgpt: "GPT", claude: "C", gemini: "G", grok: "X", deepseek: "DS", perplexity: "P", copilot: "Co",
};

const ACCT_ABOUT: Record<string, string> = {
  chatgpt: "OpenAI · writing and everyday questions", claude: "Anthropic · writing, code and long documents",
  gemini: "Google · research, signs in with Google", grok: "xAI · current events", deepseek: "Reasoning and code",
  perplexity: "Answers with sources", copilot: "Microsoft · signs in with Microsoft", custom: "Any other chat site, by its address",
};

const ACCT_STATES: Record<string, [string, string]> = {
  ready: ["Ready", "ok"], working: ["Working", "busy"], "signed out": ["Sign in needed", "warn"],
  limit: ["Limit reached", "warn"], "needs you": ["Needs you", "bad"], error: ["Problem", "bad"],
  off: ["Closed", "off"],
};

function acctEsc(s: string): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));
}

function acctAct(name: string, args: Record<string, unknown> = {}) {
  send({ type: "action", name, args });
}

function acctSheet(): HTMLElement {
  let sheet = document.getElementById("acctSheet");
  if (sheet) return sheet;
  sheet = document.createElement("section");
  sheet.id = "acctSheet";
  sheet.className = "zp";
  sheet.hidden = true;
  sheet.setAttribute("aria-label", "AI Accounts");
  sheet.innerHTML = `
<div class="zp-top">
  <div class="zp-title"><span class="oa-eyebrow"><i aria-hidden="true"></i>Zuvo · your AIs</span>
    <h2>AI <em>Accounts</em></h2>
    <p>Your own ChatGPT, Claude, Gemini and other accounts, working for Zuvo. Ask one, ask them all at once, and let them answer when your AI keys can't. Each runs in its own private window: sign in once, free or paid. No API keys.</p></div>
  <div class="zp-actions">
    <button type="button" data-act="refresh">Refresh</button>
    <button type="button" data-act="close" class="zp-close" aria-label="Close">Close</button>
  </div>
</div>
<div class="zp-callout acct-exp" role="note"><span><b>Good to know.</b> Zuvo uses these websites the way a person would, paced and capped per day. Their terms don't allow automated use, so a busy account can be limited; keep a paid one for heavy days.</span></div>
<div class="zp-tabs" role="tablist">
  <button type="button" role="tab" data-tab="accounts">Accounts</button>
  <button type="button" role="tab" data-tab="council">Ask all</button>
  <button type="button" role="tab" data-tab="connect" data-act="add">+ Connect an AI</button>
  <button type="button" role="tab" data-tab="rules">Who handles what</button>
</div>
<div id="acctBody"></div>`;
  document.body.appendChild(sheet);
  sheet.addEventListener("click", acctClick);
  sheet.addEventListener("change", acctChange);
  sheet.addEventListener("keydown", (e) => {
    const t = e.target as HTMLElement;
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && t.matches("textarea[data-council-prompt]")) {
      e.preventDefault();
      acctCouncilAsk();
      return;
    }
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && t.matches("textarea[data-ask]")) {
      e.preventDefault();
      acctAsk(t.dataset.ask || "");
    }
  });
  return sheet;
}

function acctOpen(tab?: "council") {
  if (typeof oaClose === "function") oaClose();
  const sheet = acctSheet();
  sheet.hidden = false;
  if (tab) acctUi.tab = tab;
  else if (!acctUi.data.accounts.length) acctUi.tab = "accounts";
  acctAct("ai_accounts_refresh");
  acctRender();
  window.clearInterval(acctUi.timer);
  acctUi.timer = window.setInterval(() => {
    if (document.getElementById("acctSheet")?.hidden) { window.clearInterval(acctUi.timer); return; }
    acctAct("ai_accounts_refresh");
  }, 10000);
  document.getElementById("acctBtn")?.setAttribute("aria-expanded", "true");
}

function acctClose() {
  const sheet = document.getElementById("acctSheet");
  if (sheet) sheet.hidden = true;
  window.clearInterval(acctUi.timer);
  document.getElementById("acctBtn")?.setAttribute("aria-expanded", "false");
}

function acctHeaderButton() {
  if (document.getElementById("acctBtn")) return;
  const settingsBtn = document.getElementById("settingsBtn");
  if (!settingsBtn) return;
  const b = document.createElement("button");
  b.id = "acctBtn";
  b.className = "icon";
  b.title = "AI Accounts: your ChatGPT, Claude, Gemini... accounts";
  b.setAttribute("aria-label", "AI Accounts");
  b.setAttribute("aria-expanded", "false");
  b.innerHTML = `<svg viewBox="0 0 24 24"><rect x="3" y="4" width="8" height="7" rx="1.5"/><rect x="13" y="4" width="8" height="7" rx="1.5"/><rect x="3" y="13" width="8" height="7" rx="1.5"/><rect x="13" y="13" width="8" height="7" rx="1.5"/></svg>`;
  b.addEventListener("click", () => (document.getElementById("acctSheet")?.hidden === false ? acctClose() : acctOpen()));
  settingsBtn.before(b);
}

function acctSince(t: number): string {
  if (!t) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - t));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`;
}

function acctBadge(service: string, label = ""): string {
  const color = ACCT_COLORS[service] || "#d4ff3f";
  return `<span class="acct-badge" style="--acct:${color}" aria-hidden="true">${acctEsc(ACCT_BADGES[service] || (label || "?").slice(0, 1).toUpperCase())}</span>`;
}

function acctConnectHtml(): string {
  const have = (id: string) => acctUi.data.accounts.filter((a) => a.service === id).length;
  const tiles = acctUi.data.services.map((s) => `
<button type="button" class="acct-tile ${acctUi.picked === s.id ? "on" : ""}" data-act="pick" data-service="${acctEsc(s.id)}" style="--acct:${ACCT_COLORS[s.id] || "#d4ff3f"}">
  ${acctBadge(s.id, s.name)}<span class="acct-tile-text"><b>${acctEsc(s.name)}</b><small>${acctEsc(ACCT_ABOUT[s.id] || "")}</small></span>
  ${have(s.id) ? `<span class="acct-tile-count">${have(s.id)} connected</span>` : ""}
</button>`).join("");
  const svc = acctUi.data.services.find((s) => s.id === acctUi.picked);
  const form = svc ? `
<form class="acct-add" data-form="add">
  <input type="hidden" name="service" value="${acctEsc(svc.id)}">
  <h3>Connect ${acctEsc(svc.name)}</h3>
  <label>Name it <input name="label" maxlength="40" placeholder="${acctEsc(have(svc.id) ? `${svc.name} ${have(svc.id) + 1}` : `e.g. Work ${svc.name}`)}"></label>
  <label class="acct-url" ${svc.id === "custom" ? "" : "hidden"}>Address <input name="url" placeholder="https://chat.example.com"></label>
  <label>Questions a day <input name="cap" type="number" min="1" max="500" value="40"></label>
  <div class="acct-add-row"><button type="submit" class="zp-primary">Connect and open sign-in</button><button type="button" data-act="cancel-add">Cancel</button></div>
  <ol class="acct-steps"><li>A private window opens for this account.</li><li>Sign in there once, with whichever account you like. Zuvo never sees your password.</li><li>The card turns <b>Ready</b> by itself. Then ask it from here, or tell Zuvo “ask ${acctEsc(svc.name)} to…”.</li></ol>
</form>` : `<p class="zp-hint">Pick a service. You can connect several accounts of the same one (work and personal, free and paid).</p>`;
  return `<div class="acct-tiles">${tiles}</div>${form}`;
}

function acctCard(a: AcctView): string {
  const [word, tone] = ACCT_STATES[a.state] || [a.state, "off"];
  const reply = acctUi.replies[a.id];
  const siblings = acctUi.data.accounts.filter((x) => x.service === a.service).length > 1;
  const pct = Math.min(100, Math.round((a.today / Math.max(1, a.cap)) * 100));
  const now = a.state === "working" && a.task
    ? `<p class="acct-now"><b>Now:</b> ${acctEsc(a.task)} <span>${acctSince(a.started)}</span></p>` : "";
  const err = a.error && a.state !== "ready" && a.state !== "working" ? `<p class="acct-err">${acctEsc(a.error)}</p>` : "";
  const answer = reply?.asking
    ? `<div class="acct-answer busy">Waiting for ${acctEsc(a.label)}’s answer…</div>`
    : reply?.error ? `<div class="acct-answer bad">${acctEsc(reply.error)}</div>`
    : reply?.text ? `<div class="acct-answer" dir="auto">${acctEsc(reply.text)}</div>`
    : a.last_reply ? `<details class="acct-last"><summary>Last answer on the page</summary><div dir="auto">${acctEsc(a.last_reply)}</div></details>` : "";
  const remove = acctUi.confirmRemove === a.id
    ? `<button type="button" data-act="remove" data-id="${a.id}" class="zp-danger">Remove and sign out</button>`
    : `<button type="button" data-act="ask-remove" data-id="${a.id}" class="zp-quiet">Remove</button>`;
  return `
<article class="acct-card" data-acct="${a.id}" style="--acct:${ACCT_COLORS[a.service] || "#d4ff3f"}">
  <header>
    ${acctBadge(a.service, a.label)}
    <div class="acct-name"><b>${acctEsc(a.label)}</b><span>${acctEsc(a.service_name)}${a.default && siblings ? " · default" : ""}</span></div>
    <span class="zp-pill ${tone}">${acctEsc(word)}</span>
  </header>
  ${now}${err}
  <div class="acct-meter" title="${a.today} of ${a.cap} questions today"><i style="width:${pct}%"></i><span>${a.today}/${a.cap} today</span>${a.rules.length ? `<em>Handles: ${a.rules.map(acctEsc).join(", ")}</em>` : ""}</div>
  <div class="acct-ask">
    <textarea data-ask="${a.id}" rows="2" placeholder="Ask ${acctEsc(a.label)}… (Ctrl+Enter)" dir="auto"></textarea>
    <div class="acct-ask-row">
      <label><input type="checkbox" data-new="${a.id}"> New chat</label>
      <button type="button" data-act="ask" data-id="${a.id}" class="zp-primary" ${reply?.asking ? "disabled" : ""}>Ask</button>
    </div>
  </div>
  ${answer}
  <footer>
    <button type="button" data-act="open" data-id="${a.id}">Open</button>
    <button type="button" data-act="hide" data-id="${a.id}">Hide</button>
    ${siblings && !a.default ? `<button type="button" data-act="default" data-id="${a.id}">Make default</button>` : ""}
    <span class="zp-spacer"></span>
    ${remove}
  </footer>
</article>`;
}

function acctAccountsHtml(): string {
  const items = acctUi.data.accounts;
  if (!items.length) {
    return `<div class="zp-empty"><b>No accounts yet.</b><span>Connect ChatGPT, Claude, Gemini, Grok, DeepSeek, Perplexity, Copilot or any chat site. Then ask them from here, or tell Zuvo “ask Claude to review this”.</span>
<button type="button" class="zp-primary" data-tab="connect" data-act="add">Connect your first AI</button></div>`;
  }
  const count = (s: string) => items.filter((a) => a.state === s).length;
  const need = count("needs you") + count("signed out");
  const tile = (v: number, label: string, tone = "") => `<div class="zp-stat ${tone}"><b>${v}</b><span>${label}</span></div>`;
  const stats = `<div class="zp-stats acct-summary">${tile(items.length, "accounts")}${tile(count("ready"), "ready", "ok")}${tile(count("working"), "working")}${tile(need, "need you", need ? "bad" : "")}${count("limit") ? tile(count("limit"), "at their limit", "warn") : ""}</div>`;
  const order = acctUi.data.services.map((s) => s.id);
  const services = [...new Set(items.map((a) => a.service))].sort((x, y) => order.indexOf(x) - order.indexOf(y));
  const groups = services.map((sid) => {
    const list = items.filter((a) => a.service === sid);
    const name = list[0].service_name || sid;
    return `<section class="zp-group acct-group"><h3>${acctBadge(sid, name)}${acctEsc(name)} <span>${list.length} account${list.length > 1 ? "s" : ""}</span></h3>
<div class="zp-grid">${list.map(acctCard).join("")}</div></section>`;
  }).join("");
  return stats + groups;
}

/** "Ask all": one question to several accounts at once, the answers side by side (ai_accounts.ask_council). */
function acctCouncilHtml(): string {
  const items = acctUi.data.accounts;
  if (!items.length) return `<div class="zp-empty"><b>Connect two or more AIs first.</b><span>Then ask them all the same question and see every answer side by side.</span></div>`;
  const c = acctUi.council;
  const picked = c.picked.length ? c.picked : acctCouncilDefault();
  const chips = items.map((a) => `<label class="acct-chip" style="--acct:${ACCT_COLORS[a.service] || "#d4ff3f"}"><input type="checkbox" data-council="${a.id}" ${picked.includes(a.id) ? "checked" : ""}>${acctBadge(a.service, a.label)}<span>${acctEsc(a.label)}</span></label>`).join("");
  const cols = c.asking
    ? picked.map((id) => { const a = items.find((x) => x.id === id); return a ? `<article class="acct-col busy" style="--acct:${ACCT_COLORS[a.service] || "#d4ff3f"}"><header>${acctBadge(a.service, a.label)}<b>${acctEsc(a.label)}</b><span>thinking…</span></header><div class="acct-col-body"><i></i><i></i><i></i></div></article>` : ""; }).join("")
    : c.results.map((r) => `<article class="acct-col ${r.error ? "bad" : ""}" style="--acct:${ACCT_COLORS[r.service] || "#d4ff3f"}"><header>${acctBadge(r.service, r.label)}<b>${acctEsc(r.label)}</b><span>${r.error ? "no answer" : `${r.seconds ?? 0} s`}</span></header><div class="acct-col-body" dir="auto">${acctEsc(r.text || r.error || "")}</div></article>`).join("");
  const answered = c.results.filter((r) => r.text).length;
  const merge = !c.asking && answered > 1 ? `<button type="button" data-act="council-merge" class="zp-primary">Compare and merge with Zuvo</button>` : "";
  return `<section class="acct-council">
  <div class="acct-council-ask"><textarea data-council-prompt rows="3" placeholder="One question for all of them… (Ctrl+Enter)" dir="auto">${acctEsc(c.prompt)}</textarea>
  <div class="acct-council-row"><div class="acct-chips">${chips}</div><button type="button" data-act="council-ask" class="zp-primary" ${c.asking ? "disabled" : ""}>${c.asking ? "Asking…" : "Ask all"}</button></div></div>
  ${c.error ? `<div class="zp-callout"><span>${acctEsc(c.error)}</span></div>` : ""}
  ${cols ? `<div class="acct-cols">${cols}</div>` : `<p class="zp-hint">Each AI gets the question in a fresh chat, all at the same time. You see who answered what, and how fast.</p>`}
  ${merge}
</section>`;
}

function acctCouncilDefault(): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const a of [...acctUi.data.accounts].sort((x, y) => Number(y.default) - Number(x.default))) {
    if (!seen.has(a.service) && out.length < 4) { seen.add(a.service); out.push(a.id); }
  }
  return out;
}

function acctCouncilAsk() {
  const box = document.querySelector<HTMLTextAreaElement>("#acctBody textarea[data-council-prompt]");
  const prompt = (box?.value || "").trim();
  const ids = [...document.querySelectorAll<HTMLInputElement>("#acctBody input[data-council]:checked")].map((x) => x.dataset.council || "");
  if (!prompt || !ids.length) return;
  acctUi.council = { prompt, asking: true, results: [], error: "", picked: ids };
  acctAct("ai_council_ask", { prompt, ids });
  acctRender();
}

function acctRulesHtml(): string {
  const items = acctUi.data.accounts;
  if (!items.length) return `<div class="zp-empty"><b>Connect an account first.</b><span>Then choose which one writes, codes, researches or reviews when you don't name one.</span></div>`;
  const rows = acctUi.data.kinds.map((k) => {
    const cur = items.find((a) => a.rules.includes(k))?.id || "";
    const opts = [`<option value="">Default account</option>`]
      .concat(items.map((a) => `<option value="${a.id}" ${a.id === cur ? "selected" : ""}>${acctEsc(a.label)} (${acctEsc(a.service_name)})</option>`)).join("");
    return `<label><span>${acctEsc(k)}</span><select data-rule="${acctEsc(k)}">${opts}</select></label>`;
  }).join("");
  const fb = acctUi.data.fallback !== false;
  const backup = `<section class="zp-panel acct-backup"><label class="zp-switch"><input type="checkbox" data-fallback ${fb ? "checked" : ""}><span class="zp-knob" aria-hidden="true"></span>
<span class="zp-switch-text"><b>Backup brain</b><small>When your AI keys run out or stop working, your default account answers instead of Zuvo saying it can't think. Answers only; using the PC still needs a working key.</small></span></label></section>`;
  return `${backup}<section class="zp-panel"><p class="zp-hint">When you ask Zuvo for a kind of work without naming an account, this one answers. If it has hit its limit, Zuvo moves to an account on another service and tells you.</p>
<div class="acct-rules-grid">${rows}</div></section>`;
}

function acctRender() {
  const sheet = document.getElementById("acctSheet");
  const body = document.getElementById("acctBody");
  if (!body || !sheet || sheet.hidden) return;
  sheet.querySelectorAll<HTMLButtonElement>(".zp-tabs [data-tab]").forEach((b) => {
    const on = b.dataset.tab === acctUi.tab;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", String(on));
  });
  const focused = document.activeElement as HTMLTextAreaElement | null;
  const keep: Record<string, string> = {};
  body.querySelectorAll<HTMLTextAreaElement>("textarea[data-ask]").forEach((t) => { if (t.value) keep[t.dataset.ask || ""] = t.value; });
  const prompt = body.querySelector<HTMLTextAreaElement>("textarea[data-council-prompt]");
  if (prompt && !acctUi.council.asking) acctUi.council.prompt = prompt.value;
  const main = acctUi.tab === "connect" ? acctConnectHtml() : acctUi.tab === "rules" ? acctRulesHtml()
    : acctUi.tab === "council" ? acctCouncilHtml() : acctAccountsHtml();
  body.innerHTML = `${main}
<details class="acct-note"><summary>How Zuvo uses your accounts</summary><p>These sites don't allow automated use in their terms and can flag accounts for it, so Zuvo paces questions and stops at each account's daily cap. If a site asks you to prove you're human, Zuvo stops and shows you the window. Switching between two accounts of the same service is your choice (Open / Make default), never automatic.</p></details>`;
  for (const [id, v] of Object.entries(keep)) {
    const t = body.querySelector<HTMLTextAreaElement>(`textarea[data-ask="${CSS.escape(id)}"]`);
    if (t) t.value = v;
  }
  if (focused?.dataset?.ask) body.querySelector<HTMLTextAreaElement>(`textarea[data-ask="${CSS.escape(focused.dataset.ask)}"]`)?.focus();
  const form = body.querySelector<HTMLFormElement>("form[data-form=add]");
  if (form) {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const f = new FormData(form);
      const service = String(f.get("service") || "");
      const name = acctUi.data.services.find((s) => s.id === service)?.name || service;
      acctAct("ai_account_add", { service, label: String(f.get("label") || "").trim() || name, url: f.get("url") || "", cap: Number(f.get("cap") || 40) });
      acctUi.picked = "";
      acctUi.tab = "accounts";
      acctRender();
    });
  }
}

function acctAsk(id: string) {
  const box = document.querySelector<HTMLTextAreaElement>(`#acctBody textarea[data-ask="${CSS.escape(id)}"]`);
  const prompt = (box?.value || "").trim();
  if (!id || !prompt) return;
  const fresh = !!document.querySelector<HTMLInputElement>(`#acctBody input[data-new="${CSS.escape(id)}"]`)?.checked;
  acctUi.replies[id] = { prompt, asking: true };
  acctAct("ai_account_ask", { id, prompt, new_chat: fresh });
  if (box) box.value = "";
  acctRender();
}

function acctClick(e: Event) {
  const b = (e.target as HTMLElement).closest("button") as HTMLButtonElement | null;
  if (!b) return;
  if (b.dataset.tab && b.dataset.act !== "add") { acctUi.tab = b.dataset.tab as typeof acctUi.tab; acctRender(); return; }
  const id = b.dataset.id || "";
  switch (b.dataset.act) {
    case "close": acctClose(); return;
    case "refresh": acctAct("ai_accounts_refresh"); return;
    case "add": acctUi.tab = "connect"; acctRender(); return;
    case "pick": acctUi.picked = b.dataset.service || ""; acctRender();
      document.querySelector<HTMLInputElement>("#acctBody form[data-form=add] input[name=label]")?.focus(); return;
    case "cancel-add": acctUi.picked = ""; acctRender(); return;
    case "open": acctAct("ai_account_open", { id }); return;
    case "hide": acctAct("ai_account_hide", { id }); return;
    case "default": acctAct("ai_account_update", { id, default: true }); return;
    case "ask": acctAsk(id); return;
    case "ask-remove": acctUi.confirmRemove = id; acctRender(); return;
    case "remove": acctUi.confirmRemove = ""; delete acctUi.replies[id]; acctAct("ai_account_remove", { id }); return;
    case "council-ask": acctCouncilAsk(); return;
    case "council-merge": {
      const c = acctUi.council;
      const parts = c.results.filter((r) => r.text).map((r) => `--- ${r.label} (${r.service_name}):\n${(r.text || "").slice(0, 3000)}`);
      acctClose();
      submitText(`I asked my AI accounts the same question: "${c.prompt.slice(0, 500)}". Compare their answers: where they agree, where they differ and who is right, then give me the best combined answer.\n\n${parts.join("\n\n")}`, false);
      return;
    }
  }
}

function acctChange(e: Event) {
  const t = e.target as HTMLSelectElement;
  if (t.dataset.rule !== undefined) acctAct("ai_account_rule", { kind: t.dataset.rule, id: t.value });
  const box = e.target as HTMLInputElement;
  if (box.matches?.("input[data-fallback]")) acctAct("ai_accounts_fallback", { on: box.checked });
  if (box.matches?.("input[data-council]")) {
    acctUi.council.picked = [...document.querySelectorAll<HTMLInputElement>("#acctBody input[data-council]:checked")].map((x) => x.dataset.council || "");
  }
}

function acctHandle(m: any) {
  switch (m?.type) {
    case "hello":
      // Experimental: the header button only for people who already connected an account; everyone else finds it
      // under Office & Automation > Experimental, so the main HUD stays clean.
      if (m.ai_accounts?.accounts?.length) acctHeaderButton();
      if (m.ai_accounts) { acctUi.data = m.ai_accounts; acctRender(); }
      break;
    case "ai_accounts":
      acctUi.data = { accounts: m.accounts || [], kinds: m.kinds || [], services: m.services || [], fallback: m.fallback !== false };
      if (acctUi.data.accounts.length) acctHeaderButton();
      acctRender();
      break;
    case "ai_council":
      acctUi.council = { ...acctUi.council, prompt: m.prompt || acctUi.council.prompt, asking: false,
        results: Array.isArray(m.results) ? m.results : [], error: m.error || "" };
      if (!document.getElementById("acctSheet")?.hidden) { acctUi.tab = "council"; acctRender(); }
      break;
    case "ai_account_reply":
      acctUi.replies[m.id] = { prompt: m.prompt || "", text: m.text, error: m.error };
      acctRender();
      break;
  }
}
