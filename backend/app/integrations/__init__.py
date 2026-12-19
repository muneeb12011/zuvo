"""
Integration system - three ways to plug anything into Zuvo, no core edits:

1. MCP servers   (integrations.json -> "mcp_servers")
   Any Model Context Protocol server: GitHub, Notion, Slack, Google Drive,
   Spotify, Home Assistant, Postgres, Playwright... local (command) or
   remote (url). Every tool the server exposes becomes a Zuvo tool.

2. HTTP actions  (integrations.json -> "http_actions")
   Any REST API or webhook, declared in JSON: Home Assistant, n8n, Zapier,
   IFTTT, your own backend. {param} placeholders are filled by Zuvo.

3. Python plugins (backend/plugins/*.py)
   Write a function, decorate it with @tool, drop the file in. Full Python.

Secrets: write ${NAME} in integrations.json and put NAME=... in backend/.env,
so tokens never live in the JSON file. Servers added on the MCP screen (mcp_hub.py) keep
theirs in the encrypted connections vault instead and reference them as ${vault:<id>/<KEY>}.

Reload without restarting: Settings > Integrations > Reload, or say
"Zuvo, reload integrations".
"""

from __future__ import annotations

import concurrent.futures as cf
import importlib.util
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

import requests

from .. import config
from .. import tools as tools_pkg
from ..autonomy import HardConfirm
from ..tools import REGISTRY, Tool, ToolResult
from .mcp_client import HttpMCP, MCPError, StdioMCP, _Base

logger = logging.getLogger(__name__)

INTEGRATIONS_FILE = config.DATA_DIR / "integrations.json"
PLUGINS_DIR = config.DATA_DIR / "plugins"

_clients: dict[str, _Base] = {}
_status: list[dict] = []
_specs: dict[str, dict] = {}  # each running server's spec as written (secrets still as references)
_tool_index: dict[str, list[dict]] = {}  # every tool each server offers, including ones switched off
_about: dict[str, str] = {}  # one line per server for enable_tools ("_about" in its spec)
_stats: dict[str, dict] = {}  # calls, errors, average time and restarts per server (this run only)
_lock = threading.RLock()  # full reloads and single-server changes never interleave
_revive_lock = threading.Lock()

_MUTATING = re.compile(
    r"(create|delete|remove|send|post|update|write|edit|push|merge|move|rename|pay|"
    r"transfer|archive|close|cancel|invite|publish|comment|reply|upload|set_|add_)",
    re.I,
)


# ------------------------------------------------------------------ helpers


_VAULT_REF = re.compile(r"\$\{vault:([\w.\-]+)/(\w+)\}")


def _vault_get(cid: str) -> dict:
    try:
        from ..connectors import vault

        return vault.get(cid)
    except Exception:  # an unreadable vault must not stop other integrations loading
        logger.exception("Couldn't read the vault entry %s", cid)
        return {}


def _expand_env(value: Any, secrets: dict | None = None) -> Any:
    """Replace ${vault:<id>/<KEY>} with the vault's value (or `secrets[KEY]`, for testing a form before it is
    saved) and ${NAME} with environment values (backend/.env is already loaded)."""
    if isinstance(value, str):
        def vault_ref(m: re.Match) -> str:
            if secrets and secrets.get(m.group(2)):
                return str(secrets[m.group(2)])
            return str(_vault_get(m.group(1)).get(m.group(2), ""))

        value = _VAULT_REF.sub(vault_ref, value)
        return re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _expand_env(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v, secrets) for v in value]
    return value


def secret_values(spec: Any, secrets: dict | None = None) -> list[str]:
    """The real values behind a spec's vault references, longest first, so they can be scrubbed from errors."""
    found: set[str] = set()

    def walk(v: Any) -> None:
        if isinstance(v, str):
            for m in _VAULT_REF.finditer(v):
                real = (secrets or {}).get(m.group(2)) or _vault_get(m.group(1)).get(m.group(2), "")
                if len(str(real)) >= 4:
                    found.add(str(real))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(spec)
    return sorted(found, key=len, reverse=True)


def scrub(text: str, values: list[str]) -> str:
    for v in values:
        text = text.replace(v, "••••")
    return text


def _fill(value: Any, args: dict) -> Any:
    """Fill {param} placeholders. A string that is exactly "{param}" keeps the arg's type."""
    if isinstance(value, str):
        whole = re.fullmatch(r"\{(\w+)\}", value)
        if whole and whole.group(1) in args:
            return args[whole.group(1)]
        return re.sub(r"\{(\w+)\}", lambda m: str(args.get(m.group(1), m.group(0))), value)
    if isinstance(value, dict):
        return {k: _fill(v, args) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, args) for v in value]
    return value


def _safe_name(*parts: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_]", "_", "_".join(p for p in parts if p))
    if not re.match(r"[a-zA-Z_]", name):
        name = "x_" + name
    return name[:64]


def _object_schema(schema: Any) -> dict:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        return {"type": "object", "properties": {}}
    out = {"type": "object", "properties": schema.get("properties", {}) or {}}
    if schema.get("required"):
        out["required"] = [r for r in schema["required"] if r in out["properties"]]
    return out


def _seed_data_dir() -> None:
    """Installed builds: give a fresh data folder the example integrations file and plugins once."""
    if config.DATA_DIR == config.BACKEND_DIR:
        return
    src = config.BACKEND_DIR / "integrations.json"
    if not INTEGRATIONS_FILE.exists() and src.exists():
        INTEGRATIONS_FILE.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    if not PLUGINS_DIR.exists() and (config.BACKEND_DIR / "plugins").is_dir():
        PLUGINS_DIR.mkdir(parents=True)
        for f in (config.BACKEND_DIR / "plugins").glob("*.py"):
            (PLUGINS_DIR / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")


def read_config() -> dict:
    _seed_data_dir()
    if not INTEGRATIONS_FILE.exists():
        return {"mcp_servers": {}, "http_actions": []}
    try:
        return json.loads(INTEGRATIONS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"integrations.json is not valid JSON: {e}") from e


# ------------------------------------------------------------------ MCP


def _risky(tool: dict) -> bool:
    ann = tool.get("annotations") or {}
    return ann.get("destructiveHint") is True or (
        ann.get("readOnlyHint") is not True and bool(_MUTATING.search(tool["name"]))
    )


def _mcp_confirm_rule(server: str, tool: dict, mode: str):
    if mode == "never":
        return None
    if mode != "always" and not _risky(tool):
        return None
    return lambda a: HardConfirm(f"Let {server} run '{tool['name']}'?\n{json.dumps(a)[:300]}")


def resolve_command(command: str, args: list) -> tuple[str, list]:
    """`uvx` servers run on the uv that ships with Zuvo when uv isn't installed, so Python servers need nothing."""
    if command == "uvx" and not shutil.which("uvx"):
        try:
            from .. import relab_pack

            uv = relab_pack._uv()
        except Exception:
            uv = None
        if uv:
            return str(uv), ["tool", "run", *args]
    return command, list(args)


def make_client(name: str, spec: dict) -> _Base:
    """A client for an already expanded spec (not started)."""
    timeout = float(spec.get("timeout", 60))
    if spec.get("url"):
        return HttpMCP(name, spec["url"], spec.get("headers"), timeout)
    if spec.get("command"):
        command, args = resolve_command(str(spec["command"]), [str(a) for a in spec.get("args", [])])
        return StdioMCP(name, command, args, spec.get("env"), spec.get("cwd"), timeout)
    raise ValueError("needs either 'command' or 'url'")


def _record(name: str, ms: float, ok: bool) -> None:
    st = _stats.setdefault(name, {"calls": 0, "errors": 0, "total_ms": 0.0, "restarts": 0, "last": 0.0})
    st["calls"] += 1
    st["errors"] += 0 if ok else 1
    st["total_ms"] += ms
    st["last"] = time.time()


def stats(name: str) -> dict:
    st = _stats.get(name) or {}
    calls = int(st.get("calls", 0))
    return {"calls": calls, "errors": int(st.get("errors", 0)), "restarts": int(st.get("restarts", 0)),
            "avg_ms": round(st["total_ms"] / calls) if calls else 0, "last": st.get("last", 0.0)}


def _revive(name: str, dead: _Base) -> _Base:
    """A local server that crashed is started again once, on its next call, so one crash doesn't cost the tool."""
    with _revive_lock:
        current = _clients.get(name)
        if current is not None and current is not dead and current.alive:
            return current  # another call already brought it back
        spec = _specs.get(name)
        if spec is None:
            raise MCPError(f"{name} is not connected")
        try:
            dead.close()
        except Exception:
            pass
        client = make_client(name, _expand_env(spec))
        try:
            client.start()
        except Exception:
            client.close()
            raise
        _clients[name] = client
        _stats.setdefault(name, {"calls": 0, "errors": 0, "total_ms": 0.0, "restarts": 0, "last": 0.0})["restarts"] += 1
        logger.info("MCP %s restarted after it stopped", name)
        return client


def _call(name: str, tool: str, args: dict) -> ToolResult:
    client = _clients.get(name)
    if client is None:
        return ToolResult(f"{name} is not connected. Check it on the MCP servers screen.", ok=False)
    t0 = time.perf_counter()
    for attempt in (1, 2):
        try:
            if not client.alive:
                client = _revive(name, client)
            text, ok = client.call_tool(tool, args)
        except MCPError as e:
            if attempt == 1 and not client.alive:
                continue  # it died during the call: start it again and retry once
            _record(name, (time.perf_counter() - t0) * 1000, False)
            return ToolResult(scrub(str(e), secret_values(_specs.get(name))), ok=False)
        except (OSError, ValueError) as e:
            _record(name, (time.perf_counter() - t0) * 1000, False)
            return ToolResult(scrub(f"{name}: {e}", secret_values(_specs.get(name))), ok=False)
        _record(name, (time.perf_counter() - t0) * 1000, ok)
        return ToolResult(text[:12000], ok=ok)
    return ToolResult(f"{name} stopped and couldn't be restarted.", ok=False)  # pragma: no cover - loop returns


def _register(name: str) -> int:
    """(Re)register a running server's tools from its spec: only_tools, disabled_tools and confirm apply here,
    so switching one tool off or changing when to ask never restarts the server."""
    for key in [k for k, t in REGISTRY.items() if t.source == f"mcp:{name}"]:
        REGISTRY.pop(key, None)
    spec = _specs.get(name) or {}
    allow = set(spec.get("only_tools") or [])
    blocked = set(spec.get("disabled_tools") or [])
    mode = spec.get("confirm", "auto")
    count = 0
    for t in _tool_index.get(name, []):
        if (allow and t["name"] not in allow) or t["name"] in blocked:
            continue
        tool_name = _safe_name(name, t["name"])

        def run(_name=name, _tool=t["name"], **kwargs) -> ToolResult:
            return _call(_name, _tool, kwargs)

        REGISTRY[tool_name] = Tool(
            name=tool_name,
            description=f"[{name}] {(t.get('description') or t['name'])[:900]}",
            parameters=_object_schema(t.get("inputSchema")),
            func=run,
            category=f"mcp:{name}",
            confirm=_mcp_confirm_rule(name, t, mode),
            mutates=True,
            source=f"mcp:{name}",
        )
        count += 1
    return count


def _load_mcp(name: str, spec: dict) -> dict:
    t0 = time.perf_counter()
    try:
        client = make_client(name, _expand_env(spec))
    except MCPError as e:
        raise MCPError(scrub(str(e), secret_values(spec))) from None
    try:
        client.start()
        tools = client.list_tools()
    except Exception as e:
        client.close()
        raise MCPError(scrub(str(e), secret_values(spec))) from None
    ms = round((time.perf_counter() - t0) * 1000)
    _clients[name] = client
    _specs[name] = spec
    _tool_index[name] = [t for t in tools if isinstance(t, dict) and t.get("name")]
    _about[name] = str(spec.get("_about") or "")[:300]
    count = _register(name)
    info = client.server_info or {}
    return {"tools": count, "offered": len(_tool_index[name]), "detail": info.get("name", ""),
            "version": str(info.get("version", ""))[:40], "ms": ms}


def about(group: str) -> str:
    """enable_tools' line for an MCP group, from the server's "_about" (catalog servers have one)."""
    return _about.get(group.split(":", 1)[1], "") if group.startswith("mcp:") else ""


def tool_index(name: str) -> list[dict]:
    return list(_tool_index.get(name, []))


def _drop(name: str) -> None:
    client = _clients.pop(name, None)
    if client is not None:
        try:
            client.close()
        except Exception:
            pass
    for key in [k for k, t in REGISTRY.items() if t.source == f"mcp:{name}"]:
        REGISTRY.pop(key, None)
    _specs.pop(name, None)
    _tool_index.pop(name, None)
    _about.pop(name, None)


def _set_status(entry: dict | None, name: str) -> None:
    global _status
    rest = [s for s in _status if not (s.get("kind") == "mcp" and s.get("name") == name)]
    _status = rest + ([entry] if entry else [])


def load_one(name: str) -> dict | None:
    """Start (or restart) one MCP server from integrations.json without touching the others. Blocking.
    Returns its status entry, or None when it is no longer in the file."""
    with _lock:
        _drop(name)
        spec = (read_config().get("mcp_servers") or {}).get(name)
        if not isinstance(spec, dict):
            _set_status(None, name)
            return None
        if not spec.get("enabled", True):
            entry = {"name": name, "kind": "mcp", "status": "disabled", "tools": 0}
        else:
            try:
                entry = {"name": name, "kind": "mcp", "status": "connected", **_load_mcp(name, spec)}
            except Exception as e:
                entry = {"name": name, "kind": "mcp", "status": "error", "tools": 0,
                         "error": f"{type(e).__name__}: {e}"[:300]}
        _set_status(entry, name)
        return entry


def unload_one(name: str) -> None:
    with _lock:
        _drop(name)
        _set_status(None, name)


def apply_filters(name: str) -> int:
    """Re-read one running server's only_tools / disabled_tools / confirm and re-register its tools."""
    with _lock:
        if name not in _specs:
            return 0
        spec = (read_config().get("mcp_servers") or {}).get(name) or {}
        for key in ("only_tools", "disabled_tools", "confirm"):
            if key in spec:
                _specs[name][key] = spec[key]
            else:
                _specs[name].pop(key, None)
        n = _register(name)
        for s in _status:
            if s.get("kind") == "mcp" and s.get("name") == name:
                s["tools"] = n
        return n


# ------------------------------------------------------------------ HTTP actions


def _load_http_action(action: dict) -> int:
    name = _safe_name(action["name"])
    params = action.get("params", {})
    required = [k for k, v in params.items() if not v.get("optional")]
    props = {k: {kk: vv for kk, vv in v.items() if kk != "optional"} for k, v in params.items()}

    def run(**kwargs) -> ToolResult:
        spec = _expand_env(action)
        method = spec.get("method", "POST").upper()
        url = _fill(spec["url"], kwargs)
        headers = _fill(spec.get("headers", {}), kwargs)
        body = _fill(spec.get("body"), kwargs) if spec.get("body") is not None else None
        query = _fill(spec.get("query"), kwargs) if spec.get("query") else None
        body_text = _fill(spec.get("body_text"), kwargs) if spec.get("body_text") is not None else None
        resp = requests.request(
            method,
            url,
            headers=headers,
            params=query,
            json=body if body_text is None and method not in ("GET", "DELETE") else None,
            data=body_text.encode("utf-8") if isinstance(body_text, str) else None,
            timeout=float(spec.get("timeout", 20)),
        )
        text = resp.text[:6000] or "(empty response)"
        return ToolResult(f"HTTP {resp.status_code}\n{text}", ok=resp.ok)

    confirm = action.get("confirm", False)
    REGISTRY[name] = Tool(
        name=name,
        description=action.get("description", f"Call {action['url']}"),
        parameters={"type": "object", "properties": props, **({"required": required} if required else {})},
        func=run,
        category="http",
        confirm=(lambda a, n=name: HardConfirm(f"Run {n} with {json.dumps(a)[:200]}?")) if confirm else None,
        mutates=True,
        source=f"http:{name}",
    )
    return 1


# ------------------------------------------------------------------ plugins


def _load_plugin(path: Path) -> int:
    before = set(REGISTRY)
    mod_name = f"jarvis_plugin_{path.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if not spec or not spec.loader:
        raise ImportError("can't load")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    tools_pkg.set_source(f"plugin:{path.stem}")
    try:
        spec.loader.exec_module(module)
    finally:
        tools_pkg.set_source("builtin")
    return len(set(REGISTRY) - before)


# ------------------------------------------------------------------ orchestration


def shutdown() -> None:
    try:
        from .. import connectors

        connectors.close_all()
    except Exception:
        pass
    for c in _clients.values():
        try:
            c.close()
        except Exception:
            pass
    _clients.clear()
    _specs.clear()
    _tool_index.clear()
    _about.clear()


def load() -> list[dict]:
    """(Re)load every integration. Blocking - call from a worker thread."""
    with _lock:
        return _load_all()


def _load_all() -> list[dict]:
    global _status
    tools_pkg.load_all()
    shutdown()
    for key in [k for k, t in REGISTRY.items() if t.source != "builtin"]:
        REGISTRY.pop(key, None)

    status: list[dict] = []
    if str(config.BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(config.BACKEND_DIR))

    _seed_data_dir()
    try:  # installable connections: one file each in <data folder>/connectors/
        from .. import connectors

        for item in connectors.reload_plugins():
            if not item.get("ok"):
                status.append({"name": item["file"], "kind": "connection plugin", "status": "error",
                               "tools": 0, "error": item.get("message", "")})
    except Exception:
        logger.exception("Connection plugins failed to load")
    PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
    for path in sorted(PLUGINS_DIR.glob("*.py")):
        if path.name.startswith("_"):
            continue
        try:
            n = _load_plugin(path)
            status.append({"name": path.stem, "kind": "plugin", "status": "connected", "tools": n})
        except Exception as e:
            logger.exception("Plugin %s failed", path.name)
            status.append(
                {
                    "name": path.stem,
                    "kind": "plugin",
                    "status": "error",
                    "tools": 0,
                    "error": f"{type(e).__name__}: {e}",
                }
            )

    try:
        cfg = read_config()
    except ValueError as e:
        status.append({"name": "integrations.json", "kind": "config", "status": "error", "tools": 0, "error": str(e)})
        try:
            from .. import connectors

            status.extend(connectors.register_all())  # config error: connections still load
        except Exception:
            logger.exception("Connections failed to register")
        _status = status
        return status

    for action in cfg.get("http_actions", []):
        label = action.get("name", "?")
        if not action.get("enabled", True):
            status.append({"name": label, "kind": "http", "status": "disabled", "tools": 0})
            continue
        try:
            _load_http_action(action)
            status.append({"name": label, "kind": "http", "status": "connected", "tools": 1})
        except Exception as e:
            status.append({"name": label, "kind": "http", "status": "error", "tools": 0, "error": str(e)})

    servers = {n: s for n, s in cfg.get("mcp_servers", {}).items() if not n.startswith("_")}
    for name, spec in servers.items():
        if not spec.get("enabled", True):
            status.append({"name": name, "kind": "mcp", "status": "disabled", "tools": 0})
    enabled = {n: s for n, s in servers.items() if s.get("enabled", True)}
    if enabled:
        with cf.ThreadPoolExecutor(max_workers=min(8, len(enabled))) as pool:
            futures = {pool.submit(_load_mcp, n, s): n for n, s in enabled.items()}
            for fut in cf.as_completed(futures):
                name = futures[fut]
                try:
                    info = fut.result()
                    status.append({"name": name, "kind": "mcp", "status": "connected", **info})
                    logger.info("MCP %s connected: %d tools", name, info["tools"])
                except Exception as e:
                    logger.warning("MCP %s failed: %s", name, e)
                    status.append(
                        {
                            "name": name,
                            "kind": "mcp",
                            "status": "error",
                            "tools": 0,
                            "error": f"{type(e).__name__}: {e}"[:300],
                        }
                    )
    try:
        from .. import connectors

        status.extend(connectors.register_all())
    except Exception as e:  # a broken connection must never stop the rest loading
        logger.exception("Connections failed to register")
        status.append({"name": "connections", "kind": "connection", "status": "error", "tools": 0, "error": str(e)[:300]})
    _status = status
    return status


def current_status() -> list[dict]:
    return list(_status)
