/**
 * Office & Automation: every office system Zuvo runs on one clean page (automations.py).
 *
 * Today tab (today-ui.ts): aaj ka hisaab, what Zuvo did today, what waits for you, money and time saved.
 * Systems tab: a card per system (invoices, bank, payroll, sheets, documents, data entry, leads, reports, WhatsApp,
 * email) grouped by area, with its live status, the one thing it still needs, and one-click starts. A start hands
 * Zuvo an exact instruction that names the right tool, closes the page and shows the run in the chat.
 * Autopilot tab: the switches and what the autopilot did lately. Jobs tab: saved jobs (Run) and recent batches.
 *
 * Backend: WS actions automations_get, autopilot_set, autopilot_run_now, office_playbook_run; event "automations".
 * Plain script like accounts-ui.ts: no import/export, every top-level name starts with `oa`, and it uses
 * renderer.ts's `send`/`submitText` only inside functions. renderer.ts passes every message to oaHandle().
 */

interface OaStart { label: string; say: string }
interface OaSystem {
  id: string; title: string; group: string; blurb: string; state: string; status: string;
  setup: string; setup_say: string; starts: OaStart[];
}
interface OaLog { when: string; text: string; alert: boolean }
interface OaPayload {
  groups: string[]; systems: OaSystem[];
  autopilot: { settings: Record<string, any>; log: OaLog[]; drafts: number };
  playbooks: { name: string; source: string; enter_into: string; runs: number; last: string }[];
  batches: { id: string; name: string; rows: number; done: number }[];
}

const oaUi = {
  data: null as OaPayload | null,
  tab: "today" as "today" | "systems" | "autopilot" | "jobs",
  filter: "",
};

const OA_STATES: Record<string, [string, string]> = {
  ready: ["Ready", "ok"], on: ["On", "ok"], off: ["Off", "off"], setup: ["Set up", "warn"],
};

const OA_ICONS: Record<string, string> = {
  invoices: "M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5",
  bank: "M3 10h18M5 10v8M9 10v8M15 10v8M19 10v8M3 20h18M12 4l9 5H3z",
  payroll: "M4 6h16v12H4zM8 12h.01M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6M16 12h.01",
  sheets: "M4 4h16v16H4zM4 10h16M4 15h16M10 4v16",
  documents: "M6 3h9l3 3v15H6zM9 9h6M9 13h6M9 17h4",
  entry: "M4 5h16v10H4zM8 19h8M12 15v4M7 9h4M7 12h7",
  leads: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8M4 21c1-4 4-6 8-6s7 2 8 6",
  reports: "M5 20V10M10 20V4M15 20v-7M20 20v-11",
  whatsapp: "M4 20l1.5-4A8 8 0 1 1 8 19zM9 10c0 3 2 5 5 5",
  email: "M3 6h18v12H3zM3 7l9 6 9-6",
};

function oaEsc(s: unknown): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));
}

function oaAct(name: string, args: Record<string, unknown> = {}) {
  send({ type: "action", name, args });
}

function oaSheet(): HTMLElement {
  let sheet = document.getElementById("autoSheet");
  if (sheet) return sheet;
  sheet = document.createElement("section");
  sheet.id = "autoSheet";
  sheet.className = "zp";
  sheet.hidden = true;
  sheet.setAttribute("aria-label", "Office & Automation");
  sheet.innerHTML = `
<div class="zp-top">
  <div class="zp-title"><h2>Office &amp; Automation</h2>
    <p>Everything Zuvo does for your office work. Start a job with one click, or let the autopilot handle new files and chats by itself.</p></div>
  <div class="zp-actions">
    <button type="button" data-act="run-now">Run autopilot now</button>
    <button type="button" data-act="close" class="zp-close" aria-label="Close">Close</button>
  </div>
</div>
<div class="zp-tabs" role="tablist">
  <button type="button" role="tab" data-tab="today">Today</button>
  <button type="button" role="tab" data-tab="systems">Systems</button>
  <button type="button" role="tab" data-tab="autopilot">Autopilot</button>
  <button type="button" role="tab" data-tab="jobs">Saved jobs &amp; history</button>
</div>
<div id="autoBody"></div>`;
  document.body.appendChild(sheet);
  sheet.addEventListener("click", oaClick);
  sheet.addEventListener("change", oaChange);
  sheet.addEventListener("input", (e) => {
    const t = e.target as HTMLInputElement;
    if (t.matches("input[data-filter]")) {
      oaUi.filter = t.value;
      oaRenderSystems();
    }
  });
  return sheet;
}

function oaOpen(tab?: "today" | "systems" | "autopilot" | "jobs") {
  if (typeof acctClose === "function") acctClose();
  const sheet = oaSheet();
  if (tab) oaUi.tab = tab;
  sheet.hidden = false;
  oaAct("automations_get");
  if (oaUi.tab === "today") oaAct("ledger_get");
  oaRender();
  document.getElementById("autoBtn")?.setAttribute("aria-expanded", "true");
}

function oaClose() {
  const sheet = document.getElementById("autoSheet");
  if (sheet) sheet.hidden = true;
  document.getElementById("autoBtn")?.setAttribute("aria-expanded", "false");
}

function oaHeaderButton() {
  if (document.getElementById("autoBtn")) return;
  const anchor = document.getElementById("acctBtn") || document.getElementById("settingsBtn");
  if (!anchor) return;
  const b = document.createElement("button");
  b.id = "autoBtn";
  b.className = "icon";
  b.title = "Office & Automation";
  b.setAttribute("aria-label", "Office & Automation");
  b.setAttribute("aria-expanded", "false");
  b.innerHTML = `<svg viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M3 13h18"/></svg>`;
  b.addEventListener("click", () => (document.getElementById("autoSheet")?.hidden === false ? oaClose() : oaOpen()));
  anchor.before(b);
}

function oaIcon(id: string): string {
  const d = OA_ICONS[id] || "M4 4h16v16H4z";
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
}

function oaStats(d: OaPayload): string {
  const ready = d.systems.filter((s) => s.state === "ready" || s.state === "on").length;
  const setup = d.systems.filter((s) => s.state === "setup").length;
  const on = !!d.autopilot.settings?.on;
  const tile = (v: string, label: string, tone = "") => `<div class="zp-stat ${tone}"><b>${v}</b><span>${label}</span></div>`;
  return `<div class="zp-stats">${tile(`${ready}/${d.systems.length}`, "systems ready")}${tile(String(setup), "need setting up", setup ? "warn" : "")}${tile(on ? "On" : "Off", "autopilot", on ? "ok" : "")}${tile(String(d.autopilot.drafts || 0), "WhatsApp drafts waiting", d.autopilot.drafts ? "warn" : "")}</div>`;
}

function oaCard(s: OaSystem): string {
  const [word, tone] = OA_STATES[s.state] || [s.state, "off"];
  const starts = s.starts.map((st, i) =>
    `<button type="button" data-act="start" data-sys="${oaEsc(s.id)}" data-i="${i}" class="${i === 0 ? "zp-primary" : ""}">${oaEsc(st.label)}</button>`).join("");
  const setup = s.setup
    ? `<div class="zp-callout"><span>${oaEsc(s.setup)}</span>${s.setup_say ? `<button type="button" data-act="setup" data-sys="${oaEsc(s.id)}">Set it up</button>` : ""}</div>` : "";
  return `
<article class="zp-card" data-sys="${oaEsc(s.id)}">
  <header>
    <span class="zp-icon">${oaIcon(s.id)}</span>
    <div class="zp-name"><b>${oaEsc(s.title)}</b><span>${oaEsc(s.status)}</span></div>
    <span class="zp-pill ${tone}">${oaEsc(word)}</span>
  </header>
  <p class="zp-blurb">${oaEsc(s.blurb)}</p>
  ${setup}
  <div class="zp-starts">${starts}</div>
</article>`;
}

function oaSystemsHtml(d: OaPayload): string {
  const q = oaUi.filter.trim().toLowerCase();
  const shown = d.systems.filter((s) => !q || `${s.title} ${s.blurb} ${s.group}`.toLowerCase().includes(q));
  const groups = d.groups.map((g) => {
    const items = shown.filter((s) => s.group === g);
    if (!items.length) return "";
    return `<section class="zp-group"><h3>${oaEsc(g)}</h3><div class="zp-grid">${items.map(oaCard).join("")}</div></section>`;
  }).join("");
  return groups || `<div class="zp-empty"><b>Nothing matches “${oaEsc(oaUi.filter)}”.</b><span>You can still just tell Zuvo what to do.</span></div>`;
}

function oaRenderSystems() {
  const host = document.getElementById("autoSystems");
  if (host && oaUi.data) host.innerHTML = oaSystemsHtml(oaUi.data);
}

function oaSwitch(key: string, label: string, hint: string, on: boolean): string {
  return `<label class="zp-switch"><input type="checkbox" data-set="${key}" ${on ? "checked" : ""}><span class="zp-knob" aria-hidden="true"></span>
<span class="zp-switch-text"><b>${oaEsc(label)}</b><small>${oaEsc(hint)}</small></span></label>`;
}

function oaAutopilotHtml(d: OaPayload): string {
  const s = d.autopilot.settings || {};
  const folders = (s.folders || []).join(", ") || "none";
  const log = d.autopilot.log.length
    ? `<ol class="zp-log">${d.autopilot.log.map((l) => `<li class="${l.alert ? "alert" : ""}"><time>${oaEsc(l.when)}</time><span>${oaEsc(l.text.replace(/^ALERT /, ""))}</span></li>`).join("")}</ol>`
    : `<div class="zp-empty"><b>Nothing yet.</b><span>When a bank statement or attendance export lands in ${oaEsc(folders)}, the autopilot handles it and it shows here.</span></div>`;
  return `
<section class="zp-panel">
  ${oaSwitch("on", "Autopilot", `Watches ${folders} for new bank statements and attendance exports, every minute.`, !!s.on)}
  ${oaSwitch("auto_apply", "Record sure bank matches", "A payment that matches exactly one invoice is recorded by itself. Anything unsure waits for you.", !!s.auto_apply)}
  ${oaSwitch("payroll", "Payroll from new attendance files", "Builds the salary sheet and payslips; you still close the month.", !!s.payroll)}
  ${oaSwitch("whatsapp", "Check WhatsApp chats", "Reads unread customer chats and drafts replies. Nothing is sent until you approve it.", !!s.whatsapp)}
  <label class="zp-field">Check WhatsApp every <input type="number" min="3" max="240" data-set="whatsapp_minutes" value="${Number(s.whatsapp_minutes || 10)}"> minutes</label>
</section>
<section class="zp-group"><h3>What the autopilot did</h3>${log}</section>`;
}

function oaJobsHtml(d: OaPayload): string {
  const books = d.playbooks.length
    ? d.playbooks.map((p) => `<div class="zp-row"><div><b>${oaEsc(p.name)}</b><span>${oaEsc([p.source && "from " + p.source, p.enter_into && "into " + p.enter_into, p.runs ? `run ${p.runs}×` : ""].filter(Boolean).join(" · "))}</span></div>
<button type="button" data-act="run-job" data-name="${oaEsc(p.name)}" class="zp-primary">Run</button></div>`).join("")
    : `<div class="zp-empty"><b>No saved jobs yet.</b><span>After a job works, say “save that as daily orders”. Then one click here (or “run daily orders”) repeats it with no thinking.</span></div>`;
  const batches = d.batches.length
    ? d.batches.map((b) => {
      const pct = b.rows ? Math.round((b.done / b.rows) * 100) : 0;
      return `<div class="zp-row"><div><b>${oaEsc(b.name || b.id)}</b><span>${b.done} of ${b.rows} entered</span></div><div class="zp-bar" title="${pct}%"><i style="width:${pct}%"></i></div></div>`;
    }).join("")
    : `<p class="zp-hint">No batches yet.</p>`;
  return `<section class="zp-group"><h3>Saved jobs</h3>${books}</section><section class="zp-group"><h3>Recent data entry batches</h3>${batches}</section>`;
}

function oaRender() {
  const sheet = document.getElementById("autoSheet");
  const body = document.getElementById("autoBody");
  if (!sheet || !body || sheet.hidden) return;
  sheet.querySelectorAll<HTMLButtonElement>("[data-tab]").forEach((b) => {
    const on = b.dataset.tab === oaUi.tab;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", String(on));
  });
  if (oaUi.tab === "today") {  // today-ui.ts: what Zuvo did today, what's waiting, money, time saved
    const focusedRate = (document.activeElement as HTMLElement | null)?.matches?.("input[data-rate]");
    body.innerHTML = typeof tdyHtml === "function" ? tdyHtml() : `<p class="zp-hint">Loading…</p>`;
    if (focusedRate) body.querySelector<HTMLInputElement>("input[data-rate]")?.focus();
    return;
  }
  const d = oaUi.data;
  if (!d) { body.innerHTML = `<p class="zp-hint">Loading…</p>`; return; }
  if (oaUi.tab === "systems") {
    const focused = document.activeElement as HTMLInputElement | null;
    const hadFilter = !!focused?.matches?.("input[data-filter]");
    body.innerHTML = `${oaStats(d)}<div class="zp-search"><input type="search" data-filter placeholder="Find a system… (invoice, payroll, sheets)" value="${oaEsc(oaUi.filter)}"></div><div id="autoSystems">${oaSystemsHtml(d)}</div>`;
    if (hadFilter) body.querySelector<HTMLInputElement>("input[data-filter]")?.focus();
  } else if (oaUi.tab === "autopilot") {
    body.innerHTML = oaAutopilotHtml(d);
  } else {
    body.innerHTML = oaJobsHtml(d);
  }
}

function oaStartText(sysId: string, i: number | null): string {
  const s = oaUi.data?.systems.find((x) => x.id === sysId);
  if (!s) return "";
  return i === null ? s.setup_say : s.starts[i]?.say || "";
}

function oaClick(e: Event) {
  const b = (e.target as HTMLElement).closest("button") as HTMLButtonElement | null;
  if (!b) return;
  if (b.dataset.tab) {
    oaUi.tab = b.dataset.tab as typeof oaUi.tab;
    if (oaUi.tab === "today") oaAct("ledger_get");
    oaRender();
    return;
  }
  if (typeof tdyAct === "function" && tdyAct(b)) return;
  switch (b.dataset.act) {
    case "close": oaClose(); return;
    case "run-now": oaAct("autopilot_run_now"); b.disabled = true; b.textContent = "Checking…"; return;
    case "start":
    case "setup": {
      const text = oaStartText(b.dataset.sys || "", b.dataset.act === "setup" ? null : Number(b.dataset.i || 0));
      if (!text) return;
      oaClose();
      if (text === "@open:ai-accounts") { if (typeof acctOpen === "function") acctOpen(); return; }
      submitText(text, false);
      return;
    }
    case "run-job":
      oaAct("office_playbook_run", { name: b.dataset.name || "" });
      oaClose();
      return;
  }
}

function oaChange(e: Event) {
  const t = e.target as HTMLInputElement;
  if (typeof tdyRate === "function" && tdyRate(t)) return;
  const key = t.dataset.set;
  if (!key) return;
  const value = t.type === "checkbox" ? t.checked : Math.max(3, Math.min(240, Number(t.value) || 10));
  if (oaUi.data) oaUi.data.autopilot.settings[key] = value;
  oaAct("autopilot_set", { changes: { [key]: value } });
}

function oaHandle(m: any) {
  switch (m?.type) {
    case "hello":
      oaHeaderButton();
      break;
    case "automations":
      oaUi.data = { groups: m.groups || [], systems: m.systems || [], autopilot: m.autopilot || { settings: {}, log: [], drafts: 0 },
        playbooks: m.playbooks || [], batches: m.batches || [] };
      oaRender();
      { const rb = document.querySelector<HTMLButtonElement>('#autoSheet [data-act="run-now"]');
        if (rb) { rb.disabled = false; rb.textContent = "Run autopilot now"; } }
      break;
    case "office":
      if (document.getElementById("autoSheet")?.hidden === false) oaAct("automations_get");
      break;
  }
}
