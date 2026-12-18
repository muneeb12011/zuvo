"""
The reverse engineering lab link: palimpsest's re-lab MCP server, plugged into Zuvo without merging any code.

palimpsest (the user's own project) runs `mcp_server.py` over stdio; integrations.py starts it from
integrations.json -> mcp_servers -> "re-lab", and its ~35 read-only tools (triage_binary, decompile_function,
map_data_storage, emulate_function, diff_versions...) become Zuvo tools named re_lab_<tool>, in the tool group
"mcp:re-lab". Their approvals come from the server's own annotations (readOnlyHint / destructiveHint).

link(folder) checks the folder really is re-lab, then merges the block into the user's integrations.json (other
servers untouched; written atomically) and reloads. status() feeds the Office & Automation card.
For users without their own palimpsest folder, relab_pack.py downloads the signed lab and links it here.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

NAME = "re-lab"
GROUP = "mcp:re-lab"
PREFIX = "re_lab_"
DEFAULT_DIRS = (r"D:\transfer\automation tool\palimpsest", r"D:\palimpsest", r"C:\palimpsest")


class LinkError(Exception):
    pass


def python_of(folder: Path) -> Path:
    win = folder / ".venv" / "Scripts" / "python.exe"
    return win if win.exists() or os.name == "nt" else folder / ".venv" / "bin" / "python"


def check(folder: str, python: str = "") -> Path:
    f = Path(os.path.expandvars(os.path.expanduser(folder.strip().strip('"')))) if folder else None
    if f is None or not f.is_dir():
        raise LinkError(f"There's no folder at {folder or '(none given)'}.")
    if not (f / "mcp_server.py").is_file():
        raise LinkError(f"{f} has no mcp_server.py, so it isn't the re-lab folder (palimpsest).")
    if not (Path(python) if python else python_of(f)).is_file():
        raise LinkError(f"re-lab isn't installed in {f} yet: run install.cmd in that folder first.")
    return f


def block(folder: Path, python: str = "", env: dict | None = None) -> dict:
    b = {"command": python or str(python_of(folder)), "args": [str(folder / "mcp_server.py")], "cwd": str(folder),
         "timeout": 120, "confirm": "auto"}
    if env:
        b["env"] = dict(env)
    return b


def find() -> str:
    """The first default place where re-lab is installed, or ''."""
    for d in [os.environ.get("JARVIS_RELAB_DIR", "")] + list(DEFAULT_DIRS):
        if d:
            try:
                return str(check(d))
            except LinkError:
                continue
    return ""


def link(folder: str = "", python: str = "", env: dict | None = None) -> dict:
    """Point integrations.json at a re-lab folder (the user's own, or the one relab_pack downloaded) and load it.
    python/env: the interpreter and environment to run it with (default: the folder's own .venv)."""
    from . import integrations

    f = check(folder or find() or "", python)
    integrations.INTEGRATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    cfg = integrations.read_config()
    cfg.setdefault("mcp_servers", {})[NAME] = block(f, python, env)
    cfg.setdefault("http_actions", [])
    path = integrations.INTEGRATIONS_FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    status = integrations.load()
    mine = next((s for s in status if s.get("name") == NAME), {})
    return {"folder": str(f), "status": mine.get("status", "unknown"), "tools": int(mine.get("tools") or 0),
            "error": mine.get("error", "")}


def status() -> dict:
    """{linked, tools, error} for the Office card, without starting anything."""
    from . import integrations
    from .tools import REGISTRY

    try:
        cfg = integrations.read_config()
    except Exception as e:  # a broken integrations.json
        return {"linked": False, "tools": 0, "error": str(e)}
    linked = NAME in (cfg.get("mcp_servers") or {})
    n = sum(1 for t in REGISTRY.values() if t.source == GROUP)
    err = next((s.get("error", "") for s in integrations.current_status() if s.get("name") == NAME
                and s.get("status") == "error"), "") if linked else ""
    from . import relab_pack

    st = relab_pack.state() if linked else {}
    return {"linked": linked, "tools": n, "error": err, "source": st.get("source", ""), "version": st.get("version", "")}
