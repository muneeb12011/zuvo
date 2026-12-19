/**
 * MCP servers: plug any Model Context Protocol server into Zuvo without editing integrations.json (mcp_hub.py).
 *
 * Connected tab: every server with its live state, tools, start time and call stats; Test, Reconnect, Edit, an
 * on/off switch, Remove, and a tools drawer to switch single tools off and choose when Zuvo asks first.
 * Catalog tab: curated servers (GitHub, Notion, Files, Git, Brave Search...) that need one key or folder.
 * Add your own tab: any command or URL, with env vars / headers, or a pasted "mcpServers" JSON snippet.
 * Every form can be tested before it is saved; keys never come back from the backend (a saved key shows as
 * "••••1a2b" and an empty box keeps it).
 *
 * Backend: WS actions mcp_view, mcp_test, mcp_save, mcp_enable, mcp_remove, mcp_tool, mcp_confirm, mcp_reconnect;
 * events "mcp", "mcp_test", "mcp_saved", "mcp_error".
 * Plain script like automations-ui.ts: no import/export, every top-level name starts with `mcp`, and it uses
 * renderer.ts's `send` and `bridge` only inside functions. renderer.ts passes every message to mcpHandle().
 */

interface McpField { key: string; label: string; secret: boolean; optional: boolean; kind: string; placeholder: string; help: string }
interface McpCatalog {
  id: string; name: string; group: string; blurb: string; transport: string; runtime: string; runtime_ok: boolean;
  fields: McpField[]; key_url: string; docs_url: string; installed: string;
}
interface McpTool { name: string; description: string; risk: string; on?: boolean }
interface McpRow { key: string; value: string; secret: boolean }
interface McpCustom { transport: string; url: string; command: string; args: string[]; cwd: string; env: McpRow[]; headers: McpRow[]; about?: string }
interface McpServer {
  name: string; title: string; catalog: string; transport: string; target: string; about: string; enabled: boolean;
  confirm: string; managed: string; runtime: string; runtime_ok: boolean; secrets: { key: string; hint: string }[];
  values: Record<string, string>; tools_list: McpTool[]; status: string; tools: number; offered: number; ms: number;
  server: string; version: string; error: string; hint: string; custom?: McpCustom;
  stats: { calls: number; errors: number; restarts: number; avg_ms: number; last: number };
}
interface McpView { servers: McpServer[]; catalog: McpCatalog[]; groups: string[]; runtimes: Record<string, boolean>; vault: string; error: string }
interface McpForm {
  mode: "catalog" | "custom"; catalog: string; name: string; editing: boolean;
  values: Record<string, string>; custom: McpCustom; confirm: string; testId: string;
}

const mcpUi = {
  data: null as McpView | null,
  tab: "connected" as "connected" | "catalog" | "custom",
  form: null as McpForm | null,
  open: "" as string,          // server whose tools drawer is open
  toolFilter: "",
  busy: {} as Record<string, string>,   // server -> what it is doing ("test", "save", ...)
  results: {} as Record<string, any>,   // test results by form id or "saved:<name>"
  note: "" as string,
};

const MCP_ICONS: Record<string, string> = {
  github: "M9 19c-4 1.5-4-2-6-2.5M15 21v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1-.3-3.4 1.3a11.6 11.6 0 0 0-6 0C6.8 2.8 5.8 3.1 5.8 3.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4.4 9.5c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2V21",
  git: "M6 3v12M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6M18 9a9 9 0 0 1-9 9",
  context7: "M4 5h7a2 2 0 0 1 2 2v12a2 2 0 0 0-2-2H4zM20 5h-7a2 2 0 0 0-2 2v12a2 2 0 0 1 2-2h7z",
  files: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  fetch: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M3 12h18M12 3c2.5 2.5 3.5 5.5 3.5 9s-1 6.5-3.5 9M12 3C9.5 5.5 8.5 8.5 8.5 12s1 6.5 3.5 9",
  brave: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14M21 21l-5-5",
  notion: "M5 4h11l3 3v13H5zM9 8v8M9 8l6 8M15 8v8",
  memory: "M6 6a2 2 0 1 0 0 .1M18 6a2 2 0 1 0 0 .1M12 18a2 2 0 1 0 0 .1M7.5 7.5l3.5 9M16.5 7.5l-3.5 9M8 6h8",
  home_assistant: "M3 11l9-7 9 7M5 9.5V20h14V9.5M10 20v-5h4v5",
  time: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 7v5l3 2",
  "re-lab": "M9 4H6a2 2 0 0 0-2 2v3M15 4h3a2 2 0 0 1 2 2v3M9 20H6a2 2 0 0 1-2-2v-3M15 20h3a2 2 0 0 0 2-2v-3M9 9h6v6H9z",
};
const MCP_SECRETISH = /(token|key|secret|password|passwd|auth|bearer|pat|cookie|credential)/i;
const MCP_RUNTIME: Record<string, [string, string]> = {
  node: ["Node.js", "https://nodejs.org/en/download"],
  uv: ["uv", "https://docs.astral.sh/uv/getting-started/installation/"],
  docker: ["Docker", "https://docs.docker.com/desktop/setup/install/windows-install/"],
};

function mcpEsc(s: unknown): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));
}

function mcpAct(name: string, args: Record<string, unknown> = {}) {
  send({ type: "action", name, args });
}

function mcpIcon(id: string, title = ""): string {
  const d = MCP_ICONS[id];
  if (d) return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
  return `<b class="mcp-mono" aria-hidden="true">${mcpEsc((title || id || "?").replace(/[^a-z0-9]/gi, "").slice(0, 2).toUpperCase() || "?")}</b>`;
}

function mcpSheet(): HTMLElement {
  let sheet = document.getElementById("mcpSheet");
  if (sheet) return sheet;
  sheet = document.createElement("section");
  sheet.id = "mcpSheet";
  sheet.className = "zp";
  sheet.hidden = true;
  sheet.setAttribute("aria-label", "MCP servers");
  sheet.innerHTML = `
<div class="zp-top">
  <div class="zp-title"><span class="oa-eyebrow"><i aria-hidden="true"></i>Zuvo tool dock <span data-mcp-date></span></span>
    <h2>Plug in <em>any</em> app</h2>
    <p>MCP servers give Zuvo new tools: GitHub, Notion, your files, search, your smart home, or anything that speaks MCP. Each one is tested before it is saved, and its keys stay encrypted on this PC.</p></div>
  <div class="zp-actions">
    <button type="button" data-act="new-custom" class="mcp-accent">Add your own</button>
    <button type="button" data-act="close" class="zp-close" aria-label="Close">Close</button>
  </div>
</div>
<div class="zp-tabs" role="tablist">
  <button type="button" role="tab" data-tab="connected">Connected</button>
  <button type="button" role="tab" data-tab="catalog">Catalog</button>
  <button type="button" role="tab" data-tab="custom">Add your own</button>
</div>
<div id="mcpBody"></div>`;
  document.body.appendChild(sheet);
  sheet.addEventListener("click", mcpClick);
  sheet.addEventListener("change", mcpChange);
  sheet.addEventListener("input", mcpInput);
  sheet.addEventListener("keydown", (e) => {
    if ((e as KeyboardEvent).key === "Escape" && mcpUi.form && mcpUi.tab !== "custom") { mcpUi.form = null; mcpRender(); }
  });
  return sheet;
}

function mcpOpen(tab?: "connected" | "catalog" | "custom") {
  if (typeof oaClose === "function") oaClose();
  const sheet = mcpSheet();
  if (tab) mcpUi.tab = tab;
  if (mcpUi.tab === "custom" && !mcpUi.form) mcpUi.form = mcpNewCustom();
  sheet.hidden = false;
  const day = sheet.querySelector("[data-mcp-date]");
  if (day) day.textContent = "· " + new Date().toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
  mcpAct("mcp_view");
  mcpRender();
}

function mcpClose() {
  const sheet = document.getElementById("mcpSheet");
  if (sheet) sheet.hidden = true;
}

// ------------------------------------------------------------------ connected

function mcpState(s: McpServer): [string, string, string] {
  if (!s.enabled) return ["off", "Off", ""];
  if (mcpUi.busy[s.name] === "reconnect" || mcpUi.busy[s.name] === "save") return ["setup", "Starting", "warn"];
  if (s.status === "connected") return ["on", "Running", "ok"];
  if (s.status === "error") return ["bad", "Failing", "bad"];
  return ["setup", "Starting", "warn"];
}

function mcpAsks(s: McpServer): number {
  const on = s.tools_list.filter((t) => t.on);
  if (s.confirm === "never") return 0;
  if (s.confirm === "always") return on.length;
  return on.filter((t) => t.risk === "changes").length;
}

function mcpMs(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`;
}

function mcpHero(eyebrow: string, line: string): string {
  return `<div class="tdy-hero"><span class="tdy-date">${mcpEsc(eyebrow)}</span><p class="tdy-head">${line}</p></div>`;
}

function mcpStats(d: McpView): string {
  const on = d.servers.filter((s) => s.enabled);
  const up = on.filter((s) => s.status === "connected");
  const failing = on.filter((s) => s.status === "error").length;
  const tools = up.reduce((a, s) => a + s.tools, 0);
  const asks = up.reduce((a, s) => a + mcpAsks(s), 0);
  const tile = (v: string, label: string, tone = "") => `<div class="zp-stat ${tone}"><b>${v}</b><span>${label}</span></div>`;
  return `<div class="zp-stats">${tile(`${up.length}/${on.length || 0}`, "servers running", up.length ? "ok" : "")}${tile(String(tools), "tools for Zuvo")}${tile(String(asks), "ask you first")}${tile(String(failing), "failing", failing ? "warn" : "")}</div>`;
}

function mcpMeta(s: McpServer): string {
  const bits: string[] = [];
  if (s.status === "connected") {
    bits.push(`${s.tools}${s.offered > s.tools ? ` of ${s.offered}` : ""} tools`);
    const asks = mcpAsks(s);
    if (asks) bits.push(`${asks} ask first`);
    if (s.ms) bits.push(`started in ${mcpMs(s.ms)}`);
    if (s.stats.calls) bits.push(`${s.stats.calls} call${s.stats.calls === 1 ? "" : "s"} · avg ${mcpMs(s.stats.avg_ms)}`);
    if (s.stats.errors) bits.push(`${s.stats.errors} failed`);
    if (s.stats.restarts) bits.push(`restarted ${s.stats.restarts}×`);
  }
  if (s.version) bits.push(`v${s.version}`);
  return bits.map((b) => `<span>${mcpEsc(b)}</span>`).join("");
}

function mcpTestNote(key: string): string {
  const r = mcpUi.results[key];
  if (!r) return "";
  if (r.note) return `<div class="mcp-result info"><span>${mcpEsc(r.note)}</span></div>`;
  if (r.pending) return `<div class="mcp-result wait"><i aria-hidden="true"></i><span>${mcpEsc(r.pending)}</span></div>`;
  if (!r.ok) return `<div class="mcp-result bad"><b>Didn't connect.</b><code>${mcpEsc(r.error)}</code>${r.hint ? `<span>${mcpEsc(r.hint)}</span>` : ""}</div>`;
  const changes = (r.tools || []).filter((t: McpTool) => t.risk === "changes").length;
  return `<div class="mcp-result ok"><b>Connected in ${mcpEsc(mcpMs(r.ms || 0))}</b><span>${mcpEsc([r.server, r.version && "v" + r.version].filter(Boolean).join(" "))}${r.server ? " · " : ""}${(r.tools || []).length} tools, ${changes} change things</span>
${r.warning ? `<span class="warn">${mcpEsc(r.warning)}</span>` : ""}
<div class="mcp-chips">${(r.tools || []).slice(0, 40).map((t: McpTool) => `<em class="${t.risk}" title="${mcpEsc(t.description)}">${mcpEsc(t.name)}</em>`).join("")}${(r.tools || []).length > 40 ? `<em>+${r.tools.length - 40} more</em>` : ""}</div></div>`;
}

function mcpToolsDrawer(s: McpServer): string {
  const q = mcpUi.toolFilter.trim().toLowerCase();
  const list = s.tools_list.filter((t) => !q || `${t.name} ${t.description}`.toLowerCase().includes(q));
  const seg = (mode: string, label: string, hint: string) =>
    `<button type="button" data-act="confirm" data-name="${mcpEsc(s.name)}" data-mode="${mode}" class="${s.confirm === mode ? "on" : ""}" title="${mcpEsc(hint)}">${label}</button>`;
  const rows = list.map((t) => `
<label class="mcp-tool">
  <input type="checkbox" data-tool="${mcpEsc(t.name)}" data-name="${mcpEsc(s.name)}" ${t.on ? "checked" : ""}><span class="zp-knob" aria-hidden="true"></span>
  <span class="mcp-tool-text"><b>${mcpEsc(t.name)}</b><small>${mcpEsc(t.description || "No description")}</small></span>
  <em class="mcp-risk ${t.risk}">${t.risk === "changes" ? "Changes" : "Reads"}</em>
</label>`).join("");
  return `
<div class="mcp-drawer-tools">
  <div class="mcp-tools-bar">
    <div class="mcp-seg" role="group" aria-label="When to ask">${seg("auto", "Ask for changes", "Asks before tools that change, send or delete")}${seg("always", "Ask every time", "Asks before every tool")}${seg("never", "Never ask", "Runs every tool without asking")}</div>
    <input type="search" data-tool-filter placeholder="Find a tool…" value="${mcpEsc(mcpUi.toolFilter)}">
  </div>
  ${s.tools_list.length ? `<div class="mcp-tool-list">${rows || `<p class="zp-hint">No tool matches.</p>`}</div>` : `<p class="zp-hint">Start the server to see its tools.</p>`}
</div>`;
}

function mcpServerCard(s: McpServer): string {
  const [state, word, tone] = mcpState(s);
  const busy = mcpUi.busy[s.name];
  const err = s.enabled && s.status === "error"
    ? `<div class="mcp-result bad"><b>${mcpEsc(s.hint || "It didn't start.")}</b><code>${mcpEsc(s.error)}</code></div>` : "";
  const runtime = s.runtime && !s.runtime_ok
    ? `<div class="zp-callout"><span>Needs ${mcpEsc(MCP_RUNTIME[s.runtime]?.[0] || s.runtime)} on this PC.</span><button type="button" data-act="link" data-url="${mcpEsc(MCP_RUNTIME[s.runtime]?.[1] || "")}">Get it</button></div>` : "";
  const open = mcpUi.open === s.name;
  return `
<article class="zp-card mcp-server" data-state="${state}" data-name="${mcpEsc(s.name)}">
  <header>
    <span class="zp-icon">${mcpIcon(s.catalog || s.name, s.title)}</span>
    <div class="zp-name"><b>${mcpEsc(s.title)}</b><span class="mcp-target" title="${mcpEsc(s.target)}">${mcpEsc(s.transport === "http" ? "Hosted · " : "This PC · ")}${mcpEsc(s.target)}</span></div>
    <span class="zp-pill ${tone}">${word}</span>
    <label class="zp-switch mcp-onoff" title="${s.enabled ? "Switch off" : "Switch on"}"><input type="checkbox" data-enable="${mcpEsc(s.name)}" ${s.enabled ? "checked" : ""} aria-label="${s.enabled ? "On" : "Off"}"><span class="zp-knob" aria-hidden="true"></span></label>
  </header>
  ${s.about ? `<p class="zp-blurb">${mcpEsc(s.about)}</p>` : ""}
  <div class="mcp-meta">${mcpMeta(s)}${s.secrets.length ? `<span title="Encrypted on this PC">key ${mcpEsc(s.secrets[0].hint)}</span>` : ""}${s.managed ? `<span>${mcpEsc(s.managed)}</span>` : ""}</div>
  ${runtime}${err}${mcpTestNote("saved:" + s.name)}
  <div class="zp-starts">
    <button type="button" data-act="tools" data-name="${mcpEsc(s.name)}" class="${open ? "zp-primary" : "oa-go"}" aria-expanded="${open}">Tools${s.tools_list.length ? ` (${s.tools_list.filter((t) => t.on).length})` : ""}</button>
    <button type="button" data-act="test-saved" data-name="${mcpEsc(s.name)}" class="oa-go" ${busy ? "disabled" : ""}>${busy === "test" ? "Testing…" : "Test"}</button>
    ${s.enabled && s.status === "error" ? `<button type="button" data-act="reconnect" data-name="${mcpEsc(s.name)}" class="oa-go" ${busy ? "disabled" : ""}>${busy === "reconnect" ? "Starting…" : "Reconnect"}</button>` : ""}
    ${s.managed ? "" : `<button type="button" data-act="edit" data-name="${mcpEsc(s.name)}" class="oa-go">Edit</button>
    <button type="button" data-act="remove" data-name="${mcpEsc(s.name)}" class="zp-quiet mcp-remove">${busy === "confirm-remove" ? "Click again to remove" : "Remove"}</button>`}
  </div>
  ${open ? mcpToolsDrawer(s) : ""}
  ${mcpUi.form?.editing && mcpUi.form.name === s.name ? mcpFormHtml(mcpUi.form) : ""}
</article>`;
}

function mcpConnectedHtml(d: McpView): string {
  const on = d.servers.filter((s) => s.enabled);
  const up = on.filter((s) => s.status === "connected");
  const tools = up.reduce((a, s) => a + s.tools, 0);
  const failing = on.filter((s) => s.status === "error").length;
  const hero = mcpHero("Your MCP servers", d.servers.length
    ? `<em>${up.length} server${up.length === 1 ? "" : "s"}</em> running, giving Zuvo <em>${tools} tools</em>${failing ? `. ${failing} need${failing === 1 ? "s" : ""} a look` : ""}.`
    : `Nothing plugged in yet. <em>One key, one click</em>, tested before it's saved.`);
  if (!d.servers.length) {
    return `${hero}<div class="zp-empty"><b>Start with the catalog.</b><span>GitHub, Notion, your files, Brave Search and more, or add any server by command or URL.</span><div class="zp-starts"><button type="button" data-tab="catalog" class="zp-primary">Browse the catalog</button><button type="button" data-act="new-custom" class="oa-go">Add your own</button></div></div>`;
  }
  const live = d.servers.filter((s) => s.enabled);
  const off = d.servers.filter((s) => !s.enabled);
  return `${hero}${mcpStats(d)}${mcpUi.note ? `<p class="mcp-note">${mcpEsc(mcpUi.note)}</p>` : ""}
<section class="zp-group mcp-num"><h3>Switched on</h3><div class="mcp-list">${live.map(mcpServerCard).join("") || `<p class="zp-hint">None switched on.</p>`}</div></section>
${off.length ? `<section class="zp-group mcp-num"><h3>Switched off</h3><div class="mcp-list">${off.map(mcpServerCard).join("")}</div></section>` : ""}
<p class="mcp-foot">Keys are kept in ${mcpEsc(d.vault || "the encrypted vault")}, never in integrations.json. Zuvo loads a server's tools only when a request needs them, so more servers don't slow simple answers.</p>`;
}

// ------------------------------------------------------------------ catalog

function mcpCatalogCard(c: McpCatalog): string {
  const where = c.transport === "http" ? "Hosted, nothing to install" : `Runs on this PC${c.runtime ? ` · ${MCP_RUNTIME[c.runtime]?.[0] || c.runtime}` : ""}`;
  const missing = c.runtime && !c.runtime_ok;
  const state = c.installed ? "on" : missing ? "setup" : "off";
  const btn = c.installed
    ? `<button type="button" data-act="edit" data-name="${mcpEsc(c.installed)}" class="oa-go">Edit</button>`
    : `<button type="button" data-act="connect" data-id="${mcpEsc(c.id)}" class="zp-primary">Connect</button>`;
  const form = mcpUi.form && !mcpUi.form.editing && mcpUi.form.mode === "catalog" && mcpUi.form.catalog === c.id ? mcpFormHtml(mcpUi.form) : "";
  return `
<article class="zp-card mcp-cat${form ? " mcp-open" : ""}" data-state="${state}" data-cat="${mcpEsc(c.id)}">
  <header>
    <span class="zp-icon">${mcpIcon(c.id, c.name)}</span>
    <div class="zp-name"><b>${mcpEsc(c.name)}</b><span>${mcpEsc(where)}</span></div>
    ${c.installed ? `<span class="zp-pill ok">Added</span>` : c.fields.some((f) => f.secret && !f.optional) ? `<span class="zp-pill">Needs a key</span>` : c.fields.some((f) => f.secret) ? `<span class="zp-pill">Key optional</span>` : `<span class="zp-pill">No key</span>`}
  </header>
  <p class="zp-blurb">${mcpEsc(c.blurb)}</p>
  ${missing ? `<div class="zp-callout"><span>Needs ${mcpEsc(MCP_RUNTIME[c.runtime]?.[0] || c.runtime)} on this PC first.</span><button type="button" data-act="link" data-url="${mcpEsc(MCP_RUNTIME[c.runtime]?.[1] || "")}">Get it</button></div>` : ""}
  <div class="zp-starts">${form ? "" : btn}${c.docs_url ? `<button type="button" data-act="link" data-url="${mcpEsc(c.docs_url)}" class="oa-go">Docs</button>` : ""}</div>
  ${form}
</article>`;
}

function mcpCatalogHtml(d: McpView): string {
  const added = d.catalog.filter((c) => c.installed).length;
  const hero = mcpHero("Catalog", `<em>${d.catalog.length} servers</em> picked for Zuvo${added ? `, ${added} added` : ""}. Fill one box, test, save.`);
  const groups = d.groups.map((g) => {
    const items = d.catalog.filter((c) => c.group === g);
    return items.length ? `<section class="zp-group mcp-num"><h3>${mcpEsc(g)}</h3><div class="zp-grid">${items.map(mcpCatalogCard).join("")}</div></section>` : "";
  }).join("");
  return `${hero}${groups}<div class="zp-empty mcp-more"><b>Not here?</b><span>Any MCP server works. Paste the JSON from its README, or type its command or URL.</span><div class="zp-starts"><button type="button" data-act="new-custom" class="oa-go">Add your own</button></div></div>`;
}

// ------------------------------------------------------------------ the form (catalog, custom, edit)

function mcpNewCustom(): McpForm {
  return { mode: "custom", catalog: "", name: "", editing: false, values: {}, confirm: "auto", testId: "",
    custom: { transport: "stdio", url: "", command: "npx", args: ["-y", ""], cwd: "", env: [], headers: [], about: "" } };
}

function mcpFieldHtml(f: McpField, value: string, savedHint: string): string {
  const id = `mcpf-${f.key}`;
  const ph = savedHint ? `Saved ${savedHint}. Leave empty to keep it.` : f.placeholder + (f.optional ? "" : "");
  const pick = f.kind === "folder" ? `<button type="button" data-act="pick-folder" data-field="${mcpEsc(f.key)}" class="oa-go">Choose…</button>` : "";
  return `<label class="mcp-field" for="${id}"><span>${mcpEsc(f.label)}${f.optional ? " <i>optional</i>" : ""}</span>
<div class="mcp-input"><input id="${id}" data-field="${mcpEsc(f.key)}" type="${f.secret ? "password" : "text"}" autocomplete="off" spellcheck="false" placeholder="${mcpEsc(ph)}" value="${mcpEsc(f.secret ? "" : value)}">${pick}</div>
${f.help ? `<small>${mcpEsc(f.help)}</small>` : ""}</label>`;
}

function mcpRowsHtml(kind: "env" | "headers", rows: McpRow[], saved: Set<string>): string {
  const label = kind === "env" ? "Environment variables" : "Headers";
  return `<div class="mcp-field"><span>${label}</span>
<div class="mcp-rows">${rows.map((r, i) => `<div class="mcp-row">
  <input data-row="${kind}" data-i="${i}" data-part="key" placeholder="${kind === "env" ? "NAME" : "Authorization"}" value="${mcpEsc(r.key)}" spellcheck="false">
  <input data-row="${kind}" data-i="${i}" data-part="value" type="${r.secret ? "password" : "text"}" placeholder="${r.secret && saved.has(r.key.replace(/\W/g, "_")) ? "Saved. Leave empty to keep it." : r.secret ? "secret value" : "value"}" value="${mcpEsc(r.value)}" spellcheck="false" autocomplete="off">
  <label class="mcp-lock" title="Keep it encrypted in the vault"><input type="checkbox" data-row="${kind}" data-i="${i}" data-part="secret" ${r.secret ? "checked" : ""}><span>Secret</span></label>
  <button type="button" data-act="row-del" data-row="${kind}" data-i="${i}" class="zp-quiet" aria-label="Remove">×</button>
</div>`).join("")}</div>
<button type="button" data-act="row-add" data-row="${kind}" class="oa-go mcp-add-row">+ Add ${kind === "env" ? "variable" : "header"}</button></div>`;
}

function mcpFormHtml(f: McpForm): string {
  const d = mcpUi.data;
  const cat = d?.catalog.find((c) => c.id === f.catalog);
  const server = f.editing ? d?.servers.find((s) => s.name === f.name) : undefined;
  const saved = new Map((server?.secrets || []).map((s) => [s.key, s.hint] as [string, string]));
  const busy = mcpUi.busy["form"];
  let body = "";
  if (f.mode === "catalog" && cat) {
    body = cat.fields.map((fd) => mcpFieldHtml(fd, f.values[fd.key] || "", saved.get(fd.key) || "")).join("")
      || `<p class="zp-hint">Nothing to fill in. Test it, then save.</p>`;
    if (cat.key_url) body += `<button type="button" data-act="link" data-url="${mcpEsc(cat.key_url)}" class="oa-go mcp-keylink">Where do I get the key?</button>`;
  } else {
    const c = f.custom;
    const seg = (t: string, label: string) => `<button type="button" data-act="transport" data-t="${t}" class="${c.transport === t ? "on" : ""}">${label}</button>`;
    body = `
${f.editing ? "" : `<details class="mcp-paste"><summary>Paste JSON from a README</summary>
  <textarea data-paste rows="5" spellcheck="false" placeholder='{ "mcpServers": { "name": { "command": "npx", "args": ["-y", "package"], "env": { "API_KEY": "…" } } } }'></textarea>
  <button type="button" data-act="paste" class="oa-go">Fill the form</button></details>`}
<div class="mcp-seg" role="group" aria-label="Where it runs">${seg("stdio", "Runs on this PC")}${seg("http", "Remote URL")}</div>
${c.transport === "http" ? `
<label class="mcp-field"><span>Server URL</span><div class="mcp-input"><input data-custom="url" placeholder="https://example.com/mcp" value="${mcpEsc(c.url)}" spellcheck="false"></div></label>
${mcpRowsHtml("headers", c.headers, new Set(saved.keys()))}` : `
<label class="mcp-field"><span>Command</span><div class="mcp-input"><input data-custom="command" placeholder="npx, uvx, docker, or a full path" value="${mcpEsc(c.command)}" spellcheck="false"></div><small>Runs directly, never through a shell.</small></label>
<label class="mcp-field"><span>Arguments <i>one per line</i></span><textarea data-custom="args" rows="3" spellcheck="false" placeholder="-y&#10;@scope/server-name">${mcpEsc(c.args.join("\n"))}</textarea></label>
${mcpRowsHtml("env", c.env, new Set(saved.keys()))}
<label class="mcp-field"><span>Start in folder <i>optional</i></span><div class="mcp-input"><input data-custom="cwd" value="${mcpEsc(c.cwd)}" spellcheck="false"><button type="button" data-act="pick-folder" data-field="@cwd" class="oa-go">Choose…</button></div></label>`}
<label class="mcp-field"><span>What it's for <i>optional, helps Zuvo pick it</i></span><div class="mcp-input"><input data-custom="about" placeholder="e.g. our company wiki: search and read pages" value="${mcpEsc(c.about || "")}"></div></label>`;
  }
  const nameLocked = f.editing;
  return `
<div class="mcp-form" data-form>
  <div class="mcp-form-head"><b>${f.editing ? `Edit ${mcpEsc(server?.title || f.name)}` : cat ? `Connect ${mcpEsc(cat.name)}` : "Add your own server"}</b>
    ${f.mode === "custom" && !f.editing ? "" : `<button type="button" data-act="form-cancel" class="zp-quiet" aria-label="Cancel">Cancel</button>`}</div>
  <label class="mcp-field"><span>Name <i>Zuvo's tools start with it</i></span><div class="mcp-input"><input data-name-input value="${mcpEsc(f.name)}" ${nameLocked ? "readonly" : ""} placeholder="my-server" spellcheck="false" maxlength="32"></div></label>
  ${body}
  <div class="mcp-form-foot">
    <label class="mcp-field mcp-inline"><span>Ask me first</span><select data-confirm>
      <option value="auto" ${f.confirm === "auto" ? "selected" : ""}>Before changes</option>
      <option value="always" ${f.confirm === "always" ? "selected" : ""}>Every time</option>
      <option value="never" ${f.confirm === "never" ? "selected" : ""}>Never</option></select></label>
    <span class="mcp-grow"></span>
    <button type="button" data-act="form-test" class="oa-go" ${busy ? "disabled" : ""}>${busy === "test" ? "Testing…" : "Test"}</button>
    <button type="button" data-act="form-save" class="zp-primary" ${busy ? "disabled" : ""}>${busy === "save" ? "Starting…" : f.editing ? "Save changes" : "Save and start"}</button>
  </div>
  ${mcpUi.results["form"] ? mcpTestNote("form") : ""}
</div>`;
}

function mcpCustomHtml(): string {
  if (!mcpUi.form || mcpUi.form.mode !== "custom" || mcpUi.form.editing) mcpUi.form = mcpNewCustom();
  const hero = mcpHero("Add your own", `Any MCP server: a <em>command</em> that runs on this PC, or a <em>URL</em>.`);
  return `${hero}<section class="zp-panel mcp-custom">${mcpFormHtml(mcpUi.form)}</section>`;
}

/** The payload mcp_hub.build() expects. */
function mcpPayload(f: McpForm): Record<string, unknown> {
  const base: Record<string, unknown> = { name: f.name.trim().toLowerCase(), confirm: f.confirm, new: !f.editing };
  if (f.mode === "catalog") return { ...base, catalog: f.catalog, values: f.values };
  const c = f.custom;
  return { ...base, custom: { ...c, args: c.args.map((a) => a.trim()).filter(Boolean) } };
}

/** Fill the custom form from the usual README snippet: {"mcpServers": {"name": {command, args, env}}} or one server. */
function mcpFromJson(text: string): string {
  let obj: any;
  try { obj = JSON.parse(text.trim().replace(/,\s*([}\]])/g, "$1")); } catch { return "That isn't valid JSON."; }
  const root = obj?.mcpServers || obj?.servers || obj?.mcp_servers || obj;
  let name = "";
  let spec: any = root;
  if (root && typeof root === "object" && !root.command && !root.url) {
    const keys = Object.keys(root);
    if (!keys.length) return "No server in that JSON.";
    name = keys[0];
    spec = root[name];
  }
  if (!spec || (typeof spec.command !== "string" && typeof spec.url !== "string" && typeof spec.serverUrl !== "string")) {
    return "No command or url in that JSON.";
  }
  const f = mcpUi.form || mcpNewCustom();
  const rows = (o: any): McpRow[] => Object.entries(o || {}).map(([k, v]) => {
    const value = String(v ?? "");
    const placeholder = /^(<.*>|\$\{.*\}|your[_-].*|xxx+|…|\.\.\.)$/i.test(value) || /YOUR_|_HERE\b/.test(value);
    return { key: k, value: placeholder ? "" : value, secret: MCP_SECRETISH.test(k) };
  });
  const url = spec.url || spec.serverUrl;
  f.custom = {
    transport: url ? "http" : "stdio", url: url || "", command: spec.command || "",
    args: Array.isArray(spec.args) ? spec.args.map(String) : [], cwd: spec.cwd || "",
    env: rows(spec.env), headers: rows(spec.headers), about: f.custom.about || "",
  };
  if (name && !f.name) f.name = name.toLowerCase().replace(/[^a-z0-9_-]/g, "-").replace(/^[^a-z]+/, "").slice(0, 32);
  mcpUi.form = f;
  const blanks = [...f.custom.env, ...f.custom.headers].filter((r) => !r.value).map((r) => r.key);
  return blanks.length ? `Filled in. Add your value for ${blanks.join(", ")}.` : "Filled in. Test it, then save.";
}

function mcpEditForm(s: McpServer): McpForm {
  if (s.catalog) {
    return { mode: "catalog", catalog: s.catalog, name: s.name, editing: true, values: { ...s.values }, confirm: s.confirm, testId: "",
      custom: mcpNewCustom().custom };
  }
  const c = s.custom || mcpNewCustom().custom;
  return { mode: "custom", catalog: "", name: s.name, editing: true, values: {}, confirm: s.confirm, testId: "",
    custom: { ...c, args: [...c.args], env: c.env.map((r) => ({ ...r })), headers: c.headers.map((r) => ({ ...r })), about: s.about } };
}

// ------------------------------------------------------------------ render and events

function mcpRender() {
  const sheet = document.getElementById("mcpSheet");
  const body = document.getElementById("mcpBody");
  if (!sheet || !body || sheet.hidden) return;
  sheet.querySelectorAll<HTMLButtonElement>("[data-tab]").forEach((b) => {
    if (!b.closest(".zp-tabs")) return;
    const on = b.dataset.tab === mcpUi.tab;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", String(on));
  });
  const d = mcpUi.data;
  if (!d) { body.innerHTML = `<p class="zp-hint">Loading…</p>`; return; }
  // keep focus and caret across re-renders (forms re-render on every test result)
  const active = document.activeElement as HTMLInputElement | null;
  const key = active && sheet.contains(active) ? mcpFocusKey(active) : "";
  const caret = key && typeof active?.selectionStart === "number" ? active.selectionStart : null;
  const err = d.error ? `<div class="mcp-result bad"><b>integrations.json has a problem.</b><code>${mcpEsc(d.error)}</code></div>` : "";
  body.innerHTML = err + (mcpUi.tab === "connected" ? mcpConnectedHtml(d) : mcpUi.tab === "catalog" ? mcpCatalogHtml(d) : mcpCustomHtml());
  if (key) {
    const el = body.querySelector<HTMLInputElement>(key);
    if (el) { el.focus(); if (caret !== null && "setSelectionRange" in el) { try { el.setSelectionRange(caret, caret); } catch { /* not a text box */ } } }
  }
}

function mcpFocusKey(el: HTMLElement): string {
  const attrs = ["data-field", "data-custom", "data-name-input", "data-tool-filter", "data-paste"];
  for (const a of attrs) if (el.hasAttribute(a)) return `[${a}${el.getAttribute(a) ? `="${CSS.escape(el.getAttribute(a) || "")}"` : ""}]`;
  if (el.dataset.row) return `[data-row="${el.dataset.row}"][data-i="${el.dataset.i}"][data-part="${el.dataset.part}"]`;
  return "";
}

function mcpServerByName(name: string): McpServer | undefined {
  return mcpUi.data?.servers.find((s) => s.name === name);
}

function mcpClick(e: Event) {
  const b = (e.target as HTMLElement).closest("button") as HTMLButtonElement | null;
  if (!b) return;
  if (b.dataset.tab) {
    mcpUi.tab = b.dataset.tab as typeof mcpUi.tab;
    if (mcpUi.tab !== "custom" && mcpUi.form && !mcpUi.form.editing && mcpUi.form.mode === "custom") mcpUi.form = null;
    mcpRender();
    return;
  }
  const name = b.dataset.name || "";
  const f = mcpUi.form;
  switch (b.dataset.act) {
    case "close": mcpClose(); return;
    case "link": if (b.dataset.url) bridge.openExternal(b.dataset.url); return;
    case "new-custom": mcpUi.form = mcpNewCustom(); delete mcpUi.results["form"]; mcpUi.tab = "custom"; mcpRender(); return;
    case "connect": {
      const cat = mcpUi.data?.catalog.find((c) => c.id === b.dataset.id);
      if (!cat) return;
      const taken = new Set(mcpUi.data?.servers.map((s) => s.name));
      mcpUi.form = { mode: "catalog", catalog: cat.id, name: taken.has(cat.id) ? `${cat.id}-2` : cat.id, editing: false, values: {}, confirm: "auto", testId: "", custom: mcpNewCustom().custom };
      delete mcpUi.results["form"];
      mcpRender();
      document.querySelector<HTMLInputElement>(`#mcpSheet [data-cat="${cat.id}"] [data-field]`)?.focus();
      return;
    }
    case "edit": {
      const s = mcpServerByName(name);
      if (!s) return;
      mcpUi.form = mcpEditForm(s);
      delete mcpUi.results["form"];
      mcpUi.tab = "connected";
      mcpRender();
      document.querySelector(`#mcpSheet .mcp-server[data-name="${CSS.escape(name)}"] .mcp-form`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
      return;
    }
    case "form-cancel": mcpUi.form = null; delete mcpUi.results["form"]; mcpRender(); return;
    case "transport": if (f) { f.custom.transport = b.dataset.t || "stdio"; mcpRender(); } return;
    case "row-add": if (f) { (b.dataset.row === "env" ? f.custom.env : f.custom.headers).push({ key: "", value: "", secret: false }); mcpRender(); } return;
    case "row-del": if (f) { (b.dataset.row === "env" ? f.custom.env : f.custom.headers).splice(Number(b.dataset.i), 1); mcpRender(); } return;
    case "paste": {
      const ta = document.querySelector<HTMLTextAreaElement>("#mcpSheet [data-paste]");
      const msg = mcpFromJson(ta?.value || "");
      mcpUi.results["form"] = /^Filled/.test(msg) ? { note: msg } : { ok: false, error: msg, hint: "" };
      mcpRender();
      return;
    }
    case "pick-folder": {
      const pick = (window as unknown as { hud?: { pickPaths?: (k: "files" | "folder") => Promise<string[]> } }).hud?.pickPaths;
      if (!pick || !f) return;
      void pick("folder").then((paths) => {
        if (!paths?.length) return;
        if (b.dataset.field === "@cwd") f.custom.cwd = paths[0]; else f.values[b.dataset.field || ""] = paths[0];
        mcpRender();
      });
      return;
    }
    case "form-test":
    case "form-save": {
      if (!f) return;
      const testing = b.dataset.act === "form-test";
      mcpUi.busy["form"] = testing ? "test" : "save";
      const id = String(Date.now());
      f.testId = id;
      mcpUi.results["form"] = { pending: testing ? (f.mode === "custom" && f.custom.transport === "http") || mcpUi.data?.catalog.find((c) => c.id === f.catalog)?.transport === "http"
        ? "Connecting…" : "Starting it in a test process… The first start of an npx or uvx server downloads it, up to a minute."
        : "Saving and starting it…" };
      mcpAct(testing ? "mcp_test" : "mcp_save", { ...mcpPayload(f), id });
      mcpRender();
      return;
    }
    case "tools": mcpUi.open = mcpUi.open === name ? "" : name; mcpUi.toolFilter = ""; mcpRender(); return;
    case "test-saved":
      mcpUi.busy[name] = "test";
      mcpUi.results["saved:" + name] = { pending: "Starting a fresh copy to test it…" };
      mcpAct("mcp_test", { name, saved: true, id: "saved:" + name });
      mcpRender();
      return;
    case "reconnect": mcpUi.busy[name] = "reconnect"; mcpAct("mcp_reconnect", { name }); mcpRender(); return;
    case "remove":
      if (mcpUi.busy[name] !== "confirm-remove") {  // second click removes; no dialog
        mcpUi.busy[name] = "confirm-remove";
        mcpRender();
        setTimeout(() => { if (mcpUi.busy[name] === "confirm-remove") { delete mcpUi.busy[name]; mcpRender(); } }, 4000);
        return;
      }
      mcpUi.busy[name] = "remove";
      mcpAct("mcp_remove", { name });
      return;
    case "confirm": mcpAct("mcp_confirm", { name, mode: b.dataset.mode || "auto" }); return;
  }
}

function mcpChange(e: Event) {
  const t = e.target as HTMLInputElement | HTMLSelectElement;
  if (t instanceof HTMLInputElement && t.dataset.enable) {
    mcpUi.busy[t.dataset.enable] = t.checked ? "reconnect" : "";
    mcpAct("mcp_enable", { name: t.dataset.enable, on: t.checked });
    return;
  }
  if (t instanceof HTMLInputElement && t.dataset.tool) {
    mcpAct("mcp_tool", { name: t.dataset.name || "", tool: t.dataset.tool, on: t.checked });
    return;
  }
  const f = mcpUi.form;
  if (!f) return;
  if (t instanceof HTMLSelectElement && t.hasAttribute("data-confirm")) { f.confirm = t.value; return; }
  if (t instanceof HTMLInputElement && t.dataset.row && t.dataset.part === "secret") {
    const rows = t.dataset.row === "env" ? f.custom.env : f.custom.headers;
    const r = rows[Number(t.dataset.i)];
    if (r) { r.secret = t.checked; mcpRender(); }
  }
}

function mcpInput(e: Event) {
  const t = e.target as HTMLInputElement | HTMLTextAreaElement;
  if (t.hasAttribute("data-tool-filter")) { mcpUi.toolFilter = t.value; mcpRender(); return; }
  const f = mcpUi.form;
  if (!f) return;
  if (t.hasAttribute("data-name-input")) { f.name = t.value; return; }
  if (t.dataset.field) { f.values[t.dataset.field] = t.value; return; }
  const ck = t.dataset.custom as keyof McpCustom | undefined;
  if (ck) {
    if (ck === "args") f.custom.args = t.value.split("\n");
    else (f.custom as any)[ck] = t.value;
    return;
  }
  if (t.dataset.row) {
    const rows = t.dataset.row === "env" ? f.custom.env : f.custom.headers;
    const r = rows[Number(t.dataset.i)];
    if (!r) return;
    if (t.dataset.part === "key") {
      const wasAuto = !r.value && !r.secret;
      r.key = t.value;
      if (wasAuto && MCP_SECRETISH.test(r.key)) { r.secret = true; mcpRender(); }  // names like *_TOKEN are secret by default
    } else if (t.dataset.part === "value") r.value = t.value;
  }
}

function mcpHandle(m: any) {
  switch (m?.type) {
    case "mcp":
      mcpUi.data = { servers: m.servers || [], catalog: m.catalog || [], groups: m.groups || [], runtimes: m.runtimes || {}, vault: m.vault || "", error: m.error || "" };
      for (const k of Object.keys(mcpUi.busy)) if (mcpUi.busy[k] !== "test" && mcpUi.busy[k] !== "confirm-remove" && k !== "form") delete mcpUi.busy[k];
      if (mcpUi.form?.editing && !mcpServerByName(mcpUi.form.name)) mcpUi.form = null;
      mcpRender();
      break;
    case "mcp_test": {
      const key = String(m.id || "").startsWith("saved:") ? String(m.id) : "form";
      if (key === "form" && mcpUi.form && m.id && m.id !== mcpUi.form.testId) break;  // an older test
      if (key === "form") delete mcpUi.busy["form"]; else delete mcpUi.busy[key.slice(6)];
      mcpUi.results[key] = m;
      mcpRender();
      break;
    }
    case "mcp_saved":
      delete mcpUi.busy["form"];
      if (m.ok) {
        mcpUi.form = null;
        delete mcpUi.results["form"];
        mcpUi.note = `${m.name} is running with ${m.tools} tools.`;
        mcpUi.tab = "connected";
        mcpUi.open = m.name;
        setTimeout(() => { mcpUi.note = ""; mcpRender(); }, 6000);
      } else {
        // saved, but it didn't start: keep the form open with the reason
        mcpUi.results["form"] = { ok: false, error: m.error || "It didn't start.", hint: m.hint || "" };
        if (mcpUi.form) { mcpUi.form.editing = true; mcpUi.form.name = m.name; }
        mcpUi.tab = "connected";
      }
      mcpRender();
      break;
    case "mcp_error":
      if (m.action === "mcp_save" || m.action === "mcp_test") {
        delete mcpUi.busy["form"];
        mcpUi.results["form"] = { ok: false, error: m.error, hint: "" };
      } else {
        delete mcpUi.busy[m.name];
        mcpUi.note = m.error;
      }
      mcpRender();
      break;
  }
}

// Settings > Integrations: "MCP servers" opens this screen.
document.getElementById("mcpServersBtn")?.addEventListener("click", () => mcpOpen("connected"));
