/**
 * Today ("Aaj ka hisaab"): the first tab of the Office & Automation page (automations-ui.ts), so the main HUD stays
 * as it is. What Zuvo did today, what waits for you, money, time saved, and learned tasks. Backend: ledger.py; WS
 * actions ledger_get, ledger_rate {value}; event {type: "ledger", ledger, open?} (also sent by the todays_ledger
 * tool, which opens the page on this tab when you ask by voice).
 *
 * Plain script like automations-ui.ts: no import/export, every top-level name starts with `tdy`, and it uses
 * renderer.ts's `send`/`submitText` and automations-ui.ts's `oaOpen`/`oaRender`/`oaClose` only inside functions.
 * renderer.ts passes every message to tdyHandle().
 * Job goals are the person's own words and pass through tdyEsc.
 */

interface TdyDone { id: string; goal: string; when: string; check: string; can_undo: boolean; failed: boolean }
interface TdyWait { kind: string; count: number; text: string; say: string }
interface TdyLedger {
  date: string; done: TdyDone[]; done_count: number; waiting: TdyWait[];
  money: { symbol: string; sales_today: string; sales_count: number; owed_invoices: string; owed_khata: string; khata_people: number };
  saved_minutes: number; saved_worth: string; hourly_rate: string;
  learned: { skills: number; new_today: number; best: { name: string; speed: string } | null };
}

const tdyUi = { data: null as TdyLedger | null };
const TDY_CHECK: Record<string, string> = { checked: "Checked", failed: "Not done", unsure: "Not sure", not_checked: "" };

function tdyEsc(s: unknown): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));
}

function tdyNum(v: string): string {
  const n = Number(v || 0);
  return isFinite(n) ? Math.round(n).toLocaleString("en-US") : "0";
}

function tdyBody(d: TdyLedger): string {
  const m = d.money;
  const tile = (v: string, label: string, tone = "") => `<div class="zp-stat ${tone}"><b>${tdyEsc(v)}</b><span>${tdyEsc(label)}</span></div>`;
  const waitN = d.waiting.reduce((a, w) => a + w.count, 0);
  const owed = Number(m.owed_invoices || 0) + Number(m.owed_khata || 0);
  const saved = d.saved_worth ? `${m.symbol} ${tdyNum(d.saved_worth)}` : `${d.saved_minutes} min`;
  const stats = `<div class="zp-stats">${tile(String(d.done_count), "jobs done today")}${tile(saved, d.saved_worth ? `saved (${d.saved_minutes} min of work)` : "of work saved (estimate)", d.saved_minutes ? "ok" : "")}${tile(String(waitN), "waiting for you", waitN ? "warn" : "")}${tile(`${m.symbol} ${tdyNum(String(owed))}`, "owed to you")}</div>`;
  const rate = `<label class="zp-field">My hour is worth <input type="text" inputmode="numeric" data-rate placeholder="e.g. 1500" value="${tdyEsc(d.hourly_rate)}"> ${tdyEsc(m.symbol)}, to show time saved in money</label>`;
  const waiting = d.waiting.length
    ? d.waiting.map((w, i) => `<div class="zp-row"><div><b>${tdyEsc(w.text)}</b></div><button type="button" data-act="tdy-say" data-i="${i}" class="zp-primary">Show</button></div>`).join("")
    : `<div class="zp-empty"><b>Nothing is waiting for you.</b><span>Drafts to approve, leads in review and payments due show up here.</span></div>`;
  const done = d.done.length
    ? `<ol class="zp-log">${d.done.map((j) => `<li class="${j.failed ? "alert" : ""}"><time>${tdyEsc(j.when)}</time><span>${tdyEsc(j.goal || "A task")}${TDY_CHECK[j.check] ? ` · <em>${tdyEsc(TDY_CHECK[j.check])}</em>` : ""}${j.can_undo ? " · can undo" : ""}</span></li>`).join("")}</ol>`
    : `<div class="zp-empty"><b>No jobs yet today.</b><span>Ask me for something and it shows here with its receipt.</span></div>`;
  const money = [
    Number(m.sales_today) ? `<div class="zp-row"><div><b>Sales today</b><span>${m.sales_count} sale${m.sales_count === 1 ? "" : "s"}</span></div><b>${tdyEsc(m.symbol)} ${tdyNum(m.sales_today)}</b></div>` : "",
    Number(m.owed_invoices) ? `<div class="zp-row"><div><b>Owed on invoices</b></div><b>${tdyEsc(m.symbol)} ${tdyNum(m.owed_invoices)}</b></div>` : "",
    Number(m.owed_khata) ? `<div class="zp-row"><div><b>Udhaar in the khata</b><span>${m.khata_people} ${m.khata_people === 1 ? "person" : "people"}</span></div><button type="button" data-act="tdy-remind">Remind them</button><b>${tdyEsc(m.symbol)} ${tdyNum(m.owed_khata)}</b></div>` : "",
  ].join("") || `<p class="zp-hint">No sales or udhaar recorded yet. Say “Ali ke 5000 likh do” to start the khata.</p>`;
  const best = d.learned.best ? `<div class="zp-row"><div><b>${tdyEsc(d.learned.best.name)}</b><span>${tdyEsc(d.learned.best.speed)}</span></div></div>` : "";
  const learned = `<p class="zp-hint">${d.learned.skills} learned task${d.learned.skills === 1 ? "" : "s"}${d.learned.new_today ? `, ${d.learned.new_today} new today` : ""}.</p>${best}`;
  return `${stats}${rate}<section class="zp-group"><h3>Waiting for you</h3>${waiting}</section><section class="zp-group"><h3>Done today</h3>${done}</section><section class="zp-group"><h3>Money</h3>${money}</section><section class="zp-group"><h3>Getting faster</h3>${learned}</section>`;
}

/** The Today tab's HTML for the Office & Automation page (automations-ui.ts calls this). */
function tdyHtml(): string {
  const d = tdyUi.data;
  if (!d) return `<p class="zp-hint">Loading…</p>`;
  return `<p class="zp-hint tdy-date">${tdyEsc(d.date)}. Aaj ka hisaab: what I did, what's waiting for you, and the money.</p>${tdyBody(d)}`;
}

/** Buttons and the rate box inside the Today tab (automations-ui.ts passes them here). True when handled. */
function tdyAct(b: HTMLButtonElement): boolean {
  switch (b.dataset.act) {
    case "tdy-say": {
      const w = tdyUi.data?.waiting[Number(b.dataset.i || 0)];
      if (!w) return true;
      if (typeof oaClose === "function") oaClose();
      submitText(w.say, false);
      return true;
    }
    case "tdy-remind":
      if (typeof oaClose === "function") oaClose();
      submitText("Write khata payment reminders for everyone who owes with khata_remind and show them to me before sending anything.", false);
      return true;
  }
  return false;
}

function tdyRate(t: HTMLInputElement): boolean {
  if (!t.matches("input[data-rate]")) return false;
  if (t.value.trim()) send({ type: "action", name: "ledger_rate", args: { value: t.value.trim() } });
  return true;
}

function tdyHandle(m: any) {
  switch (m?.type) {
    case "ledger":
      if (!m.ledger || !Array.isArray(m.ledger.done)) return;
      tdyUi.data = m.ledger as TdyLedger;
      if (m.open && typeof oaOpen === "function") oaOpen("today");
      else if (typeof oaRender === "function") oaRender();
      break;
    case "receipt":
    case "khata_changed": {
      const sheet = document.getElementById("autoSheet");
      if (sheet && !sheet.hidden && typeof oaUi !== "undefined" && oaUi.tab === "today") send({ type: "action", name: "ledger_get", args: {} });
      break;
    }
  }
}
