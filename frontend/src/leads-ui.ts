/**
 * Lead hunt card in the chat: how many leads were found, the pipeline (sent, applied, in review, replied), the
 * best few leads with their links, and one-click Open PDF / Excel / Google Sheet and Check replies.
 * Backend: leadbook.py + tools/leadbook_tools.py (the hunt_leads, lead_tracker and export_lead_hunt results carry
 * {type: "leads_hunt", hunt}); main.py action leads_export {hunt, kind} exports if needed and opens it.
 *
 * Plain script like receipt-ui.ts: no import/export, every top-level name starts with `ldh`, and it calls
 * renderer.ts's `send`/`submitText` only inside functions. renderer.ts calls ldhHandle() for every message.
 * Everything from the backend goes in with textContent: lead titles are text from public web pages.
 */

interface LdhLead { id: number; title: string; company: string; url: string; score: number; stage: string; location: string }
interface LdhHunt {
  id: string; made: number; asked: number; search: string; exports: Record<string, string>;
  counts: Record<string, number>; leads: LdhLead[];
}

const LDH_STAGE: Record<string, string> = {
  found: "Found", drafted: "Drafted", in_review: "In review", sent: "Sent", applied: "Applied",
  replied: "Replied", won: "Won", skipped: "Skipped",
};
const LDH_TOP = 5;

function ldhEl<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", text = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
}

function ldhFind(id: string): HTMLElement | null {
  return [...document.querySelectorAll<HTMLElement>(".leads-hunt")].find((c) => c.dataset.hunt === id) ?? null;
}

function ldhTile(value: string, label: string, tone = ""): HTMLElement {
  const t = ldhEl("div", `ldh-tile ${tone}`.trim());
  t.appendChild(ldhEl("b", "", value));
  t.appendChild(ldhEl("span", "", label));
  return t;
}

function ldhSafeUrl(u: string): string {
  return /^https:\/\//i.test(u || "") ? u : "";
}

function ldhButton(label: string, onClick: () => void, primary = false): HTMLButtonElement {
  const b = ldhEl("button", primary ? "ldh-primary" : "", label);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

function ldhCard(h: LdhHunt): HTMLElement {
  const c = h.counts || {};
  const n = (k: string) => Number(c[k] || 0);
  const card = ldhEl("div", "msg leads-hunt");
  card.dataset.hunt = h.id;
  const head = ldhEl("div", "ldh-head");
  head.appendChild(ldhEl("b", "", `${n("total")} lead${n("total") === 1 ? "" : "s"}`));
  const when = new Date((h.made || 0) * 1000);
  head.appendChild(ldhEl("span", "ldh-meta",
    [h.search ? `for “${h.search}”` : "for your profile", isNaN(when.getTime()) ? "" : when.toLocaleString()].filter(Boolean).join(" · ")));
  card.appendChild(head);

  const tiles = ldhEl("div", "ldh-tiles");
  tiles.appendChild(ldhTile(String(n("sent")), "sent"));
  tiles.appendChild(ldhTile(String(n("applied")), "applied"));
  tiles.appendChild(ldhTile(String(n("in_review")), "in review", n("in_review") ? "warn" : ""));
  tiles.appendChild(ldhTile(String(n("replied") + n("won")), "replied", n("replied") + n("won") ? "ok" : ""));
  tiles.appendChild(ldhTile(n("contacted") ? `${n("reply_rate")}%` : "–", "reply rate"));
  card.appendChild(tiles);

  const list = ldhEl("ol", "ldh-list");
  for (const l of (h.leads || []).slice(0, LDH_TOP)) {
    const li = ldhEl("li", "");
    const fit = ldhEl("span", `ldh-fit ${l.score >= 70 ? "hi" : l.score >= 50 ? "mid" : ""}`.trim(), String(Math.round(l.score || 0)));
    fit.title = "How well it fits your profile (0-100)";
    li.appendChild(fit);
    const body = ldhEl("div", "ldh-lead");
    const url = ldhSafeUrl(l.url);
    const title = url ? ldhEl("a", "", l.title || "Untitled") : ldhEl("span", "", l.title || "Untitled");
    if (url && title instanceof HTMLAnchorElement) { title.href = url; title.target = "_blank"; title.rel = "noopener noreferrer"; }
    title.dir = "auto";
    body.appendChild(title);
    body.appendChild(ldhEl("small", "", [l.company, l.location].filter(Boolean).join(" · ")));
    li.appendChild(body);
    li.appendChild(ldhEl("span", `ldh-stage ldh-${l.stage}`, LDH_STAGE[l.stage] || l.stage));
    list.appendChild(li);
  }
  if ((h.leads || []).length > LDH_TOP) list.appendChild(ldhEl("li", "ldh-more", `and ${h.leads.length - LDH_TOP} more in the file`));
  card.appendChild(list);

  const row = ldhEl("div", "ldh-actions");
  const open = (kind: string) => () => send({ type: "action", name: "leads_export", args: { hunt: h.id, kind } });
  row.appendChild(ldhButton(h.exports?.pdf ? "Open PDF" : "Save as PDF", open("pdf"), true));
  row.appendChild(ldhButton(h.exports?.excel ? "Open Excel" : "Excel", open("excel")));
  row.appendChild(ldhButton(h.exports?.sheet ? "Open Google Sheet" : "Google Sheet", open("sheet")));
  row.appendChild(ldhButton("Check replies", () => submitText("How is my latest lead hunt going? Use lead_tracker and check for replies.", false)));
  card.appendChild(row);
  return card;
}

function ldhHandle(m: any) {
  if (m?.type !== "leads_hunt" || !m.hunt || typeof m.hunt.id !== "string") return;
  const stream = document.getElementById("stream");
  if (!stream) return;
  const card = ldhCard(m.hunt as LdhHunt);
  const old = ldhFind(m.hunt.id);
  if (old) { old.replaceWith(card); return; }
  stream.appendChild(card);
  stream.scrollTop = stream.scrollHeight;
}
