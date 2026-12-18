"""Reverse engineering tools (REVERSE.md). All of them only read; nothing is patched or sent."""

from __future__ import annotations

from .. import reverse
from . import ToolResult, tool

_USE = (" For the user's own software and software they use for their work (get their data out, automate or connect "
        "it, check what it does). Never for cracking, licence/activation/DRM bypass or other people's private data.")


def _run(fn, *a, **k) -> ToolResult:
    try:
        return ToolResult(fn(*a, **k))
    except (FileNotFoundError, ValueError) as e:
        return ToolResult(str(e), ok=False)
    except Exception as e:  # odd files must never crash a turn
        return ToolResult(f"Couldn't read it: {type(e).__name__}: {str(e)[:200]}", ok=False)


@tool(
    "re_inspect",
    "Reverse engineer a program (.exe/.dll), an installed app's folder, or any unknown file: what it's built with "
    "(.NET, Delphi, VB6, Electron, Python, Java, FoxPro, Access...), version and signer, what it can do (internet, "
    "database, registry, keyboard hooks, other programs' memory), .NET screens/classes/actions and the SQL and "
    "connection strings in its code, installers and packers, its data files and settings, where it keeps data "
    "(AppData, ProgramData, registry), and the structure of unknown binary files." + _USE,
    {"path": {"type": "string", "description": "file or folder, e.g. C:\\Program Files\\Busy\\busy.exe"}},
    ["path"],
    category="reverse",
    parallel_safe=True,
)
def re_inspect(path: str) -> ToolResult:
    return _run(reverse.inspect, path)


@tool(
    "re_strings",
    "The readable text hidden inside any file or program, sorted: web addresses, API paths, SQL, connection "
    "strings, registry keys, file paths, emails, messages. search = words to find; kind = one of those groups. "
    "Passwords and keys are hidden." + _USE,
    {"path": {"type": "string"}, "search": {"type": "string"}, "kind": {"type": "string"}},
    ["path"],
    category="reverse",
    parallel_safe=True,
)
def re_strings(path: str, search: str = "", kind: str = "") -> ToolResult:
    return _run(reverse.strings, path, search=search, kind=kind)


@tool(
    "re_data",
    "Open an app's own data or settings file read-only: SQLite (.db/.sqlite), dBase/FoxPro (.dbf), Access "
    "(.mdb/.accdb), JSON, XML/.config, INI. Without table: its tables and columns with row counts. With table: "
    "the first rows (for .dbf, table = words to find in rows). Password-like columns are hidden. To copy the data "
    "into Excel afterwards use excel_build." + _USE,
    {"path": {"type": "string"}, "table": {"type": "string"}, "limit": {"type": "integer"}},
    ["path"],
    category="reverse",
    parallel_safe=True,
)
def re_data(path: str, table: str = "", limit: int = 20) -> ToolResult:
    return _run(reverse.data, path, table=table, limit=limit)


@tool(
    "re_unpack",
    "Take a program or package apart into a folder under Zuvo's data (the original is untouched): Electron apps "
    "(app.asar or the app folder), PyInstaller .exe, .jar/.apk/.msix/.nupkg/zip/tar, .NET programs back to C# when "
    "ILSpy (ilspycmd) is installed, installers and anything else via 7-Zip when installed. Then lists its "
    "servers, window<->back-end messages and packages; read the code with code_overview/code_search." + _USE,
    {"path": {"type": "string"}},
    ["path"],
    category="reverse",
)
def re_unpack(path: str) -> ToolResult:
    return _run(reverse.unpack, path)


@tool(
    "re_api",
    "Learn a website's hidden API by watching Zuvo's own Chrome tab while the user uses the site: action start "
    "(site = its domain, optional url to open), then the user works in the site (web_show), then action stop "
    "writes the map: each endpoint with method, path, query and body fields, the shape of its answers, status and "
    "how it signs in (secrets hidden). action maps lists saved maps or shows one (site); status shows progress. "
    "Only reads traffic; sends nothing." + _USE,
    {"action": {"type": "string", "enum": ["start", "stop", "status", "maps"]},
     "site": {"type": "string"}, "url": {"type": "string"}},
    ["action"],
    category="reverse",
)
def re_api(action: str, site: str = "", url: str = "") -> ToolResult:
    a = (action or "").lower()
    if a == "start":
        return _run(reverse.api_start, site=site, url=url)
    if a == "stop":
        return _run(reverse.api_stop)
    if a == "status":
        return _run(reverse.api_status)
    return _run(reverse.api_maps, site=site)


@tool(
    "link_re_lab",
    "Set up, check or update the reverse engineering lab (palimpsest's re-lab: triage, decompile, disassemble, "
    "emulate, data storage, diff versions). With no folder Zuvo uses the user's own palimpsest folder if there is "
    "one, else downloads the signed lab, installs it in its own Python environment (a minute or two the first "
    "time) and links it; its tools then appear as re_lab_*. folder = a palimpsest folder to link instead. "
    "action update = install the newest signed version now.",
    {"folder": {"type": "string", "description": "optional, e.g. D:\\palimpsest"},
     "action": {"type": "string", "enum": ["link", "update"]}},
    category="reverse",
)
def link_re_lab(folder: str = "", action: str = "link") -> ToolResult:
    from .. import relab, relab_pack

    try:
        local = folder or ("" if action == "update" or relab_pack.state().get("source") == "download" else relab.find())
        if local:
            r = relab_pack.link_local(local)
            where = f"your folder {r['folder']}"
        else:
            try:
                r = relab_pack.install(force=action == "update")
            except FileNotFoundError:  # the release has no relab.json
                return ToolResult("The reverse engineering lab isn't published for download yet. If you have "
                                  "palimpsest on this PC, tell me its folder.", ok=False)
            where = f"version {r['version']}" + (" (just installed)" if r.get("updated") else "")
    except (relab.LinkError, relab_pack.PackError, ValueError, OSError) as e:
        return ToolResult(str(e), ok=False)
    except Exception as e:  # offline, timeouts, a failed package install
        return ToolResult(f"Couldn't set up the lab: {type(e).__name__}: {str(e)[:300]}", ok=False)
    if r["status"] != "connected":
        return ToolResult(f"Saved the link to {r['folder']}, but re-lab didn't start: {r['error'] or r['status']}.",
                          ok=False)
    return ToolResult(f"Reverse engineering lab ready from {where}: {r['tools']} tools "
                      "(re_lab_triage_binary is the first step on any program).")


@tool(
    "open_re_lab",
    "Open the reverse engineering lab's own screen (palimpsest: function graph, pseudocode, strings, imports, "
    "emulator) inside Zuvo, or in the default browser with browser=true. Pass `path` (a .exe/.dll/.so or any "
    "program file) to open that program in it, e.g. after triaging it. Needs the lab set up (link_re_lab).",
    {"path": {"type": "string", "description": "Full path of a program to open in the lab"},
     "browser": {"type": "boolean"}},
    category="reverse",
)
def open_re_lab(path: str = "", browser: bool = False) -> ToolResult:
    from .. import relab, relab_ui

    try:
        got = relab_ui.open_ui([path] if path else None)
        url = got["url"]
        if browser:
            relab_ui.open_in_browser()
    except (relab.LinkError, OSError) as e:
        return ToolResult(str(e), ok=False)
    if path and not got["loaded"]:
        return ToolResult("; ".join(got["errors"]) or f"The lab couldn't open {path}.", ok=False)
    where = "in your browser" if browser else "in Zuvo"
    what = (f" with {', '.join(got['loaded'])}" if got["loaded"] else
            " (empty: pick a program with its Open button, or ask me to open one)" if not got.get("count") else "")
    return ToolResult(f"The lab is open {where}{what} ({url}).",
                      ui=None if browser else {"type": "relab_ui", "url": url, "count": got.get("count", 0),
                                               "reload": bool(got["loaded"])})
