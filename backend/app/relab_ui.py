"""
palimpsest's own web UI (graph view, pseudocode, emulator; drag a binary onto it), opened from inside Zuvo.

It is the lab's `python -m palimpsest serve`, started on demand with the same Python and folder that
integrations.json runs the re-lab server with, so it works the same for the user's own palimpsest folder and for the
signed download (relab_pack.py). It listens on 127.0.0.1 only, on a free port, and stops with Zuvo. The HUD shows it
in a full page (automations-ui.ts, event "relab_ui"); "Open in browser" hands the same address to the default browser.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from . import relab

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_url = ""
START_WAIT = 20.0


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
