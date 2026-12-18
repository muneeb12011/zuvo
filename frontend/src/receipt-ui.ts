/**
 * Receipts under the reply: what Zuvo did for this request, whether it was checked, the screen before and after,
 * and Undo all / Copy summary. Backend: receipts.py (built at the end of every request that did something) and
 * main.py (actions receipt_undo, receipt_share, receipts_list).
 *
 * Events: {type: "receipt", receipt}, {type: "receipt_undone", id}, {type: "receipt_share", id, text}.
 *
 * Plain script like update-ui.ts: no import/export, every top-level name starts with `rcp`, and it calls
 * renderer.ts's `send`/`addMsg` only inside functions. renderer.ts calls rcpHandle() for every message.
 */

interface RcpStep { label: string; ok: boolean; changed: boolean }
interface RcpCheck { state: "checked" | "failed" | "unsure" | "not_checked"; reason: string }
interface Receipt {
  id: string; goal: string; status: string; seconds: number; steps: RcpStep[]; more_steps: number; changed: number;
  failed: number; can_undo: boolean; check: RcpCheck; before?: string; after?: string; model_calls: number; when: string;
}

const RCP_CHECK_WORDS: Record<RcpCheck["state"], string> = {
  checked: "Checked: done",
  failed: "Checked: not done",
  unsure: "Checked: not sure",
  not_checked: "Not checked",
};

function rcpEl<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, text = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
}

function rcpCard(r: Receipt): HTMLElement {
  const card = rcpEl("div", "msg receipt");
  card.dataset.receipt = r.id;
  const head = rcpEl("div", "rcp-head");
  head.appendChild(rcpEl("span", `rcp-badge rcp-${r.check.state}`, RCP_CHECK_WORDS[r.check.state]));
  const parts = [`${Math.round(r.seconds)} s`, `${r.steps.length + r.more_steps} steps`];
  if (r.changed) parts.push(`${r.changed} changed`);
  if (r.failed) parts.push(`${r.failed} failed`);
  if (r.model_calls === 0) parts.push("no AI calls");
  head.appendChild(rcpEl("span", "rcp-meta", parts.join(" · ")));
  card.appendChild(head);
  if (r.check.reason) card.appendChild(rcpEl("div", "rcp-reason", r.check.reason));

  if (r.before || r.after) {
    const shots = rcpEl("div", "rcp-shots");
    for (const [label, b64] of [["Before", r.before], ["After", r.after]] as const) {
      if (!b64) continue;
      const fig = rcpEl("figure", "rcp-shot");
      const img = rcpEl("img", "");
      img.src = `data:image/jpeg;base64,${b64}`;
      img.alt = `${label}: the screen ${label === "Before" ? "before Zuvo started" : "when Zuvo finished"}`;
      fig.appendChild(img);
      fig.appendChild(rcpEl("figcaption", "", label));
      shots.appendChild(fig);
    }
    card.appendChild(shots);
  }

  const details = rcpEl("details", "rcp-steps");
  details.appendChild(rcpEl("summary", "", "What I did"));
  const ol = rcpEl("ol", "");
  for (const s of r.steps) {
    const li = rcpEl("li", s.ok ? (s.changed ? "rcp-changed" : "") : "rcp-failed", s.label);
    li.dir = "auto";
    ol.appendChild(li);
  }
  if (r.more_steps) ol.appendChild(rcpEl("li", "rcp-more", `and ${r.more_steps} more`));
  details.appendChild(ol);
  card.appendChild(details);

  const actions = rcpEl("div", "rcp-actions");
  if (r.can_undo) {
    const undo = rcpEl("button", "rcp-undo", "Undo all");
    undo.type = "button";
    undo.title = "Reverse everything this task changed, newest first";
    undo.addEventListener("click", () => {
      undo.disabled = true;
      undo.textContent = "Undoing…";
      send({ type: "action", name: "receipt_undo", args: { id: r.id } });
    });
    actions.appendChild(undo);
  }
  const copy = rcpEl("button", "rcp-copy", "Copy summary");
  copy.type = "button";
  copy.addEventListener("click", () => send({ type: "action", name: "receipt_share", args: { id: r.id } }));
  actions.appendChild(copy);
  card.appendChild(actions);
  return card;
}

function rcpFind(id: unknown): HTMLElement | null {
  if (typeof id !== "string") return null;
  return [...document.querySelectorAll<HTMLElement>(".receipt")].find((c) => c.dataset.receipt === id) ?? null;
}

function rcpHandle(m: any) {
  if (m.type === "receipt" && m.receipt && typeof m.receipt.id === "string") {
    const stream = document.getElementById("stream");
    if (!stream || rcpFind(m.receipt.id)) return;
    stream.appendChild(rcpCard(m.receipt as Receipt));
    stream.scrollTop = stream.scrollHeight;
  } else if (m.type === "receipt_undone") {
    const card = rcpFind(m.id);
    const btn = card?.querySelector<HTMLButtonElement>(".rcp-undo");
    if (btn) { btn.textContent = "Undone"; btn.disabled = true; }
  } else if (m.type === "receipt_share") {
    const btn = rcpFind(m.id)?.querySelector<HTMLButtonElement>(".rcp-copy");
    if (!m.text) return;
    const done = () => { if (btn) { btn.textContent = "Copied"; setTimeout(() => (btn.textContent = "Copy summary"), 2000); } };
    try {
      void navigator.clipboard.writeText(String(m.text)).then(done, () => undefined);
    } catch { /* no clipboard in this window */ }
  }
}
