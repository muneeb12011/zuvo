/**
 * The update screen: "Updating Zuvo, one moment" while a hot patch goes in, and the "Update ready" bar.
 * Backend: hotpatch.py (update_view, loop, restart_backend) and main.py (hello, action hotpatch_apply_now).
 *
 * Events {type: "update", phase}:
 *   finishing    a patch was swapped in at this start and is on its short trial: show the screen
 *   done         the trial passed: "Updated", then close
 *   rolled_back  it didn't work on this PC and the old version is back: say so, then close
 *   ready        a patch is downloaded: the bar with Apply now / Later
 *   applying     Apply now was pressed: show the screen; the backend restarts and the HUD reloads once
 *   idle         nothing to show (text, if any, is a short note)
 *
 * The screen state lives in sessionStorage, so it survives the backend going away during a restart and the HUD
 * reload that picks up new HUD files.
 *
 * Plain script like proof-ui.ts: no import/export, every top-level name starts with `upd`, and it calls
 * renderer.ts's `send`/`addMsg` only inside functions. renderer.ts calls updHandle() for every message and
 * updSocket() when the connection opens or closes.
 */

interface UpdMsg { type: string; phase: string; patch?: number; notes?: string; text?: string; wait?: number; rolled_back?: boolean }
interface UpdSaved { phase: "finishing" | "applying"; patch: number; notes: string; since: number; reloaded?: boolean; wait?: number }

const UPD_KEY = "zuvo.update";
const UPD_LATER_KEY = "zuvo.update.later";
const UPD_HIDE_AFTER_MS = 20000; // "Keep using Zuvo" appears after this
const UPD_SILENT_MS = 8000; // after a reconnect, how long to wait for the backend to say what happened

let updEl: { root: HTMLElement; title: HTMLElement; line: HTMLElement; notes: HTMLElement; bar: HTMLElement; hide: HTMLButtonElement } | null = null;
let updBarEl: HTMLElement | null = null;
let updTimers: number[] = [];
let updSilentTimer: number | null = null;

// sessionStorage keeps the screen through a HUD reload. It can be missing or throw (a locked-down page, tests), so
// every use goes through these two and falls back to memory for this page.
const updMem: Record<string, string> = {};

function updGet(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return key in updMem ? updMem[key] : null;
  }
}

function updSet(key: string, value: string | null) {
  try {
    if (value === null) window.sessionStorage.removeItem(key);
    else window.sessionStorage.setItem(key, value);
  } catch {
    if (value === null) delete updMem[key];
    else updMem[key] = value;
  }
}

function updLoad(): UpdSaved | null {
  try {
    const raw = updGet(UPD_KEY);
    return raw ? (JSON.parse(raw) as UpdSaved) : null;
  } catch {
    return null;
  }
}

function updSave(s: UpdSaved | null) {
  updSet(UPD_KEY, s ? JSON.stringify(s) : null);
}

function updClearTimers() {
  updTimers.forEach((t) => clearTimeout(t));
  updTimers = [];
}

function updBuild() {
  if (updEl) return updEl;
  const root = document.createElement("div");
  root.id = "updScreen";
  root.className = "upd-screen";
  root.hidden = true;
  root.setAttribute("role", "dialog");
  root.setAttribute("aria-modal", "true");
  root.setAttribute("aria-labelledby", "updTitle");
  root.innerHTML = `
    <div class="upd-card">
      <div class="upd-mark" aria-hidden="true"><span></span></div>
      <h2 id="updTitle" class="upd-title"></h2>
      <p class="upd-line" aria-live="polite"></p>
      <p class="upd-notes"></p>
      <div class="upd-track" aria-hidden="true"><div class="upd-fill"></div></div>
      <button type="button" class="upd-hide ghost" hidden>Keep using Zuvo</button>
    </div>`;
  document.body.appendChild(root);
  const hide = root.querySelector(".upd-hide") as HTMLButtonElement;
  hide.addEventListener("click", () => updClose());
  updEl = {
    root,
    title: root.querySelector(".upd-title") as HTMLElement,
    line: root.querySelector(".upd-line") as HTMLElement,
    notes: root.querySelector(".upd-notes") as HTMLElement,
    bar: root.querySelector(".upd-fill") as HTMLElement,
    hide,
  };
  return updEl;
}

/** Show the screen. seconds > 0 runs the progress bar over that time (it stops at 92% until the backend says done). */
function updShow(title: string, line: string, notes: string, seconds: number, state: "busy" | "ok" | "warn") {
  const u = updBuild();
  updClearTimers();
  u.root.hidden = false;
  u.root.dataset.state = state;
  u.title.textContent = title;
  u.line.textContent = line;
  u.notes.textContent = notes;
  u.notes.hidden = !notes;
  u.hide.hidden = true;
  u.bar.style.transition = "none";
  u.bar.style.width = state === "busy" ? "4%" : "100%";
  if (state === "busy") {
    void u.bar.offsetWidth; // restart the transition
    u.bar.style.transition = `width ${Math.max(3, seconds)}s cubic-bezier(.2,.7,.3,1)`;
    u.bar.style.width = "92%";
    updTimers.push(window.setTimeout(() => { u.hide.hidden = false; }, UPD_HIDE_AFTER_MS));
    updTimers.push(window.setTimeout(() => {
      u.line.textContent = "Taking a little longer than usual. Zuvo is still checking the new version.";
    }, (Math.max(30, seconds) + 30) * 1000));
  }
}

function updClose() {
  updClearTimers();
  if (updEl) updEl.root.hidden = true;
  updSave(null);
}

function updFinish(title: string, line: string, notes: string, state: "ok" | "warn", closeAfterMs: number) {
  updSave(null);
  updShow(title, line, notes, 0, state);
  const u = updBuild();
  u.hide.textContent = "Close";
  u.hide.hidden = false;
  updTimers.push(window.setTimeout(() => { updClose(); u.hide.textContent = "Keep using Zuvo"; }, closeAfterMs));
}

function updShowBar(m: UpdMsg) {
  const patch = Number(m.patch || 0);
  if (!m.text && updGet(UPD_LATER_KEY) === String(patch)) return; // "Later" for this patch, this session
  if (!updBarEl) {
    updBarEl = document.createElement("div");
    updBarEl.id = "updBar";
    updBarEl.className = "upd-bar";
    updBarEl.setAttribute("role", "status");
    updBarEl.innerHTML = `
      <span class="upd-dot" aria-hidden="true"></span>
      <span class="upd-bar-text"></span>
      <button type="button" class="upd-now">Apply now</button>
      <button type="button" class="upd-later ghost">Later</button>`;
    document.body.appendChild(updBarEl);
    (updBarEl.querySelector(".upd-now") as HTMLButtonElement).addEventListener("click", () => {
      send({ type: "action", name: "hotpatch_apply_now", args: {} });
    });
    (updBarEl.querySelector(".upd-later") as HTMLButtonElement).addEventListener("click", () => {
      updSet(UPD_LATER_KEY, updBarEl?.dataset.patch || "");
      updHideBar();
    });
  }
  updBarEl.dataset.patch = String(patch);
  const what = m.notes ? `: ${m.notes}` : "";
  (updBarEl.querySelector(".upd-bar-text") as HTMLElement).textContent =
    m.text || `Update ready${what}. Applying it takes about 30 seconds.`;
  updBarEl.hidden = false;
}

function updHideBar() {
  if (updBarEl) updBarEl.hidden = true;
}

function updHandle(m: any) {
  if (!m || m.type !== "update") return;
  const msg = m as UpdMsg;
  if (updSilentTimer !== null) { clearTimeout(updSilentTimer); updSilentTimer = null; }
  const patch = Number(msg.patch || 0);
  const notes = String(msg.notes || "");
  const saved = updLoad();
  switch (msg.phase) {
    case "finishing": {
      updHideBar();
      // The patch was put in by a restart that "Apply now" asked for: reload once so the HUD runs its new files too.
      if (saved?.phase === "applying" && !saved.reloaded) {
        updSave({ ...saved, phase: "finishing", reloaded: true, wait: msg.wait });
        location.reload();
        return;
      }
      updSave({ phase: "finishing", patch, notes, since: saved?.since || Date.now(), reloaded: true, wait: msg.wait });
      if (msg.rolled_back) {
        updShow("Updating Zuvo", "One moment. Zuvo is putting the previous version back.", "", 20, "busy");
      } else {
        const left = Math.max(5, (msg.wait || 25) - (Date.now() - (saved?.since || Date.now())) / 1000);
        updShow("Updating Zuvo", "One moment. Zuvo is checking the new version works on this PC.", notes, left, "busy");
      }
      break;
    }
    case "applying":
      updHideBar();
      updSave({ phase: "applying", patch, notes, since: Date.now() });
      updShow("Updating Zuvo", "One moment. Zuvo is restarting itself to put the update in.", notes, 30, "busy");
      break;
    case "done":
      updFinish("Zuvo is updated", patch ? `Update ${patch} is in and working.` : "The update is in and working.", notes, "ok", 4000);
      break;
    case "rolled_back":
      updFinish("Back on the previous version",
        "That update didn't work on this PC, so Zuvo put the previous version back. Everything works as before.",
        "", "warn", 8000);
      break;
    case "ready":
      if (saved?.phase === "applying") {
        // The restart happened but the patch didn't go in (it applies at the next start instead).
        updFinish("Update not applied yet", "It couldn't go in right now. It will apply next time Zuvo starts.", "", "warn", 6000);
      }
      updShowBar(msg);
      break;
    default: // idle
      updHideBar();
      if (msg.text) addMsg("notice", msg.text);
  }
}

/** renderer.ts: the connection to the backend opened (true) or closed (false). */
function updSocket(open: boolean) {
  const saved = updLoad();
  if (!saved) return;
  if (!open) {
    if (saved.phase === "applying" && updEl && !updEl.root.hidden) {
      updEl.line.textContent = "Restarting. This window comes back by itself in a few seconds.";
    }
    return;
  }
  // Back online. The backend says what happened within a moment; if it says nothing, the update finished while
  // nobody was looking (or never started), so close the screen honestly instead of spinning forever.
  if (updSilentTimer !== null) clearTimeout(updSilentTimer);
  updSilentTimer = window.setTimeout(() => {
    updSilentTimer = null;
    const s = updLoad();
    if (!s) return;
    if (s.phase === "applying") {
      updFinish("Update not applied yet", "It couldn't go in right now. It will apply next time Zuvo starts.", "", "warn", 6000);
    } else {
      updFinish("Zuvo is updated", s.patch ? `Update ${s.patch} is in and working.` : "The update is in and working.", s.notes, "ok", 4000);
    }
  }, UPD_SILENT_MS);
}

/** A page load in the middle of an update (the HUD reload, or the renderer watchdog): put the screen straight back. */
function updRestore() {
  const s = updLoad();
  if (!s) return;
  if (Date.now() - s.since > 10 * 60000) { updSave(null); return; } // stale: something went wrong long ago
  updShow("Updating Zuvo", s.phase === "applying"
    ? "One moment. Zuvo is restarting itself to put the update in."
    : "One moment. Zuvo is checking the new version works on this PC.", s.notes, s.wait || 25, "busy");
}

updRestore();
