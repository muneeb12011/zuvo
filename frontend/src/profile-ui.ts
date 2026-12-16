/**
 * "About you": the profile Zuvo keeps about the person he works for (backend: user_profile.py).
 *
 * One editor, used twice: as step 2 of the setup wizard (#obProfile) and under Settings > About you
 * (#profileEditor). It asks what kind of work you do (a list of fields, so Zuvo never assumes everyone is a software
 * developer), how comfortable you are with computers, who you are in your own words, what you're working on, your
 * everyday apps, what you want help with, and how Zuvo should talk to you. The app and help-with suggestions follow
 * the field you pick. Apps and focus are chips: tap a suggestion, or type your own and press Enter.
 *
 * Installs from before the field question get a one-time card in the conversation (profileNudge).
 *
 * Like lessons-ui.ts it is a plain script: no import/export, and every top-level name starts with `profile` so
 * nothing collides with renderer.ts.
 */

interface ProfileField { id: string; label: string; hint: string; goals: string[]; tools: string[] }

interface ProfileView {
  field?: string;
  level?: string;
  experience?: string;
  purpose?: string[];
  fields?: ProfileField[];
  levels?: { id: string; label: string }[];
  experiences?: { id: string; label: string }[];
  purpose_suggestions?: string[];
  role: string;
  work: string;
  stack: string[];
  focus: string[];
  tone: string;
  about: string;
  name?: string;
  call_me?: string;
  city?: string;
  tones?: { id: string; label: string; hint: string }[];
  focus_suggestions?: string[];
  stack_suggestions?: string[];
  role_suggestions?: string[];
}

interface ProfileEditor {
  fill(p: ProfileView): void;
  collect(): { field: string; level: string; experience: string; purpose: string[]; role: string; work: string; stack: string[]; focus: string[]; tone: string; about: string };
  onChange(fn: () => void): void;
  focusFirst(): void;
}

function profileEl<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", text = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
}

const PROFILE_FIELDS_SHOWN = 12;  // the rest behind "More fields", so setup isn't a wall of cards

/** One segmented single choice (computer level, field experience). */
function profileSegmented(label: string, aria: string, attr: string, changed: () => void) {
  const title = profileEl("p", "obLabel", label);
  const box = profileEl("div", "segmented pfLevel");
  box.setAttribute("role", "radiogroup");
  box.setAttribute("aria-label", aria);
  let value = "";
  let options: { id: string; label: string }[] = [];
  const render = () => {
    box.replaceChildren(
      ...options.map((o) => {
        const b = profileEl("button", "", o.label);
        b.type = "button";
        b.dataset[attr] = o.id;
        b.setAttribute("role", "radio");
        b.setAttribute("aria-checked", String(o.id === value));
        b.addEventListener("click", () => { value = o.id === value ? "" : o.id; render(); changed(); });
        return b;
      }),
    );
  };
  return {
    nodes: [title, box],
    set(v: string, opts: { id: string; label: string }[]) { value = v; options = opts; render(); },
    get(): string { return value; },
  };
}

/** A chip picker: suggestions you tap, plus your own entries typed into a box. */
function profileChips(label: string, placeholder: string, changed: () => void) {
  const wrap = profileEl("div", "pfChips");
  wrap.appendChild(profileEl("p", "obLabel", label));
  const list = profileEl("div", "pfChipList");
  const input = profileEl("input", "pfChipInput");
  input.type = "text";
  input.maxLength = 40;
  input.placeholder = placeholder;
  input.autocomplete = "off";
  wrap.append(list, input);

  let chosen: string[] = [];
  let suggestions: string[] = [];

  const render = () => {
    const extra = chosen.filter((c) => !suggestions.some((s) => s.toLowerCase() === c.toLowerCase()));
    list.replaceChildren(
      ...[...suggestions, ...extra].map((item) => {
        const on = chosen.some((c) => c.toLowerCase() === item.toLowerCase());
        const b = profileEl("button", "pfChip", item);
        b.type = "button";
        b.setAttribute("aria-pressed", String(on));
        b.addEventListener("click", () => {
          chosen = on ? chosen.filter((c) => c.toLowerCase() !== item.toLowerCase()) : [...chosen, item];
          render();
          changed();
        });
        return b;
      }),
    );
  };
  const addTyped = () => {
    const parts = input.value.split(/[,;]+/).map((s) => s.trim()).filter(Boolean);
    for (const p of parts) if (!chosen.some((c) => c.toLowerCase() === p.toLowerCase())) chosen.push(p.slice(0, 40));
    input.value = "";
    if (parts.length) { render(); changed(); }
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); addTyped(); }
  });
  input.addEventListener("blur", addTyped);

  return {
    root: wrap,
    set(values: string[], sugg: string[]) { chosen = [...values]; suggestions = sugg; render(); },
    get(): string[] { addTyped(); return [...chosen]; },
  };
}

function profileMakeEditor(host: HTMLElement): ProfileEditor {
  const listeners: (() => void)[] = [];
  const changed = () => listeners.forEach((fn) => fn());
  host.replaceChildren();

  // What kind of work: a grid of options. Picking one swaps the app and help-with suggestions for that field.
  const fieldLabel = profileEl("p", "obLabel", "What kind of work do you do?");
  const fieldGrid = profileEl("div", "pfFields");
  fieldGrid.setAttribute("role", "radiogroup");
  fieldGrid.setAttribute("aria-label", "What kind of work you do");
  let fieldValue = "";
  let fieldsOpen = false;
  let fields: ProfileField[] = [];
  let baseFocus: string[] = [];
  let baseStack: string[] = [];
  const renderFields = () => {
    const pickedIdx = fields.findIndex((f) => f.id === fieldValue);
    const shown = fieldsOpen ? fields : fields.filter((f, i) =>
      i < PROFILE_FIELDS_SHOWN - 1 || f.id === "other" || i === pickedIdx);
    const more = fields.length - shown.length;
    const cards = shown.map((f) => {
        const b = profileEl("button", "pfFieldCard");
        b.type = "button";
        b.dataset.field = f.id;
        b.setAttribute("role", "radio");
        b.setAttribute("aria-checked", String(f.id === fieldValue));
        b.append(profileEl("b", "", f.label), profileEl("span", "", f.hint));
        b.addEventListener("click", () => {
          fieldValue = f.id === fieldValue ? "" : f.id;
          const picked = fields.find((x) => x.id === fieldValue);
          stack.set(stack.get(), picked ? picked.tools : baseStack);
          focus.set(focus.get(), picked ? picked.goals : baseFocus);
          renderFields();
          changed();
        });
        return b;
      });
    if (more > 0 || fieldsOpen) {
      const t = profileEl("button", "pfFieldMore", fieldsOpen ? "Fewer" : `More fields (${more})`);
      t.type = "button";
      t.addEventListener("click", () => { fieldsOpen = !fieldsOpen; renderFields(); });
      cards.push(t);
    }
    fieldGrid.replaceChildren(...cards);
  };

  const levelLabel = profileEl("p", "obLabel", "How comfortable are you with computers?");
  const level = profileEl("div", "segmented pfLevel");
  level.setAttribute("role", "radiogroup");
  level.setAttribute("aria-label", "How comfortable you are with computers");
  let levelValue = "";
  let levels: { id: string; label: string }[] = [];
  const renderLevel = () => {
    level.replaceChildren(
      ...levels.map((l) => {
        const b = profileEl("button", "", l.label);
        b.type = "button";
        b.dataset.level = l.id;
        b.setAttribute("role", "radio");
        b.setAttribute("aria-checked", String(l.id === levelValue));
        b.addEventListener("click", () => { levelValue = l.id; renderLevel(); changed(); });
        return b;
      }),
    );
  };

  const experience = profileSegmented("How experienced are you in your field?", "Experience in your field", "experience", changed);
  const purpose = profileChips("What brings you to Zuvo?", "or say it in your own words and press Enter", changed);

  const roleField = profileEl("label", "field pfField pfRole");
  roleField.appendChild(profileEl("span", "", "In your own words, I'm a"));
  const role = profileEl("input");
  role.type = "text";
  role.maxLength = 120;
  role.placeholder = "e.g. shop owner in Lahore, second-year BBA student, primary school teacher";
  role.autocomplete = "off";
  const roleList = profileEl("datalist");
  roleList.id = `${host.id}Roles`;
  role.setAttribute("list", roleList.id);
  roleField.append(role, roleList);

  const workLabel = profileEl("p", "obLabel", "What are you working on right now?");
  const work = profileEl("textarea", "pfText");
  work.maxLength = 400;
  work.rows = 2;
  work.placeholder = "e.g. Getting more customers for my shop, finishing my thesis, organising this term's lessons";

  const stack = profileChips("Apps and tools you use every day", "add your own and press Enter", changed);
  const focus = profileChips("What should I help with most?", "add your own and press Enter", changed);

  const toneLabel = profileEl("p", "obLabel", "How should I talk to you?");
  const tone = profileEl("div", "segmented pfTone");
  tone.setAttribute("role", "radiogroup");
  tone.setAttribute("aria-label", "How Zuvo talks to you");
  const toneHint = profileEl("p", "hint pfToneHint");
  let toneValue = "friendly";
  let tones: { id: string; label: string; hint: string }[] = [];
  const renderTone = () => {
    tone.replaceChildren(
      ...tones.map((t) => {
        const b = profileEl("button", "", t.label);
        b.type = "button";
        b.setAttribute("role", "radio");
        b.setAttribute("aria-checked", String(t.id === toneValue));
        b.addEventListener("click", () => { toneValue = t.id; renderTone(); changed(); });
        return b;
      }),
    );
    toneHint.textContent = tones.find((t) => t.id === toneValue)?.hint ?? "";
  };

  const aboutLabel = profileEl("p", "obLabel", "Anything else I should always keep in mind?");
  const about = profileEl("textarea", "pfText");
  about.maxLength = 600;
  about.rows = 2;
  about.placeholder = "e.g. I write in a casual tone, I'm in Pakistan (PKT), never post anything without showing me first";

  host.append(fieldLabel, fieldGrid, levelLabel, level, ...experience.nodes, purpose.root, roleField, workLabel, work, stack.root, focus.root, toneLabel, tone,
              toneHint, aboutLabel, about);
  for (const e of [role, work, about]) e.addEventListener("input", changed);

  return {
    fill(p) {
      role.value = p.role ?? "";
      work.value = p.work ?? "";
      about.value = p.about ?? "";
      roleList.replaceChildren(...(p.role_suggestions ?? []).map((r) => { const o = profileEl("option"); o.value = r; return o; }));
      fields = p.fields ?? [];
      fieldValue = p.field ?? "";
      levels = p.levels ?? [];
      levelValue = p.level ?? "";
      experience.set(p.experience ?? "", p.experiences ?? []);
      purpose.set(p.purpose ?? [], p.purpose_suggestions ?? []);
      const picked = fields.find((x) => x.id === fieldValue);
      // The general lists (no field yet) are what the backend sends when none is picked; remember them for un-picking.
      if (!picked) { baseFocus = p.focus_suggestions ?? []; baseStack = p.stack_suggestions ?? []; }
      else if (!baseFocus.length) { baseFocus = p.focus_suggestions ?? []; baseStack = p.stack_suggestions ?? []; }
      stack.set(p.stack ?? [], picked ? picked.tools : p.stack_suggestions ?? []);
      focus.set(p.focus ?? [], picked ? picked.goals : p.focus_suggestions ?? []);
      renderFields();
      renderLevel();
      tones = p.tones ?? [];
      toneValue = p.tone || "friendly";
      renderTone();
    },
    collect() {
      return {
        field: fieldValue,
        level: levelValue,
        experience: experience.get(),
        purpose: purpose.get(),
        role: role.value.trim(),
        work: work.value.trim(),
        stack: stack.get(),
        focus: focus.get(),
        tone: toneValue,
        about: about.value.trim(),
      };
    },
    onChange(fn) { listeners.push(fn); },
    focusFirst() { (fieldGrid.querySelector("button") as HTMLButtonElement | null ?? role).focus(); },
  };
}

let profileWizard: ProfileEditor | null = null;
let profileSettings: ProfileEditor | null = null;

function profileInit() {
  const ob = document.getElementById("obProfile");
  if (ob && !profileWizard) profileWizard = profileMakeEditor(ob);
  const st = document.getElementById("profileEditor");
  if (st && !profileSettings) {
    profileSettings = profileMakeEditor(st);
    const save = document.getElementById("profileSave") as HTMLButtonElement | null;
    const msg = document.getElementById("profileMsg");
    profileSettings.onChange(() => { if (save) save.disabled = false; if (msg) msg.textContent = ""; });
    save?.addEventListener("click", () => {
      if (!profileSettings) return;
      hudAction("profile_save", { values: profileSettings.collect() });
      save.disabled = true;
      if (msg) msg.textContent = "Saved. I'll use this from now on.";
    });
  }
}

// ---------------------------------------------------------------- the one-time "what do you do?" card

const PROFILE_NUDGE_KEY = "zuvo.fieldNudge";

/** Installs from before the field question: ask once, in the conversation, so Zuvo stops guessing. One tap saves. */
function profileNudge(p: ProfileView) {
  if (p.field || !(p.fields ?? []).length || document.getElementById("pfNudge")) return;
  if (document.body.classList.contains("onboard-open")) return;  // the setup asks it anyway
  try {
    const later = Number(localStorage.getItem(PROFILE_NUDGE_KEY) || 0);
    if (later && Date.now() < later) return;
  } catch { /* storage unavailable: ask this time */ }
  const stream = document.getElementById("stream");
  if (!stream) return;
  const card = profileEl("div", "pfNudge");
  card.id = "pfNudge";
  card.setAttribute("role", "group");
  card.setAttribute("aria-label", "What kind of work do you do?");
  card.append(
    profileEl("b", "", "What kind of work do you do?"),
    profileEl("p", "", "So I suggest the right things and stop guessing. Your feeds and tips will follow it."),
  );
  const grid = profileEl("div", "pfFields pfNudgeGrid");
  const all = p.fields ?? [];
  all.forEach((f, i) => {
    const b = profileEl("button", "pfFieldCard");
    if (i >= PROFILE_FIELDS_SHOWN - 1 && f.id !== "other") b.hidden = true;
    b.type = "button";
    b.dataset.field = f.id;
    b.append(profileEl("b", "", f.label), profileEl("span", "", f.hint));
    b.addEventListener("click", () => {
      hudAction("profile_save", { values: { field: f.id } });
      card.replaceChildren(profileEl("p", "", `Got it: ${f.label}. You can add more under Settings, About you.`));
      setTimeout(() => card.remove(), 5000);
    });
    grid.appendChild(b);
  });
  const hiddenCount = grid.querySelectorAll(".pfFieldCard[hidden]").length;
  if (hiddenCount) {
    const more = profileEl("button", "pfFieldMore", `More fields (${hiddenCount})`);
    more.type = "button";
    more.addEventListener("click", () => {
      grid.querySelectorAll<HTMLElement>(".pfFieldCard[hidden]").forEach((c) => (c.hidden = false));
      more.remove();
    });
    grid.appendChild(more);
  }
  const later = profileEl("button", "obLink", "Not now");
  later.type = "button";
  later.addEventListener("click", () => {
    try { localStorage.setItem(PROFILE_NUDGE_KEY, String(Date.now() + 7 * 864e5)); } catch { /* fine */ }
    card.remove();
  });
  card.append(grid, later);
  stream.appendChild(card);
}

/** Called by the renderer whenever the backend sends the profile (hello, setup state, or after a change). */
function renderProfile(p?: ProfileView) {
  if (!p) return;
  profileInit();
  if (p.field) { const c = document.getElementById("pfNudge"); if (c?.querySelector(".pfFields")) c.remove(); }
  else setTimeout(() => profileNudge(p), 1500);  // after the hello settles and the setup wizard (if any) opens
  // The wizard is filled once, when it opens (profileWizardFill), so a reply arriving mid-typing can't wipe it.
  // Don't overwrite what someone is in the middle of typing in Settings.
  const st = document.getElementById("profileEditor");
  if (profileSettings && !(st && st.contains(document.activeElement))) {
    profileSettings.fill(p);
    const save = document.getElementById("profileSave") as HTMLButtonElement | null;
    if (save) save.disabled = true;
  }
}

/** Fill the wizard's step from the saved profile; called when the wizard opens. */
function profileWizardFill(p?: ProfileView) {
  profileInit();
  if (p) profileWizard?.fill(p);
}

/** The wizard's answers, for setup_save. */
function profileWizardValues() {
  profileInit();
  return profileWizard ? profileWizard.collect() : null;
}

function profileWizardFocus() {
  profileWizard?.focusFirst();
}
