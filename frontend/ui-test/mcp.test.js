// MCP servers (mcp-ui.ts): opening it, server rows, tools drawer, catalog form, custom form with pasted JSON,
// test results, keys never shown, and the two-click remove.
const { JSDOM, VirtualConsole } = require("jsdom");
const fs = require("fs");
const path = require("path");
const DIST = path.resolve(__dirname, "..", "dist");

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => { if (/fonts\.googleapis|127\.0\.0\.1:51234/.test(e.message)) return; errors.push("jsdomError: " + (e.detail?.stack || e.message)); });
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
      pickPaths: async () => ["C:\\apps\\billing.exe"],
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
const chats = () => sockets[0].sent.filter((m) => m.type === "chat");

const settings = { voices: [], rates: { normal: "normal" }, tts_voice: "", tts_rate: "normal", confirm_level: "normal", startup: false, user_title: "", city: "", proof_mode: "auto" };
const T = (name, risk, on = true) => ({ name, description: name + " does things", risk, on });
const srv = (o) => Object.assign({ catalog: "", transport: "stdio", about: "", enabled: true, confirm: "auto", managed: "", runtime: "", runtime_ok: true,
  secrets: [], values: {}, tools_list: [], status: "connected", tools: 0, offered: 0, ms: 0, server: "", version: "", error: "", hint: "",
  stats: { calls: 0, errors: 0, restarts: 0, avg_ms: 0, last: 0 } }, o);
const view = {
  type: "mcp", groups: ["Code & docs", "Files & web"], runtimes: { node: false, uv: true, docker: false }, vault: "Windows DPAPI", error: "",
  servers: [
    srv({ name: "re-lab", title: "Reverse engineering lab", target: "python mcp_server.py", managed: "Managed by the reverse engineering lab card",
      tools_list: [T("triage_binary", "read")], tools: 1, offered: 1, ms: 1800 }),
    srv({ name: "github", title: "GitHub", catalog: "github", transport: "http", target: "https://api.githubcopilot.com/mcp/",
      tools_list: [T("list_issues", "read"), T("create_issue", "changes"), T("merge_pull_request", "changes", false)], tools: 2, offered: 3, ms: 600,
      secrets: [{ key: "token", hint: "••••9f3a" }], stats: { calls: 4, errors: 1, restarts: 1, avg_ms: 420, last: 0 } }),
    srv({ name: "notion", title: "Notion", catalog: "notion", runtime: "node", runtime_ok: false, target: "npx -y @notionhq/notion-mcp-server",
      status: "error", error: "notion: HTTP 401 unauthorized", hint: "The server refused the key." }),
    srv({ name: "fetch", title: "Read web pages", catalog: "fetch", enabled: false, status: "disabled", target: "uvx mcp-server-fetch" }),
  ],
  catalog: [
    { id: "github", name: "GitHub", group: "Code & docs", blurb: "gh", transport: "http", runtime: "", runtime_ok: true, key_url: "https://github.com/settings/tokens", docs_url: "", installed: "github",
      fields: [{ key: "token", label: "Personal access token", secret: true, optional: false, kind: "secret", placeholder: "", help: "" }] },
    { id: "brave", name: "Brave Search", group: "Files & web", blurb: "search", transport: "stdio", runtime: "node", runtime_ok: false, key_url: "https://brave.com/search/api/", docs_url: "", installed: "",
      fields: [{ key: "key", label: "Brave Search API key", secret: true, optional: false, kind: "secret", placeholder: "BSA…", help: "" }] },
    { id: "files", name: "Files on this PC", group: "Files & web", blurb: "files", transport: "stdio", runtime: "node", runtime_ok: false, key_url: "", docs_url: "", installed: "",
      fields: [{ key: "folder", label: "Folder it may use", secret: false, optional: false, kind: "folder", placeholder: "", help: "" }] },
  ],
};

(async () => {
  await new Promise((r) => (d.readyState === "complete" ? r() : w.addEventListener("load", r)));
  for (let i = 0; i < 40 && !sockets.length; i++) await wait(50);
  push({ type: "hello", stt: "none", brains: [], busy: false, greeting: "", settings, integrations: [], activity: false, setup: { done: true }, meeting: null,
    ai_accounts: { accounts: [], kinds: [], services: [] } });
  await wait(20);

  // Opening: Settings > Integrations has an "MCP servers" button; the Office card's "@open:mcp" opens the same screen.
  const sbtn = d.getElementById("mcpServersBtn");
  check("Settings > Integrations has an MCP servers button", !!sbtn);
  click(sbtn);
  await wait(10);
  const sheet = d.getElementById("mcpSheet");
  check("it opens the screen and asks for the view", !!sheet && !sheet.hidden && sent("mcp_view").length === 1);
  check("it shows Loading until the data arrives", /Loading/.test(sheet.textContent));
  push(view);
  await wait(10);
  const body = d.getElementById("mcpBody");
  check("the hero counts running servers and their tools", /2 servers running, giving Zuvo 3 tools/.test(body.textContent.replace(/\s+/g, " ")), body.querySelector(".tdy-head")?.textContent);
  check("stats: 2 of 3 switched-on servers running... and 1 failing", /2\/3/.test(body.querySelector(".zp-stats").textContent) && body.querySelector(".zp-stat.warn b")?.textContent === "1");
  check("asks-first counts only 'changes' tools that are on", body.querySelectorAll(".zp-stat b")[2].textContent === "1");
  const lab = body.querySelector('.mcp-server[data-name="re-lab"]');
  check("the lab row is first, managed: no Edit or Remove", !!lab && body.querySelector(".mcp-server") === lab && !lab.querySelector('[data-act="edit"]') && !lab.querySelector('[data-act="remove"]'));
  const gh = body.querySelector('.mcp-server[data-name="github"]');
  check("a row shows tools, start time, calls and restarts", /2 of 3 tools/.test(gh.textContent) && /started in 600 ms/.test(gh.textContent) && /4 calls · avg 420 ms/.test(gh.textContent) && /restarted 1×/.test(gh.textContent));
  check("a saved key shows only as its hint", /••••9f3a/.test(gh.textContent));
  const notion = body.querySelector('.mcp-server[data-name="notion"]');
  check("a failing row shows the plain hint, the error, Reconnect and the missing runtime", notion.dataset.state === "bad" && /refused the key/.test(notion.textContent)
    && /HTTP 401/.test(notion.textContent) && !!notion.querySelector('[data-act="reconnect"]') && /Needs Node\.js/.test(notion.textContent));
  check("switched-off servers are listed apart", /Switched off/.test(body.textContent) && body.querySelector('.mcp-server[data-name="fetch"]').dataset.state === "off");

  // Tools drawer: per-tool switches and when-to-ask
  click(gh.querySelector('[data-act="tools"]'));
  await wait(5);
  const drawer = body.querySelector('.mcp-server[data-name="github"] .mcp-drawer-tools');
  check("Tools opens the drawer with every tool and its risk", !!drawer && drawer.querySelectorAll(".mcp-tool").length === 3 && drawer.querySelectorAll(".mcp-risk.changes").length === 2);
  const merge = drawer.querySelector('input[data-tool="merge_pull_request"]');
  check("a switched-off tool shows unchecked", merge && !merge.checked);
  merge.checked = true;
  merge.dispatchEvent(new w.Event("change", { bubbles: true }));
  check("switching a tool sends mcp_tool", sent("mcp_tool").at(-1)?.args?.tool === "merge_pull_request" && sent("mcp_tool").at(-1).args.on === true);
  click(drawer.querySelector('[data-act="confirm"][data-mode="always"]'));
  check("Ask every time sends mcp_confirm always", sent("mcp_confirm").at(-1)?.args?.mode === "always" && sent("mcp_confirm").at(-1).args.name === "github");
  const filter = drawer.querySelector("[data-tool-filter]");
  filter.focus();
  filter.value = "issue";
  filter.dispatchEvent(new w.Event("input", { bubbles: true }));
  check("the tool filter narrows the list and keeps focus", body.querySelectorAll(".mcp-tool").length === 2 && d.activeElement?.hasAttribute("data-tool-filter"));

  // on/off, test, two-click remove
  const onoff = body.querySelector('input[data-enable="github"]');
  onoff.checked = false;
  onoff.dispatchEvent(new w.Event("change", { bubbles: true }));
  check("the switch sends mcp_enable off", sent("mcp_enable").at(-1)?.args?.on === false);
  click(body.querySelector('.mcp-server[data-name="github"] [data-act="test-saved"]'));
  check("Test on a row tests the saved server", sent("mcp_test").at(-1)?.args?.saved === true && /Starting a fresh copy/.test(body.textContent));
  push({ type: "mcp_test", id: "saved:github", ok: true, ms: 1234, server: "github-mcp-server", version: "1", tools: [T("list_issues", "read"), T("create_issue", "changes")], warning: "" });
  await wait(5);
  check("its result shows time, tools and how many change things", /Connected in 1\.2 s/.test(body.textContent) && /2 tools, 1 change things/.test(body.textContent));
  click(body.querySelector('.mcp-server[data-name="github"] [data-act="remove"]'));
  check("the first Remove click only asks to click again", sent("mcp_remove").length === 0 && /Click again to remove/.test(body.textContent));
  click(body.querySelector('.mcp-server[data-name="github"] [data-act="remove"]'));
  check("the second click removes", sent("mcp_remove").at(-1)?.args?.name === "github");

  // Catalog: connect form, secret box empty, test payload
  click(sheet.querySelector('.zp-tabs [data-tab="catalog"]'));
  await wait(5);
  check("the catalog groups servers and marks added ones", /Code & docs/.test(body.textContent) && body.querySelector('[data-cat="github"] .zp-pill.ok') && body.querySelector('[data-cat="github"] [data-act="edit"]'));
  check("a missing runtime shows Needs Node.js first", /Needs Node\.js on this PC first/.test(body.querySelector('[data-cat="brave"]').textContent));
  click(body.querySelector('[data-act="connect"][data-id="brave"]'));
  await wait(5);
  const form = body.querySelector('[data-cat="brave"] .mcp-form');
  check("Connect opens the form in place with the name filled", !!form && form.querySelector("[data-name-input]").value === "brave");
  const key = form.querySelector('[data-field="key"]');
  check("the key box is a password box", key.type === "password");
  key.value = "BSA-secret-123";
  key.dispatchEvent(new w.Event("input", { bubbles: true }));
  click(form.querySelector('[data-act="form-test"]'));
  const t = sent("mcp_test").at(-1)?.args;
  check("Test sends the catalog id, the name and the value", t?.catalog === "brave" && t.name === "brave" && t.values.key === "BSA-secret-123" && t.new === true);
  check("while testing it says the first start downloads the server", /downloads it/.test(body.textContent));
  push({ type: "mcp_test", id: "stale", ok: false, error: "old" });
  await wait(5);
  check("an older test result is ignored", !/Didn't connect/.test(body.textContent));
  push({ type: "mcp_test", id: t.id, ok: false, error: "brave: 'npx' was not found on this PC", hint: "This server needs Node.js." });
  await wait(5);
  check("a failed test shows the error and the hint, and the key box is still empty (never echoed)",
    /Didn't connect/.test(body.textContent) && /needs Node\.js/.test(body.textContent) && body.querySelector('[data-field="key"]').value === "");
  click(body.querySelector('[data-cat="brave"] [data-act="form-save"]'));
  check("Save sends mcp_save", sent("mcp_save").at(-1)?.args?.catalog === "brave");
  push({ type: "mcp_saved", name: "brave", ok: true, status: "connected", tools: 6 });
  await wait(5);
  check("a saved server lands on Connected with its tools open", sheet.querySelector('.zp-tabs [data-tab="connected"]').classList.contains("on") && /brave is running with 6 tools/.test(body.textContent));

  // Add your own: pasted README JSON fills the form; secret-looking names are secret; placeholders left empty
  click(sheet.querySelector('[data-act="new-custom"]'));
  await wait(5);
  check("Add your own opens its tab", sheet.querySelector('.zp-tabs [data-tab="custom"]').classList.contains("on") && !!body.querySelector(".mcp-custom .mcp-form"));
  body.querySelector("[data-paste]").value = '{"mcpServers": {"Linear": {"command": "npx", "args": ["-y", "mcp-remote", "https://mcp.linear.app/sse"], "env": {"LINEAR_API_KEY": "<your key>", "LOG_LEVEL": "info",}}}}';
  click(body.querySelector('[data-act="paste"]'));
  await wait(5);
  const envKeys = [...body.querySelectorAll('[data-row="env"][data-part="key"]')].map((i) => i.value);
  const secrets = [...body.querySelectorAll('[data-row="env"][data-part="secret"]')].map((i) => i.checked);
  check("pasted JSON fills name, command, args and env", body.querySelector("[data-name-input]").value === "linear" && body.querySelector('[data-custom="command"]').value === "npx"
    && /mcp-remote/.test(body.querySelector('[data-custom="args"]').value) && envKeys.join() === "LINEAR_API_KEY,LOG_LEVEL");
  check("the key is marked secret and its placeholder is not kept", secrets.join() === "true,false" && body.querySelector('[data-row="env"][data-part="value"]').value === "");
  check("it says which value is still needed", /Add your value for LINEAR_API_KEY/.test(body.textContent));
  click(body.querySelector('[data-act="transport"][data-t="http"]'));
  await wait(5);
  check("Remote URL switches to the URL and headers form", !!body.querySelector('[data-custom="url"]') && /Headers/.test(body.textContent));
  click(body.querySelector('[data-act="row-add"][data-row="headers"]'));
  await wait(5);
  const hk = body.querySelector('[data-row="headers"][data-part="key"]');
  hk.value = "Authorization";
  hk.dispatchEvent(new w.Event("input", { bubbles: true }));
  await wait(5);
  check("a header named like a key turns secret by itself", body.querySelector('[data-row="headers"][data-part="secret"]').checked);
  const url = body.querySelector('[data-custom="url"]');
  url.value = "https://mcp.example.com/mcp";
  url.dispatchEvent(new w.Event("input", { bubbles: true }));
  click(body.querySelector('[data-act="form-save"]'));
  const s = sent("mcp_save").at(-1)?.args;
  check("custom save sends transport, url and the secret header row", s?.custom?.transport === "http" && s.custom.url === "https://mcp.example.com/mcp" && s.custom.headers[0].secret === true && s.name === "linear");
  push({ type: "mcp_error", action: "mcp_save", name: "linear", error: "There is already a server called linear." });
  await wait(5);
  check("a save error shows in the form", /already a server called linear/.test(body.textContent));

  // The Office page card opens the catalog
  push({ type: "mcp", ...view });
  click(sheet.querySelector('[data-act="close"]'));
  check("Close hides it", sheet.hidden);
  check("no script errors", errors.length === 0, errors.join("\n"));
  console.log(failures ? `\n${failures} FAILED` : "\nall passed");
  process.exit(failures ? 1 : 0);
})();
