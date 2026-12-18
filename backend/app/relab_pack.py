"""
The reverse engineering lab for every Zuvo user: a signed palimpsest download, installed and linked by Zuvo itself.

How it travels (the same trust chain as hot patches, hotpatch.py):
  1. On the maker's PC, `python tools/make_relab_pack.py --src <palimpsest folder>` zips palimpsest's server code
     (mcp_server.py + the palimpsest package, pure Python) into relab.zip and writes relab.json: kind "re-lab",
     its version, the zip's SHA-256 and size, and the packages its server needs. relab.json is signed with the
     same Ed25519 key as hot patches, so the public key already inside every Zuvo checks it.
  2. The three files go on the GitHub release tagged "re-lab" (JARVIS_RELAB_URL points elsewhere).
  3. install() downloads relab.json + .sig, refuses anything whose signature, kind or hash is wrong, unpacks the
     zip into <data>/re-lab/<version> (no absolute paths, no "..", size capped), builds the lab's own Python
     environment and installs its packages, runs `mcp_server.py --check`, and only then links it (relab.link).

Why its own environment: the MCP SDK needs newer packages (pydantic) than the ones Zuvo pins, and the lab runs as
its own process anyway. It is built from Zuvo's own Python with Zuvo's own uv, so nothing else gets installed on the
PC: %LOCALAPPDATA%\\Jarvis\\re-lab-venv next to Zuvo's venv (or <data>/re-lab/venv outside an installed copy).

Updates: loop() checks once a day, only for a downloaded lab; a newer signed version installs the same way and the
old version folder is removed once the new one is running. A lab the user linked from their own folder (their
palimpsest checkout) is never touched.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

from . import config, relab

logger = logging.getLogger(__name__)

DEFAULT_URL = "https://github.com/muneeb12011/zuvo/releases/download/re-lab"
KIND = "re-lab"
MAX_ZIP = 40 * 1024 * 1024
MAX_UNPACKED = 120 * 1024 * 1024
CHECK_EVERY = 24 * 3600
STAMP = "zuvo-relab-deps.json"
_DEP = re.compile(r"^[A-Za-z0-9_.\-\[\],]+\s*([<>=!~]=?\s*[\w.*]+\s*,?\s*)*$")
_lock = threading.Lock()


class PackError(Exception):
    pass


# ------------------------------------------------------------------ places


def url() -> str:
    return (os.environ.get("JARVIS_RELAB_URL") or DEFAULT_URL).rstrip("/")


def root() -> Path:
    return config.DATA_DIR / "re-lab"


def output_dir() -> Path:
    return root() / "output"


def _state_file() -> Path:
    return root() / "state.json"


def state() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(st: dict) -> None:
    root().mkdir(parents=True, exist_ok=True)
    tmp = _state_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2), encoding="utf-8")
    tmp.replace(_state_file())


def _runtime() -> Path | None:
    """Zuvo's runtime folder (holds venv/ and uv/) when this Python is Zuvo's own venv, else None."""
    exe = Path(sys.executable)
    venv = exe.parent.parent
    return venv.parent if venv.name == "venv" and (venv.parent / "uv").is_dir() else None


def venv_dir() -> Path:
    rt = _runtime()
    return rt / "re-lab-venv" if rt else root() / "venv"


def venv_python(v: Path | None = None) -> Path:
    v = v or venv_dir()
    return v / "Scripts" / "python.exe" if os.name == "nt" else v / "bin" / "python"


def _uv() -> Path | None:
    rt = _runtime()
    if not rt:
        return None
    p = rt / "uv" / ("uv.exe" if os.name == "nt" else "uv")
    return p if p.is_file() else None


# ------------------------------------------------------------------ checks (pure)


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-+]", str(v))[:4])


def problems(man: dict) -> list[str]:
    """Why this (already signature-checked) manifest must not be installed. [] = fine."""
    out = []
    if man.get("kind") != KIND:
        out.append("not a re-lab package")
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(man.get("version", ""))):
        out.append("no version")
    if not re.fullmatch(r"[0-9a-f]{64}", str(man.get("zip_sha256", ""))):
        out.append("no hash for the zip")
    deps = man.get("deps")
    if not isinstance(deps, list) or not deps or not all(isinstance(d, str) and _DEP.match(d.strip()) for d in deps):
        out.append("bad package list")
    return out


def safe_members(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    total = 0
    out = []
    for m in zf.infolist():
        name = m.filename.replace("\\", "/")
        parts = name.split("/")
        if name.startswith("/") or ".." in parts or ":" in parts[0] or not name.strip("/"):
            raise PackError(f"unsafe path in the package: {m.filename}")
        total += m.file_size
        if total > MAX_UNPACKED:
            raise PackError("the package unpacks too big")
        out.append(m)
    names = {m.filename.replace("\\", "/") for m in out}
    if "mcp_server.py" not in names or not any(n.startswith("palimpsest/") for n in names):
        raise PackError("the package has no mcp_server.py / palimpsest code")
    return out


# ------------------------------------------------------------------ download + install


def _get(u: str, limit: int) -> bytes:
    from . import hotpatch

    return hotpatch._get(u, limit)


def fetch_manifest() -> tuple[dict, bytes]:
    from . import hotpatch

    raw = _get(f"{url()}/relab.json", 256 * 1024)
    sig = _get(f"{url()}/relab.json.sig", 4096).decode("ascii", "replace")
    if not hotpatch.verify_signature(raw, sig):
        raise PackError("the re-lab download isn't signed by Zuvo's key, so it was not installed")
    try:
        man = json.loads(raw)
    except ValueError as e:
        raise PackError(f"the re-lab manifest is broken: {e}") from e
    bad = problems(man)
    if bad:
        raise PackError("the re-lab download was refused: " + "; ".join(bad))
    return man, raw


def _unpack(man: dict, data: bytes) -> Path:
    if hashlib.sha256(data).hexdigest() != man["zip_sha256"]:
        raise PackError("the re-lab download is damaged (hash mismatch); try again")
    dest = root() / man["version"]
    tmp = root() / f".{man['version']}.part"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for m in safe_members(zf):
            zf.extract(m, tmp)
    shutil.rmtree(dest, ignore_errors=True)
    tmp.replace(dest)
    return dest


def _run(cmd: list[str], timeout: float) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = {**os.environ, "PYTHONUTF8": "1"}
    env.pop("PYTHONPATH", None)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=flags, env=env)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-6:]
        raise PackError(f"{Path(cmd[0]).name} {' '.join(cmd[1:3])} failed: " + " | ".join(tail)[:600])


def ensure_env(deps: list[str]) -> Path:
    """The lab's own Python environment with `deps`, built once and rebuilt only when the list changes."""
    v = venv_dir()
    py = venv_python(v)
    stamp = v / STAMP
    want = json.dumps(sorted(d.strip() for d in deps))
    try:
        if py.is_file() and stamp.read_text(encoding="utf-8") == want:
            return py
    except OSError:
        pass
    uv = _uv()
    base = getattr(sys, "_base_executable", "") or sys.executable
    if not py.is_file():
        shutil.rmtree(v, ignore_errors=True)  # a half-built environment from an interrupted setup
        if uv:
            _run([str(uv), "venv", "--python", base, str(v)], 300)
        else:
            _run([sys.executable, "-m", "venv", str(v)], 300)
    if uv:
        _run([str(uv), "pip", "install", "--python", str(py), *deps], 900)
    else:
        _run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", *deps], 900)
    stamp.write_text(want, encoding="utf-8")
    return py


def _env() -> dict:
    output_dir().mkdir(parents=True, exist_ok=True)
    return {"RE_LAB_OUTPUT": str(output_dir())}


def _prune(keep: str) -> None:
    for d in root().iterdir() if root().is_dir() else []:
        if d.is_dir() and re.fullmatch(r"\d+(\.\d+){0,3}", d.name) and d.name != keep:
            shutil.rmtree(d, ignore_errors=True)


def install(force: bool = False) -> dict:
    """Download, check, unpack, build the environment, self-check and link the newest signed re-lab.
    Returns relab.link's result plus version/updated. Raises PackError (or relab.LinkError) on any failure."""
    with _lock:
        man, _ = fetch_manifest()
        st = state()
        have = st.get("version", "") if st.get("source") == "download" else ""
        code = root() / str(have)
        if have and not force and _vkey(man["version"]) <= _vkey(have) and (code / "mcp_server.py").is_file():
            py = ensure_env(man["deps"])
            r = relab.link(str(code), str(py), _env())
            return {**r, "version": have, "updated": False}
        data = _get(f"{url()}/relab.zip", MAX_ZIP)
        code = _unpack(man, data)
        py = ensure_env(man["deps"])
        _run([str(py), str(code / "mcp_server.py"), "--check"], 180)
        r = relab.link(str(code), str(py), _env())
        if r.get("status") == "connected":
            _save({"source": "download", "version": man["version"], "code": str(code), "python": str(py)})
            _prune(man["version"])
        return {**r, "version": man["version"], "updated": man["version"] != have}


def link_local(folder: str) -> dict:
    """The user's own palimpsest folder (with its own .venv): linked as is and never auto-updated."""
    with _lock:
        r = relab.link(folder)
        if r.get("status") == "connected":
            _save({"source": "local", "version": "", "code": r["folder"], "python": ""})
        return r


def update_available() -> str:
    """The newer signed version, or '' (also '' for a lab linked from the user's own folder)."""
    st = state()
    if st.get("source") != "download":
        return ""
    man, _ = fetch_manifest()
    return man["version"] if _vkey(man["version"]) > _vkey(st.get("version", "")) else ""


async def loop(notify) -> None:
    """Started by main.py: once a day, quietly bring a downloaded lab up to the newest signed version."""
    import asyncio

    await asyncio.sleep(180)
    while True:
        try:
            if await asyncio.to_thread(update_available):
                r = await asyncio.to_thread(install)
                if r.get("updated") and r.get("status") == "connected":
                    await notify({"type": "notice", "level": "info",
                                  "text": f"Reverse engineering lab updated to {r['version']} ({r['tools']} tools)."})
        except FileNotFoundError:
            pass  # no re-lab release published yet
        except Exception as e:  # offline, GitHub down, a refused package: try again tomorrow
            logger.warning("re-lab update check failed: %s", e)
        await asyncio.sleep(CHECK_EVERY)
