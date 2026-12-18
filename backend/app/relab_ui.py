"""
palimpsest's own web UI (graph view, pseudocode, emulator; drag a binary onto it), opened from inside Zuvo.

It is the lab's `python -m palimpsest serve`, started on demand with the same Python and folder that
integrations.json runs the re-lab server with, so it works the same for the user's own palimpsest folder and for the
signed download (relab_pack.py). It listens on 127.0.0.1 only, on a free port, and stops with Zuvo. The HUD shows it
in a full page (automations-ui.ts, event "relab_ui"); "Open in browser" hands the same address to the default browser.

The UI starts empty (nothing to show until a program is loaded), so Zuvo loads programs into it itself: load() posts
a file to the UI's own /api/upload, the same call its Open button makes. The last few programs are remembered and
loaded again when the lab is opened after a restart (open_ui), so it never opens blank once it has been used.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import relab

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_url = ""
START_WAIT = 20.0
MAX_FILE = 256 * 1024 * 1024  # palimpsest's own upload cap
KEEP = 5  # programs remembered for the next start


def _spec() -> tuple[str, str, dict]:
    from . import integrations

    try:
        spec = (integrations.read_config().get("mcp_servers") or {}).get(relab.NAME) or {}
    except ValueError:
        spec = {}
    cmd, cwd = str(spec.get("command") or ""), str(spec.get("cwd") or "")
    if not cmd or not cwd or not (Path(cwd) / "palimpsest").is_dir():
        raise relab.LinkError("The reverse engineering lab isn't set up yet. Set it up from its card first.")
    return cmd, cwd, {k: str(v) for k, v in (spec.get("env") or {}).items()}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:  # noqa: S310 - our own 127.0.0.1 server
            return r.status == 200
    except Exception:
        return False


def running() -> str:
    """The UI's address while it runs, else ''."""
    return _url if _proc is not None and _proc.poll() is None else ""


def _recent_file() -> Path:
    from . import config

    return Path(config.DATA_DIR) / "re-lab" / "ui_recent.json"


def recent() -> list[str]:
    """Programs loaded into the lab before, newest first (only ones that still exist)."""
    try:
        items = json.loads(_recent_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [p for p in items if isinstance(p, str) and Path(p).is_file()][:KEEP] if isinstance(items, list) else []


def _remember(path: str) -> None:
    items = [path] + [p for p in recent() if os.path.normcase(p) != os.path.normcase(path)]
    f = _recent_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(items[:KEEP], ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        logger.debug("couldn't save the lab's recent programs", exc_info=True)


def sessions(url: str = "") -> list[dict]:
    """What the running UI has loaded: [{id, name, format, functions}]."""
    url = url or running()
    if not url:
        return []
    try:
        with urllib.request.urlopen(url + "api/sessions", timeout=3) as r:  # noqa: S310 - our own 127.0.0.1 server
            data = json.loads(r.read().decode("utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _upload(url: str, path: Path, timeout: float) -> dict:
    data = path.read_bytes()
    req = urllib.request.Request(  # noqa: S310 - our own 127.0.0.1 server
        f"{url}api/upload?name={urllib.parse.quote(path.name)}", data=data, method="POST",
        headers={"Content-Type": "application/octet-stream", "Content-Length": str(len(data))})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read().decode("utf-8")).get("error") or e.reason
        except Exception:
            why = e.reason
        raise relab.LinkError(f"The lab couldn't open {path.name}: {why}") from e


def load(paths: list[str], timeout: float = 180.0) -> dict:
    """Open programs in the lab's screen (starting it if needed). Returns {url, loaded: [names], errors: [text]}.
    Programs it already has are not loaded twice."""
    url = start()
    have = {str(x.get("name", "")).lower() for x in sessions(url)}
    loaded, errors = [], []
    for raw in paths[:8]:
        p = Path(str(raw or "").strip().strip('"')).expanduser()
        if not p.is_file():
            errors.append(f"{p.name or raw}: not a file I can find")
            continue
        if p.stat().st_size > MAX_FILE:
            errors.append(f"{p.name}: bigger than the lab's 256 MB limit")
            continue
        if p.name.lower() in have:
            loaded.append(p.name)
            _remember(str(p))
            continue
        try:
            _upload(url, p, timeout)
        except (relab.LinkError, OSError) as e:
            errors.append(str(e))
            continue
        have.add(p.name.lower())
        loaded.append(p.name)
        _remember(str(p))
    return {"url": url, "loaded": loaded, "errors": errors}


def open_ui(paths: list[str] | None = None) -> dict:
    """Start the UI and make sure it isn't blank: load `paths`, else (when it has nothing yet) the programs from last
    time. Returns {url, loaded, errors, count}."""
    url = start()
    want = list(paths or [])
    if not want and not sessions(url):
        want = list(reversed(recent()))  # oldest first, so the newest ends up on top
    out = load(want) if want else {"url": url, "loaded": [], "errors": []}
    out["count"] = len(sessions(url))
    return out


def start() -> str:
    """Start the lab's UI (once) and return its http://127.0.0.1:<port>/ address."""
    global _proc, _url
    with _lock:
        if running():
            return _url
        cmd, cwd, env = _spec()
        port = _free_port()
        from . import relab_pack

        log_dir = Path(env.get("RE_LAB_OUTPUT") or relab_pack.output_dir())
        log_dir.mkdir(parents=True, exist_ok=True)
        err = open(log_dir / "ui.log", "w", encoding="utf-8")  # noqa: SIM115 - the child process keeps it
        _proc = subprocess.Popen(
            [cmd, "-m", "palimpsest", "serve", "--no-open", "--host", "127.0.0.1", "--port", str(port)],
            cwd=cwd, env={**os.environ, **env, "PYTHONUTF8": "1"}, stdin=subprocess.DEVNULL,
            stdout=err, stderr=err, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        err.close()
        _url = f"http://127.0.0.1:{port}/"
        deadline = time.monotonic() + START_WAIT
        while time.monotonic() < deadline:
            if _proc.poll() is not None:
                break
            if _answers(_url):
                return _url
            time.sleep(0.25)
        tail = ""
        try:
            tail = " | ".join((log_dir / "ui.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-4:])
        except OSError:
            pass
        _stop()
        raise relab.LinkError("The lab's screen didn't start" + (f": {tail[:400]}" if tail else "."))


def _stop() -> None:
    global _proc, _url
    p, _proc, _url = _proc, None, ""
    if p is not None and p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()


def stop() -> None:
    with _lock:
        _stop()


def open_in_browser() -> str:
    import webbrowser

    url = start()
    webbrowser.open(url)
    return url
