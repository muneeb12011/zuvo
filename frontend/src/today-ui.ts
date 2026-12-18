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

/** "First time 48 s, now 6 s" / "48 s → 6 s" / "2 min → 20 s" -> [first, now] in seconds, or null. */
function tdySpeed(text: string): [number, number] | null {
  const parts = [...String(text || "").matchAll(/(\d+(?:\.\d+)?)\s*(s|sec|min|m)\b/gi)].map((x) => Number(x[1]) * (/^m/i.test(x[2]) ? 60 : 1));
  return parts.length >= 2 && parts[0] > 0 && parts[1] > 0 && parts[1] < parts[0] ? [parts[0], parts[1]] : null;
}

function tdyHead(d: TdyLedger): string {
  const m = d.money;
  const jobs = `${d.done_count} job${d.done_count === 1 ? "" : "s"}`;
  const saved = d.saved_worth ? `${m.symbol} ${tdyNum(d.saved_worth)}` : d.saved_minutes ? `${d.saved_minutes} min` : "";
  if (!d.done_count) return `Nothing done yet today. <em>Ask me for something</em> and it lands here with its receipt.`;
  return `Zuvo did <em>${tdyEsc(jobs)}</em> today${saved ? ` and saved you <em>${tdyEsc(saved)}</em>` : ""}.`;
}

function tdyBody(d: TdyLedger): string {
  const m = d.money;
  const tile = (v: string, label: string, tone = "") => `<div class="zp-stat ${tone}"><b>${tdyEsc(v)}</b><span>${tdyEsc(label)}</span></div>`;
  const waitN = d.waiting.reduce((a, w) => a + w.count, 0);
  const owed = Number(m.owed_invoices || 0) + Number(m.owed_khata || 0);
  const saved = d.saved_worth ? `${m.symbol} ${tdyNum(d.saved_worth)}` : `${d.saved_minutes} min`;
  const stats = `<div class="zp-stats">${tile(String(d.done_count), "jobs done today")}${tile(saved, d.saved_worth ? `saved (${d.saved_minutes} min of work)` : "of work saved (estimate)", d.saved_minutes ? "ok" : "")}${tile(String(waitN), "waiting for you", waitN ? "warn" : "")}${tile(`${m.symbol} ${tdyNum(String(owed))}`, "owed to you")}</div>`;
  const waiting = d.waiting.length
    ? d.waiting.map((w, i) => `<div class="zp-row tdy-wait"><span class="tdy-count">${Number(w.count) || 1}</span><div><b>${tdyEsc(w.text)}</b><span>Needs your OK</span></div><button type="button" data-act="tdy-say" data-i="${i}" class="zp-primary">Show</button></div>`).join("")
    : `<div class="zp-empty tdy-clear"><b>All clear.</b><span>Drafts to approve, leads in review and payments due show up here.</span></div>`;
  const done = d.done.length
    ? `<ol class="zp-log">${d.done.map((j) => `<li class="${j.failed ? "alert" : ""}"><time>${tdyEsc(j.when)}</time><span>${tdyEsc(j.goal || "A task")}${TDY_CHECK[j.check] ? ` <em>${tdyEsc(TDY_CHECK[j.check])}</em>` : ""}${j.can_undo ? ` <em class="tdy-undo">can undo</em>` : ""}</span></li>`).join("")}</ol>`
    : `<div class="zp-empty"><b>No jobs yet today.</b><span>Ask me for something and it shows here with its receipt.</span></div>`;
  const line = (label: string, sub: string, amount: string, extra = "") =>
    `<div class="tdy-line"><div class="tdy-label"><b>${tdyEsc(label)}</b>${sub ? `<span>${tdyEsc(sub)}</span>` : ""}</div><i aria-hidden="true"></i>${extra}<b class="tdy-amt">${tdyEsc(m.symbol)} ${tdyNum(amount)}</b></div>`;
  const money = [
    Number(m.sales_today) ? line("Sales today", `${m.sales_count} sale${m.sales_count === 1 ? "" : "s"}`, m.sales_today) : "",
    Number(m.owed_invoices) ? line("Owed on invoices", "", m.owed_invoices) : "",
    Number(m.owed_khata) ? line("Udhaar in the khata", `${m.khata_people} ${m.khata_people === 1 ? "person" : "people"}`, m.owed_khata, `<button type="button" data-act="tdy-remind">Remind them</button>`) : "",
  ].join("") || `<p class="zp-hint">No sales or udhaar recorded yet. Say “Ali ke 5000 likh do” to start the khata.</p>`;
  const rate = `<label class="zp-field tdy-rate">My hour is worth <input type="text" inputmode="numeric" data-rate placeholder="1500" value="${tdyEsc(d.hourly_rate)}"> ${tdyEsc(m.symbol)}, to count time saved as money</label>`;
  const best = d.learned.best;
  const sp = best ? tdySpeed(best.speed) : null;
  const bar = sp ? `<div class="tdy-speed"><div class="tdy-track"><i style="width:${Math.max(4, Math.round((sp[1] / sp[0]) * 100))}%"></i></div><b>${Math.max(2, Math.round(sp[0] / sp[1]))}× faster</b></div>` : "";
  const bestHtml = best ? `<div class="tdy-best"><b>${tdyEsc(best.name)}</b><span>${tdyEsc(best.speed)}</span>${bar}</div>` : "";
  const learned = `<p class="zp-hint">${d.learned.skills} learned task${d.learned.skills === 1 ? "" : "s"}${d.learned.new_today ? `, ${d.learned.new_today} new today` : ""}. Each one gets faster every time it runs.</p>${bestHtml}`;
  return `${stats}<div class="tdy-cols"><div class="tdy-col">
<section class="zp-group"><h3>Waiting for you</h3>${waiting}</section>
<section class="zp-group"><h3>Done today</h3>${done}</section></div>
<div class="tdy-col"><section class="zp-group tdy-money"><h3>Money</h3><div class="tdy-card">${money}${rate}</div></section>
<section class="zp-group"><h3>Getting faster</h3><div class="tdy-card">${learned}</div></section></div></div>`;
}

/** The Today tab's HTML for the Office & Automation page (automations-ui.ts calls this). */
function tdyHtml(): string {
  const d = tdyUi.data;
  if (!d) return `<p class="zp-hint">Loading…</p>`;
  return `<div class="tdy-hero"><span class="tdy-date">Aaj ka hisaab · ${tdyEsc(d.date)}</span><p class="tdy-head">${tdyHead(d)}</p></div>${tdyBody(d)}`;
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
