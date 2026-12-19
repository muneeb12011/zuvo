"""
The MCP servers screen (mcp-ui.ts): connect any Model Context Protocol server without editing JSON.

What it does
- A small curated catalog (GitHub, Notion, Files, Git, Brave Search, web pages, Context7, Home Assistant...) with
  the exact command or URL each needs, plus "Add your own" for any command or URL.
- Test before saving: starts the server in a throwaway process, lists its tools, times the handshake and maps
  common failures to one plain sentence (Node.js missing, key refused, wrong URL, first-run download).
- Save, switch on/off, remove, switch single tools off, and choose when Zuvo asks first. Each change starts or
  stops only that server (integrations.load_one); the reverse engineering lab and everything else keep running.

Where things live
- The server's spec goes into integrations.json -> mcp_servers, the same file power users edit by hand.
- Keys never do. They go into the encrypted connections vault (DPAPI on Windows, connectors/vault.py) under
  "mcp.<name>", and the spec only holds ${vault:mcp.<name>/<KEY>}. Nothing here returns a key to the HUD: a set
  key shows as its hint ("••••1a2b"), an empty box means "keep the saved one", and keys are scrubbed from every
  error a server prints.

The re-lab server belongs to the lab card (relab.py): it can be tested, switched off and have tools switched off
here, but not edited or removed.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from urllib.parse import urlparse

from . import integrations
from .integrations.mcp_client import MCPError

logger = logging.getLogger(__name__)

MANAGED = {"re-lab": "Managed by the reverse engineering lab card"}
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
HEADER_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")
SECRETISH = re.compile(r"(token|key|secret|password|passwd|auth|bearer|pat|cookie|credential)", re.I)
CONFIRM_MODES = ("auto", "always", "never")
TEST_TIMEOUT = 90.0  # the first start of an npx/uvx server downloads it
_file_lock = threading.Lock()

GROUPS = ("Code & docs", "Files & web", "Notes & knowledge", "Home & everyday")

# Each field fills {key} in args/env/url/headers. Secret fields become vault references, never plain text.
CATALOG: list[dict] = [
    {
        "id": "github", "name": "GitHub", "group": "Code & docs",
        "blurb": "Issues, pull requests, code search, repos and Actions, through GitHub's own hosted server.",
        "about": "GitHub: issues, pull requests, repos, code search, Actions runs and releases",
        "url": "https://api.githubcopilot.com/mcp/", "headers": {"Authorization": "Bearer {token}"},
        "fields": [{"key": "token", "label": "Personal access token", "secret": True, "placeholder": "github_pat_…",
                    "help": "Fine-grained token with the repos you want Zuvo to see."}],
        "key_url": "https://github.com/settings/personal-access-tokens/new",
        "docs_url": "https://github.com/github/github-mcp-server",
    },
    {
        "id": "git", "name": "Git repository", "group": "Code & docs",
        "blurb": "Status, diffs, history, branches and commits for one repository on this PC.",
        "about": "Git for one local repository: status, diff, log, branches, commit",
        "command": "uvx", "args": ["mcp-server-git", "--repository", "{folder}"],
        "fields": [{"key": "folder", "label": "Repository folder", "kind": "folder", "placeholder": "D:\\code\\my-app"}],
        "docs_url": "https://github.com/modelcontextprotocol/servers/tree/main/src/git",
    },
    {
        "id": "context7", "name": "Library docs (Context7)", "group": "Code & docs",
        "blurb": "Up-to-date documentation and examples for thousands of libraries, so code answers aren't stale.",
        "about": "current documentation and code examples for programming libraries",
        "url": "https://mcp.context7.com/mcp", "headers": {"CONTEXT7_API_KEY": "{key}"},
        "fields": [{"key": "key", "label": "API key", "secret": True, "optional": True,
                    "placeholder": "optional, for higher limits"}],
        "key_url": "https://context7.com/dashboard", "docs_url": "https://github.com/upstash/context7",
    },
    {
        "id": "files", "name": "Files on this PC", "group": "Files & web",
        "blurb": "Read, search, write and move files, limited to the one folder you choose.",
        "about": "files inside one chosen folder: read, search, write, move, list",
        "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "{folder}"],
        "fields": [{"key": "folder", "label": "Folder it may use", "kind": "folder", "placeholder": "D:\\work"}],
        "docs_url": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem",
    },
    {
        "id": "fetch", "name": "Read web pages", "group": "Files & web",
        "blurb": "Fetches any page and turns it into clean text, without opening a browser.",
        "about": "fetch a web page by URL and return it as markdown text",
        "command": "uvx", "args": ["mcp-server-fetch"], "fields": [],
        "docs_url": "https://github.com/modelcontextprotocol/servers/tree/main/src/fetch",
    },
    {
        "id": "brave", "name": "Brave Search", "group": "Files & web",
        "blurb": "Private web, news, image and local search with Brave's own index. Free plan available.",
        "about": "Brave web, news, image, video and local search",
        "command": "npx", "args": ["-y", "@brave/brave-search-mcp-server"], "env": {"BRAVE_API_KEY": "{key}"},
        "fields": [{"key": "key", "label": "Brave Search API key", "secret": True, "placeholder": "BSA…"}],
        "key_url": "https://brave.com/search/api/", "docs_url": "https://github.com/brave/brave-search-mcp-server",
    },
    {
        "id": "notion", "name": "Notion", "group": "Notes & knowledge",
        "blurb": "Search, read and update the Notion pages and databases you share with the integration.",
        "about": "Notion: search, read and update pages and databases",
        "command": "npx", "args": ["-y", "@notionhq/notion-mcp-server"], "env": {"NOTION_TOKEN": "{token}"},
        "fields": [{"key": "token", "label": "Internal integration secret", "secret": True, "placeholder": "ntn_…",
                    "help": "Then share the pages Zuvo may use with that integration in Notion."}],
        "key_url": "https://www.notion.so/profile/integrations",
        "docs_url": "https://github.com/makenotion/notion-mcp-server",
    },
    {
        "id": "memory", "name": "Knowledge graph", "group": "Notes & knowledge",
        "blurb": "A shared memory of people, projects and facts as a graph that other AI apps can use too.",
        "about": "a knowledge graph of entities, relations and observations",
        "command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"], "fields": [],
        "docs_url": "https://github.com/modelcontextprotocol/servers/tree/main/src/memory",
    },
    {
        "id": "home_assistant", "name": "Home Assistant", "group": "Home & everyday", "confirm": "always",
        "blurb": "Lights, switches, climate and scenes through Home Assistant's built-in MCP server.",
        "about": "Home Assistant smart home: lights, switches, climate, scenes, sensors",
        "url": "{url}/api/mcp", "headers": {"Authorization": "Bearer {token}"},
        "fields": [{"key": "url", "label": "Home Assistant address", "kind": "url",
                    "placeholder": "http://homeassistant.local:8123"},
                   {"key": "token", "label": "Long-lived access token", "secret": True, "placeholder": "eyJ…",
                    "help": "Profile > Security > Long-lived access tokens. Add the MCP Server integration first."}],
        "key_url": "https://www.home-assistant.io/integrations/mcp_server/",
        "docs_url": "https://www.home-assistant.io/integrations/mcp_server/",
    },
    {
        "id": "time", "name": "Time zones", "group": "Home & everyday",
        "blurb": "Current time anywhere and exact conversions between time zones.",
        "about": "current time in any time zone and conversions between zones",
        "command": "uvx", "args": ["mcp-server-time"], "fields": [],
        "docs_url": "https://github.com/modelcontextprotocol/servers/tree/main/src/time",
    },
]
_BY_ID = {c["id"]: c for c in CATALOG}


class HubError(ValueError):
    """A problem the user can fix; the message is shown as is."""


# ------------------------------------------------------------------ small helpers


def _vault():
    from .connectors import vault

    return vault


def _cid(name: str) -> str:
    return f"mcp.{name}"


def _ref(name: str, key: str) -> str:
    return f"${{vault:{_cid(name)}/{key}}}"


def _vault_key(raw: str) -> str:
    return re.sub(r"\W", "_", raw)[:64] or "KEY"


def runtime_of(spec: dict) -> str:
    cmd = os.path.basename(str(spec.get("command") or "")).lower()
    if cmd in ("npx", "npx.cmd", "node", "node.exe"):
        return "node"
    if cmd in ("uvx", "uvx.exe", "uv", "uv.exe"):
        return "uv"
    if cmd in ("docker", "docker.exe"):
        return "docker"
    return ""


def runtimes() -> dict:
    uv = bool(shutil.which("uvx"))
    if not uv:
        try:
            from . import relab_pack

            uv = relab_pack._uv() is not None
        except Exception:
            uv = False
    return {"node": bool(shutil.which("npx")), "uv": uv, "docker": bool(shutil.which("docker"))}


def _read() -> dict:
    cfg = integrations.read_config()
    if not isinstance(cfg.get("mcp_servers"), dict):
        cfg["mcp_servers"] = {}
    return cfg


def _write(cfg: dict) -> None:
    path = integrations.INTEGRATIONS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    cfg.setdefault("http_actions", [])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _masked(text: str) -> str:
    return integrations._VAULT_REF.sub("••••", re.sub(r"\$\{(\w+)\}", r"$\1", text))


def _target(spec: dict) -> str:
    """What the row shows: the command line or the address, with every secret as ••••."""
    if spec.get("url"):
        u = urlparse(_masked(str(spec["url"])))
        return f"{u.scheme}://{u.netloc}{u.path}" if u.netloc else _masked(str(spec["url"]))
    return _masked(" ".join([str(spec.get("command", ""))] + [str(a) for a in spec.get("args", [])]))[:220]


def _risk(tool: dict) -> str:
    return "changes" if integrations._risky(tool) else "read"


def hint_for(error: str, spec: dict | None = None) -> str:
    """One plain sentence for the failures people actually hit."""
    e = error.lower()
    rt = runtime_of(spec or {})
    if "was not found on this pc" in e or "no such file" in e:
        if rt == "node":
            return "This server needs Node.js. Install the LTS version from nodejs.org, restart Zuvo, then test again."
        if rt == "uv":
            return "This server needs uv. Install it (winget install astral-sh.uv), then test again."
        return "That program isn't installed or isn't on PATH. Use its full path."
    if "http 401" in e or "http 403" in e or "unauthorized" in e or "forbidden" in e:
        return "The server refused the key. Check it is correct, not expired, and has the access this needs."
    if "http 404" in e or "http 405" in e:
        return "Nothing answers MCP at that address. Check the URL; many servers end in /mcp."
    if "timed out" in e:
        return ("No answer in time. The first start of an npx or uvx server downloads it, so test once more; "
                "on a slow line raise the wait time.")
    if "connectionerror" in e or "max retries" in e or "name resolution" in e or "connection refused" in e:
        return "Couldn't reach that address from this PC. Check it is running and the address is right."
    if "exited" in e:
        return "The server stopped while starting. Its last output is above; a missing key or folder is the usual cause."
    if "ssl" in e or "certificate" in e:
        return "The address has a certificate problem. Check it uses a valid https certificate."
    return ""


# ------------------------------------------------------------------ building a spec from the form


def _clean_values(values) -> dict:
    return {str(k)[:40]: str(v).strip()[:4000] for k, v in (values or {}).items()} if isinstance(values, dict) else {}


def _check_url(url: str) -> str:
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.netloc:
        raise HubError("The address must start with https:// (or http:// on your own network).")
    return url


def _build_catalog(name: str, entry: dict, values: dict, saved: dict) -> tuple[dict, dict]:
    secrets: dict[str, str] = {}
    plain: dict[str, str] = {}
    missing_optional: set[str] = set()
    for f in entry.get("fields", []):
        key, v = f["key"], values.get(f["key"], "")
        if f.get("secret"):
            if v:
                secrets[key] = v
            elif not saved.get(key):
                if not f.get("optional"):
                    raise HubError(f"{f['label']} is needed.")
                missing_optional.add(key)
            continue
        if not v and not f.get("optional"):
            raise HubError(f"{f['label']} is needed.")
        if f.get("kind") == "folder" and v and not os.path.isdir(v):
            raise HubError(f"The folder {v} doesn't exist on this PC.")
        if f.get("kind") == "url" and v:
            v = _check_url(v.rstrip("/"))
        plain[key] = v

    def fill(text: str) -> str | None:
        for key in re.findall(r"\{(\w+)\}", text):
            if key in missing_optional:
                return None
            if key in plain:
                text = text.replace(f"{{{key}}}", plain[key])
            else:
                text = text.replace(f"{{{key}}}", _ref(name, key))
        return text

    spec: dict = {}
    if entry.get("url"):
        spec["url"] = _check_url(fill(entry["url"]) or "")
        headers = {k: fill(v) for k, v in (entry.get("headers") or {}).items()}
        if any(v is not None for v in headers.values()):
            spec["headers"] = {k: v for k, v in headers.items() if v is not None}
    else:
        spec["command"] = entry["command"]
        spec["args"] = [a for a in (fill(x) for x in entry.get("args", [])) if a is not None]
        env = {k: fill(v) for k, v in (entry.get("env") or {}).items()}
        if any(v is not None for v in env.values()):
            spec["env"] = {k: v for k, v in env.items() if v is not None}
    spec["confirm"] = entry.get("confirm", "auto")
    spec["_catalog"] = entry["id"]
    spec["_title"] = entry["name"]
    spec["_about"] = entry["about"]
    spec["_values"] = plain
    return spec, secrets


def _rows(raw, key_re: re.Pattern, what: str) -> list[dict]:
    out = []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict):
            continue
        key = str(r.get("key", "")).strip()
        if not key:
            continue
        if not key_re.match(key):
            raise HubError(f"'{key[:40]}' isn't a valid {what} name.")
        out.append({"key": key, "value": str(r.get("value", ""))[:4000], "secret": bool(r.get("secret"))})
    return out


def _build_custom(name: str, c: dict, saved: dict) -> tuple[dict, dict]:
    if not isinstance(c, dict):
        raise HubError("Fill in the command or the address.")
    secrets: dict[str, str] = {}

    def value_of(row: dict) -> str:
        vk = _vault_key(row["key"])
        if row["secret"]:
            if row["value"]:
                secrets[vk] = row["value"]
            elif not saved.get(vk):
                raise HubError(f"{row['key']} needs a value.")
            return _ref(name, vk)
        return row["value"]

    spec: dict = {}
    if c.get("transport") == "http":
        spec["url"] = _check_url(str(c.get("url", "")).strip())
        headers = {r["key"]: value_of(r) for r in _rows(c.get("headers"), HEADER_RE, "header")}
        if headers:
            spec["headers"] = headers
    else:
        command = str(c.get("command", "")).strip().strip('"')
        if not command:
            raise HubError("Fill in the command that starts the server, for example npx or uvx.")
        args = c.get("args")
        if isinstance(args, str):
            args = [a for a in args.splitlines()]
        spec["command"] = command[:400]
        spec["args"] = [str(a).strip()[:1000] for a in (args or []) if str(a).strip()][:40]
        env = {r["key"]: value_of(r) for r in _rows(c.get("env"), ENV_KEY_RE, "variable")}
        if env:
            spec["env"] = env
        cwd = str(c.get("cwd", "")).strip()
        if cwd:
            if not os.path.isdir(cwd):
                raise HubError(f"The folder {cwd} doesn't exist on this PC.")
            spec["cwd"] = cwd
    spec["confirm"] = "auto"
    about = str(c.get("about", "")).strip()[:200]
    if about:
        spec["_about"] = about
    return spec, secrets


def build(payload: dict, existing: dict | None = None) -> tuple[str, dict, dict]:
    """(name, spec, new secrets) from the screen's form. Secrets are returned separately and the spec only
    references them. `existing` is the saved spec when editing, so its switches and tool choices survive."""
    name = str(payload.get("name", "")).strip().lower()
    if not NAME_RE.match(name):
        raise HubError("Give it a short name: lowercase letters, numbers, - or _, starting with a letter.")
    if name in MANAGED:
        raise HubError(f"{name} is {MANAGED[name].lower()}; change it there.")
    saved = _vault().get(_cid(name))
    cat = str(payload.get("catalog", "") or "")
    if cat:
        entry = _BY_ID.get(cat)
        if not entry:
            raise HubError("That catalog entry doesn't exist.")
        spec, secrets = _build_catalog(name, entry, _clean_values(payload.get("values")), saved)
    else:
        spec, secrets = _build_custom(name, payload.get("custom") or {}, saved)
    timeout = payload.get("timeout")
    if isinstance(timeout, int | float) and not isinstance(timeout, bool):
        spec["timeout"] = max(10, min(600, int(timeout)))
    elif spec.get("command"):
        spec["timeout"] = 120  # leaves room for the first npx/uvx download
    mode = payload.get("confirm")
    if mode in CONFIRM_MODES:
        spec["confirm"] = mode
    if existing:
        for key in ("enabled", "disabled_tools", "only_tools"):
            if key in existing:
                spec[key] = existing[key]
        if "confirm" not in payload and existing.get("confirm") in CONFIRM_MODES:
            spec["confirm"] = existing["confirm"]
    spec.setdefault("enabled", True)
    return name, spec, secrets


def _referenced_keys(spec: dict, name: str) -> set[str]:
    blob = json.dumps(spec)
    return {m.group(2) for m in integrations._VAULT_REF.finditer(blob) if m.group(1) == _cid(name)}


# ------------------------------------------------------------------ actions


def test(payload: dict) -> dict:
    """Start the server from the form (or the saved spec when only `name` is given) in a throwaway process,
    list its tools, close it. Nothing is saved. Blocking."""
    secrets: dict = {}
    try:
        if payload.get("saved"):
            name = str(payload.get("name", ""))
            spec = (_read()["mcp_servers"]).get(name)
            if not isinstance(spec, dict):
                raise HubError("That server isn't saved.")
        else:
            existing = (_read()["mcp_servers"]).get(str(payload.get("name", "")).strip().lower())
            name, spec, secrets = build(payload, existing if isinstance(existing, dict) else None)
    except HubError as e:
        return {"ok": False, "error": str(e), "hint": ""}
    except ValueError as e:  # broken integrations.json
        return {"ok": False, "error": str(e), "hint": "Fix integrations.json or remove the broken part."}
    values = integrations.secret_values(spec, secrets)
    expanded = integrations._expand_env(spec, secrets)
    expanded["timeout"] = max(float(expanded.get("timeout", 60)), TEST_TIMEOUT)
    t0 = time.perf_counter()
    client = None
    try:
        client = integrations.make_client(f"{name}", expanded)
        client.start()
        tools = [t for t in client.list_tools() if isinstance(t, dict) and t.get("name")]
    except Exception as e:  # anything a server or the network throws is shown, scrubbed of keys
        err = integrations.scrub(str(e) if isinstance(e, MCPError) else f"{type(e).__name__}: {e}", values)[:600]
        return {"ok": False, "error": err, "hint": hint_for(err, spec),
                "ms": round((time.perf_counter() - t0) * 1000)}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
    info = client.server_info or {}
    warn = ""
    if str(expanded.get("url", "")).startswith("http://") and (spec.get("headers") or secrets) and not _local(expanded["url"]):
        warn = "This address isn't https, so the key travels unencrypted. Use it only on your own network."
    return {"ok": True, "ms": round((time.perf_counter() - t0) * 1000), "server": str(info.get("name", ""))[:80],
            "version": str(info.get("version", ""))[:40], "warning": warn,
            "tools": [{"name": t["name"], "description": str(t.get("description") or "")[:160], "risk": _risk(t)}
                      for t in tools][:400]}


def _local(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local") or host.startswith(
        ("192.168.", "10.")) or bool(re.match(r"^172\.(1[6-9]|2\d|3[01])\.", host))


def save(payload: dict) -> dict:
    """Write the server (keys to the vault), then start only it. Blocking."""
    with _file_lock:
        cfg = _read()
        servers = cfg["mcp_servers"]
        name = str(payload.get("name", "")).strip().lower()
        existing = servers.get(name)
        if payload.get("new") and existing is not None:
            raise HubError(f"There is already a server called {name}. Pick another name, or edit that one.")
        name, spec, secrets = build(payload, existing if isinstance(existing, dict) else None)
        vault = _vault()
        keep = _referenced_keys(spec, name)
        stored = {k: v for k, v in {**vault.get(_cid(name)), **secrets}.items() if k in keep}
        if stored:
            vault.put(_cid(name), stored)
        else:
            vault.remove(_cid(name))
        servers[name] = spec
        _write(cfg)
    entry = integrations.load_one(name) or {}
    return {"name": name, "entry": _public_entry(entry, spec)}


def set_enabled(name: str, on: bool) -> dict:
    with _file_lock:
        cfg = _read()
        spec = cfg["mcp_servers"].get(name)
        if not isinstance(spec, dict):
            raise HubError("That server isn't saved.")
        spec["enabled"] = bool(on)
        _write(cfg)
    if on:
        return integrations.load_one(name) or {}
    integrations.load_one(name)  # records it as disabled and stops it
    return {"name": name, "status": "disabled"}


def remove(name: str) -> None:
    if name in MANAGED:
        raise HubError(f"{name} is {MANAGED[name].lower()}.")
    with _file_lock:
        cfg = _read()
        if cfg["mcp_servers"].pop(name, None) is None:
            raise HubError("That server isn't saved.")
        _write(cfg)
        _vault().remove(_cid(name))
    integrations.unload_one(name)


def set_tool(name: str, tool: str, on: bool) -> int:
    with _file_lock:
        cfg = _read()
        spec = cfg["mcp_servers"].get(name)
        if not isinstance(spec, dict):
            raise HubError("That server isn't saved.")
        off = [t for t in spec.get("disabled_tools") or [] if t != tool]
        if not on:
            off.append(tool)
        if off:
            spec["disabled_tools"] = sorted(set(off))
        else:
            spec.pop("disabled_tools", None)
        _write(cfg)
    return integrations.apply_filters(name)


def set_confirm(name: str, mode: str) -> None:
    if mode not in CONFIRM_MODES:
        raise HubError("Pick auto, always or never.")
    with _file_lock:
        cfg = _read()
        spec = cfg["mcp_servers"].get(name)
        if not isinstance(spec, dict):
            raise HubError("That server isn't saved.")
        spec["confirm"] = mode
        _write(cfg)
    integrations.apply_filters(name)


def reconnect(name: str) -> dict:
    return integrations.load_one(name) or {}


# ------------------------------------------------------------------ the view


def _public_entry(entry: dict, spec: dict) -> dict:
    err = integrations.scrub(str(entry.get("error", "")), integrations.secret_values(spec))
    return {"status": entry.get("status", "unknown"), "tools": int(entry.get("tools") or 0),
            "offered": int(entry.get("offered") or 0), "ms": int(entry.get("ms") or 0),
            "server": entry.get("detail", ""), "version": entry.get("version", ""),
            "error": err, "hint": hint_for(err, spec) if err else ""}


def _server_view(name: str, spec: dict, status: dict, rt: dict) -> dict:
    disabled = set(spec.get("disabled_tools") or [])
    allow = set(spec.get("only_tools") or [])
    tools = [{"name": t["name"], "description": str(t.get("description") or "")[:160], "risk": _risk(t),
              "on": t["name"] not in disabled and (not allow or t["name"] in allow)}
             for t in integrations.tool_index(name)]
    saved = _vault().get(_cid(name))
    vault_hint = _vault().hint
    cat = _BY_ID.get(str(spec.get("_catalog", "")))
    enabled = bool(spec.get("enabled", True))
    st = status or {"status": "disabled" if not enabled else "starting"}
    need = runtime_of(spec)
    view = {
        "name": name,
        "title": spec.get("_title") or (cat["name"] if cat else name),
        "catalog": cat["id"] if cat else "",
        "transport": "http" if spec.get("url") else "stdio",
        "target": _target(spec),
        "about": str(spec.get("_about", ""))[:200],
        "enabled": enabled,
        "confirm": spec.get("confirm", "auto") if spec.get("confirm") in CONFIRM_MODES else "auto",
        "managed": MANAGED.get(name, ""),
        "runtime": need,
        "runtime_ok": rt.get(need, True) if need else True,
        "secrets": [{"key": k, "hint": vault_hint(str(v))} for k, v in saved.items()],
        "values": dict(spec.get("_values") or {}),
        "tools_list": tools,
        "stats": integrations.stats(name),
        **_public_entry(st, spec),
    }
    if not cat:  # the custom form needs the spec back, with every secret left as a reference
        view["custom"] = {
            "transport": view["transport"], "url": spec.get("url", ""), "command": spec.get("command", ""),
            "args": [str(a) for a in spec.get("args", [])], "cwd": spec.get("cwd", ""),
            "env": [{"key": k, "value": "" if integrations._VAULT_REF.search(str(v)) else str(v),
                     "secret": bool(integrations._VAULT_REF.search(str(v)))} for k, v in (spec.get("env") or {}).items()],
            "headers": [{"key": k, "value": "" if integrations._VAULT_REF.search(str(v)) else str(v),
                         "secret": bool(integrations._VAULT_REF.search(str(v)))}
                        for k, v in (spec.get("headers") or {}).items()],
        }
    return view


def view() -> dict:
    rt = runtimes()
    error = ""
    try:
        servers = {n: s for n, s in _read()["mcp_servers"].items() if not n.startswith("_") and isinstance(s, dict)}
    except ValueError as e:
        servers, error = {}, str(e)
    status = {s["name"]: s for s in integrations.current_status() if s.get("kind") == "mcp"}
    rows = [_server_view(n, s, status.get(n, {}), rt) for n, s in servers.items()]
    rows.sort(key=lambda r: (r["managed"] == "", not r["enabled"], r["title"].lower()))
    installed = {r["catalog"]: r["name"] for r in rows if r["catalog"]}
    for r in rows:  # hand-written entries named like a catalog server count as that server
        if not r["catalog"] and r["name"] in _BY_ID and r["name"] not in installed:
            installed[r["name"]] = r["name"]
    catalog = []
    for c in CATALOG:
        need = runtime_of(c)
        catalog.append({
            "id": c["id"], "name": c["name"], "group": c["group"], "blurb": c["blurb"],
            "transport": "http" if c.get("url") else "stdio", "runtime": need,
            "runtime_ok": rt.get(need, True) if need else True,
            "fields": [{"key": f["key"], "label": f["label"], "secret": bool(f.get("secret")),
                        "optional": bool(f.get("optional")), "kind": f.get("kind", "secret" if f.get("secret") else "text"),
                        "placeholder": f.get("placeholder", ""), "help": f.get("help", "")} for f in c.get("fields", [])],
            "key_url": c.get("key_url", ""), "docs_url": c.get("docs_url", ""),
            "installed": installed.get(c["id"], ""),
        })
    from .connectors import vault

    return {"type": "mcp", "servers": rows, "catalog": catalog, "groups": list(GROUPS), "runtimes": rt,
            "vault": vault.scheme(), "error": error}
