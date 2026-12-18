"""Package palimpsest's re-lab server as a signed download every Zuvo can install (backend/app/relab_pack.py).

    python tools\\make_relab_pack.py --src "D:\\transfer\\automation tool\\palimpsest"

It zips mcp_server.py and the palimpsest package (Python and the few web/font files, no .venv, output, tests or
caches), writes relab.json (kind, version, zip hash and size, the packages the server needs) and signs it with the
hot patch key (%USERPROFILE%\\.zuvo\\patch_signing_key.pem), whose public half is already in every Zuvo.

Output (release-relab\\): relab.json, relab.json.sig, relab.zip. Upload all three to the GitHub release "re-lab":
    gh release create re-lab --title "Reverse engineering lab" --notes "palimpsest re-lab for Zuvo" --prerelease   (once)
    gh release upload re-lab release-relab\\relab.json release-relab\\relab.json.sig release-relab\\relab.zip --clobber
Everything in the zip becomes downloadable by anyone, like the installers.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY = Path.home() / ".zuvo" / "patch_signing_key.pem"
OUT = ROOT / "release-relab"
TOP_FILES = ("mcp_server.py", "requirements-mcp.txt", "README.md")
PKG_EXT = {".py", ".css", ".html", ".js", ".woff2", ".json", ".txt"}
SKIP_DEPS = re.compile(r"^(pytest|ruff|mypy)\b", re.I)
STAMP = (2026, 1, 1, 0, 0, 0)  # fixed times: the same code gives the same zip and hash


def version_of(src: Path) -> str:
    init = (src / "palimpsest" / "relab" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r"^VERSION\s*=\s*[\"']([\d.]+)[\"']", init, re.M)
    if not m:
        sys.exit("No VERSION = \"x.y.z\" in palimpsest/relab/__init__.py")
    return m.group(1)


def deps_of(src: Path) -> list[str]:
    req = src / "requirements-mcp.txt"
    lines = req.read_text(encoding="utf-8").splitlines() if req.is_file() else ["mcp>=1.27,<2"]
    out = [ln.split("#", 1)[0].strip() for ln in lines]
    return [d for d in out if d and not SKIP_DEPS.match(d)]


def files_of(src: Path) -> list[Path]:
    out = [src / f for f in TOP_FILES if (src / f).is_file()]
    for p in sorted((src / "palimpsest").rglob("*")):
        if p.is_file() and p.suffix.lower() in PKG_EXT and "__pycache__" not in p.parts:
            out.append(p)
    return out


def build(src: Path) -> tuple[bytes, dict]:
    if not (src / "mcp_server.py").is_file() or not (src / "palimpsest" / "relab").is_dir():
        sys.exit(f"{src} isn't the palimpsest folder (no mcp_server.py / palimpsest/relab).")
    buf = io.BytesIO()
    files = files_of(src)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            info = zipfile.ZipInfo(p.relative_to(src).as_posix(), STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    data = buf.getvalue()
    man = {"kind": "re-lab", "version": version_of(src), "zip_sha256": hashlib.sha256(data).hexdigest(),
           "zip_bytes": len(data), "files": len(files), "python": ">=3.11", "deps": deps_of(src)}
    return data, man


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="the palimpsest folder")
    a = ap.parse_args()
    if not KEY.exists():
        sys.exit(f"No signing key at {KEY}. It's the hot patch key: make_patch.py made it on your PC.")
    from cryptography.hazmat.primitives import serialization

    key = serialization.load_pem_private_key(KEY.read_bytes(), password=None)
    data, man = build(Path(a.src).expanduser().resolve())
    raw = json.dumps(man, indent=2).encode("utf-8")
    OUT.mkdir(exist_ok=True)
    (OUT / "relab.zip").write_bytes(data)
    (OUT / "relab.json").write_bytes(raw)
    (OUT / "relab.json.sig").write_text(base64.b64encode(key.sign(raw)).decode() + "\n")
    print(f"re-lab {man['version']} for Zuvo: {man['files']} files, {len(data) // 1024} KB, needs {', '.join(man['deps'])}")
    print(f"Wrote {OUT}\\relab.json, relab.json.sig, relab.zip")


if __name__ == "__main__":
    main()
