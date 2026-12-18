"""
Receipts: after every task that did something, a card that shows what Zuvo actually did.

Most assistants end a task with "done" and nothing else. A receipt says, for one request:

- what it did, step by step in plain words, and which steps failed;
- what changed (files written or moved, messages sent, settings changed) and what can be undone, with one button
  that undoes all of it (undo.py, newest first);
- whether it was checked: the independent self-check's verdict and its reason (verify.py), or "not checked";
- the screen before and after (small JPEGs), for tasks that used the screen;
- how long it took and how many AI calls it cost.

Plain lookups ("what's the weather") get no receipt. Receipts stay on this PC (DATA_DIR/receipts, the newest
KEEP), and a receipt's "Copy summary" gives a short plain-text version to paste anywhere.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import threading
import time
import uuid
from pathlib import Path

from . import config

logger = logging.getLogger(__name__)

KEEP = 200
THUMB_EDGE = 480
MAX_STEPS = 60
_lock = threading.Lock()


def _dir() -> Path:
    d = Path(config.DATA_DIR) / "receipts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def thumb(b64: str | None) -> str:
    """A screenshot made small for a receipt ('' when there is none or it can't be read)."""
    if not b64:
        return ""
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(base64.b64decode(b64)))
        if max(img.size) > THUMB_EDGE:
            r = THUMB_EDGE / max(img.size)
            img = img.resize((max(1, int(img.width * r)), max(1, int(img.height * r))))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=60)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        logger.debug("receipt thumbnail failed", exc_info=True)
        return ""


def _check(verdict: dict | None) -> dict:
    if not verdict:
        return {"state": "not_checked", "reason": ""}
    v = str(verdict.get("verdict", "")).lower()
    state = {"done": "checked", "not_done": "failed", "unsure": "unsure"}.get(v, "unsure")
    return {"state": state, "reason": str(verdict.get("reason", ""))[:240]}


def build(run_id: int, goal: str, status: str, seconds: float, steps: list[dict], verdict: dict | None = None,
          before: str | None = None, after: str | None = None, model_calls: int = 0, tokens: int = 0) -> dict | None:
    """A receipt for one finished request, or None when it only looked things up.

    steps: [{"tool", "label", "ok", "mutates", "screen", "undo_id"}] in the order they ran."""
    if not any(s.get("mutates") or s.get("screen") for s in steps):
        return None
    shown = steps[:MAX_STEPS]
    changed = [s for s in steps if s.get("ok") and s.get("mutates")]
    undo_ids = [int(s["undo_id"]) for s in steps if s.get("ok") and s.get("undo_id")]
    return {
        "id": uuid.uuid4().hex[:12],
        "run_id": run_id,
        "ts": time.time(),
        "goal": (goal or "").strip()[:300],
        "status": status,
        "seconds": round(float(seconds or 0), 1),
        "steps": [{"label": str(s.get("label", s.get("tool", "")))[:140], "ok": bool(s.get("ok")),
                   "changed": bool(s.get("ok") and s.get("mutates"))} for s in shown],
        "more_steps": max(0, len(steps) - len(shown)),
        "changed": len(changed),
        "failed": sum(1 for s in steps if not s.get("ok")),
        "undo_ids": undo_ids,
        "undone": False,
        "check": _check(verdict),
        "before": thumb(before) if any(s.get("screen") for s in steps) else "",
        "after": thumb(after) if any(s.get("screen") for s in steps) else "",
        "model_calls": int(model_calls or 0),
        "tokens": int(tokens or 0),
    }


def save(r: dict) -> None:
    with _lock:
        d = _dir()
        (d / f"{r['id']}.json").write_text(json.dumps(r, ensure_ascii=False), "utf-8")
        files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for old in files[:-KEEP]:
            old.unlink(missing_ok=True)


def get(rid: str) -> dict | None:
    if not rid or not rid.isalnum():
        return None
    try:
        return json.loads((_dir() / f"{rid}.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None


def public(r: dict, images: bool = True) -> dict:
    out = {k: v for k, v in r.items() if k not in ("before", "after", "undo_ids")}
    out["can_undo"] = bool(r.get("undo_ids")) and not r.get("undone")
    out["when"] = time.strftime("%d %b %H:%M", time.localtime(r.get("ts", 0)))
    if images:
        out["before"], out["after"] = r.get("before", ""), r.get("after", "")
    return out


def recent(limit: int = 30) -> list[dict]:
    try:
        files = sorted(_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    except OSError:
        return []
    out = []
    for f in files:
        try:
            out.append(public(json.loads(f.read_text("utf-8")), images=False))
        except (OSError, ValueError):
            continue
    return out


def share_text(r: dict) -> str:
    """A short plain-text receipt to paste into a chat or an email."""
    check = {"checked": "Checked: done", "failed": "Checked: NOT done", "unsure": "Checked: not sure",
             "not_checked": "Not checked"}[r.get("check", {}).get("state", "not_checked")]
    lines = [f"Zuvo: {r.get('goal', '')}", f"{time.strftime('%d %b %Y %H:%M', time.localtime(r.get('ts', 0)))}, "
             f"{r.get('seconds', 0):.0f} s, {len(r.get('steps', []))} steps. {check}."]
    reason = r.get("check", {}).get("reason")
    if reason:
        lines.append(reason)
    for s in r.get("steps", [])[:20]:
        lines.append(f"{'+' if s.get('ok') else 'x'} {s.get('label', '')}")
    return "\n".join(lines)


def undo_all(rid: str) -> list[str]:
    """Undo everything a receipt changed, newest first (undo.py). Returns what each undo said."""
    r = get(rid)
    if r is None:
        return ["That receipt is gone."]
    if r.get("undone"):
        return ["Already undone."]
    from . import undo

    said = []
    for uid in reversed(r.get("undo_ids") or []):
        try:
            said.append(undo.undo_entry(int(uid)))
        except Exception as e:
            said.append(f"Couldn't undo one step: {e}")
    r["undone"] = True
    save(r)
    return said or ["Nothing in this task can be undone."]
