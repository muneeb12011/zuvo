"""
WhatsApp as the remote control: send Zuvo a message from your own "Message yourself" chat, from anywhere, and get
the answer back in the same chat. No Wi-Fi pairing, no firewall rules, no app to install on the phone.

  "Zuvo aaj ka hisaab"            -> the Today summary comes back
  "Zuvo Ali ke 5000 likh do"      -> written in the khata, the new balance comes back
  "Zuvo invoice bana do Ali ke liye 10 boxes 450"  -> done on the PC; the reply says what was made

How it stays safe:
  - Only ONE chat is read: the person's own self chat (name set on the Office page, e.g. "Muneeb (You)"). Only
    the account owner can write there, from their own phone or linked devices.
  - Only messages that start with "Zuvo" are commands, so notes-to-self are left alone. Zuvo's own replies start
    with "Zuvo:" (REPLY_MARK) and are never read back as commands.
  - When it's switched on, everything already in the chat is marked seen: old messages never run.
  - Each request runs as a normal request (remote_hook.submit): every approval card, the policy engine and proof
    before "done" apply exactly as at the desk. Approvals are answered on the PC or the paired phone, never by a
    WhatsApp message.
  - It never interrupts what Zuvo is already doing: it waits for that to finish.

Off by default. Settings live in DATA_DIR/wa_remote.json. It reads the chat in Zuvo's own Chrome window (the same
one WhatsApp customer replies use), so WhatsApp Web must be signed in there.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable

from . import config

logger = logging.getLogger("jarvis.wa_remote")

PREFIX = re.compile(r"^\s*(?:hey\s+|ok\s+)?(?:zuvo|زوو)\b[\s,:.!-]*", re.I)
REPLY_MARK = "Zuvo:"
STOP = re.compile(r"^(stop|stop it|stop everything|ruk jao|ruko|band karo|bas karo|cancel)\W*$", re.I)
STATUS = re.compile(r"^(status|what are you doing|kya kar rahe ho|kya ho raha hai|busy\??)\W*$", re.I)
MAX_REPLY = 3000
SEEN_KEEP = 300
WAIT_BUSY_S = 300
WAIT_RUN_S = 900


def _file():
    return config.DATA_DIR / "wa_remote.json"


def settings() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return {"on": bool(d.get("on")), "chat": str(d.get("chat", ""))[:80],
                    "seconds": max(10, min(600, int(d.get("seconds", 20) or 20))), "seen": list(d.get("seen", []))[-SEEN_KEEP:],
                    "primed": bool(d.get("primed")), "last": d.get("last", {})}
    except (OSError, ValueError, TypeError):
        pass
    return {"on": False, "chat": "", "seconds": 20, "seen": [], "primed": False, "last": {}}


def _write(d: dict) -> None:
    _file().parent.mkdir(parents=True, exist_ok=True)
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_file())


def configure(changes: dict) -> dict:
    """Only these keys from the page: on, chat, seconds. Switching on (or changing the chat) re-primes: messages
    already in the chat are never run."""
    d = settings()
    unknown = set(changes) - {"on", "chat", "seconds"}
    if unknown:
        raise ValueError(f"Unknown setting: {', '.join(sorted(unknown))}")
    if "chat" in changes:
        chat = str(changes["chat"] or "").strip()[:80]
        if chat != d["chat"]:
            d["chat"], d["primed"] = chat, False
    if "seconds" in changes:
        d["seconds"] = max(10, min(600, int(changes["seconds"] or 20)))
    if "on" in changes:
        on = bool(changes["on"])
        if on and not d["chat"]:
            raise ValueError("Type the name of your own WhatsApp chat first (it ends with '(You)').")
        if on and not d["on"]:
            d["primed"] = False
        d["on"] = on
    _write(d)
    return public(d)


def public(d: dict | None = None) -> dict:
    d = d or settings()
    return {"on": d["on"], "chat": d["chat"], "seconds": d["seconds"], "last": d.get("last", {})}


def key(msg: dict) -> str:
    return hashlib.sha1(f"{msg.get('meta', '')}\n{msg.get('text', '')}".encode()).hexdigest()[:16]


def command(msg: dict) -> str:
    """The request in a message, or '' when it isn't one (not mine, no 'Zuvo' at the start, or Zuvo's own reply)."""
    if not msg.get("me"):
        return ""
    t = (msg.get("text") or "").strip()
    if not t or t.startswith(REPLY_MARK):
        return ""
    m = PREFIX.match(t)
    if not m:
        return ""
    return t[m.end():].strip()[:2000]


def new_commands(msgs: list[dict], d: dict) -> tuple[list[tuple[str, str]], bool]:
    """[(key, request)] not seen before, oldest first; and whether the seen list changed. Unprimed: mark all seen."""
    seen = set(d["seen"])
    if not d["primed"]:
        d["seen"] = (d["seen"] + [key(m) for m in msgs if key(m) not in seen])[-SEEN_KEEP:]
        d["primed"] = True
        return [], True
    out, changed = [], False
    for m in msgs:
        k = key(m)
        if k in seen:
            continue
        d["seen"].append(k)
        seen.add(k)
        changed = True
        req = command(m)
        if req:
            out.append((k, req))
    d["seen"] = d["seen"][-SEEN_KEEP:]
    return out, changed


def reply_text(reply: str) -> str:
    r = re.sub(r"\n{3,}", "\n\n", (reply or "").strip()) or "Done."
    if len(r) > MAX_REPLY:
        r = r[:MAX_REPLY].rsplit(" ", 1)[0] + " …"
    return f"{REPLY_MARK} {r}"


# ------------------------------------------------------------------ WhatsApp Web (Zuvo's own Chrome)

def read_chat(chat: str, n: int = 20) -> list[dict]:
    from . import bgchrome
    from .smallbiz import whatsapp as wa

    with bgchrome._lock:
        s = wa._session()
        try:
            wa._ready(s)
            head = wa._open_chat(s, chat)
            if wa._key(head) != wa._key(chat) and not wa._key(head).startswith(wa._key(chat)):
                raise wa.WaError(f"The open chat is '{head}', not '{chat}'.")
            time.sleep(0.4)
            return wa._msgs(s, n)
        finally:
            s.close()


def post(chat: str, text: str) -> None:
    """Write Zuvo's reply into the person's own chat (only ever this chat; checked before typing and before Enter)."""
    from . import bgchrome
    from .smallbiz import whatsapp as wa

    with bgchrome._lock:
        s = wa._session()
        try:
            wa._ready(s)
            head = wa._open_chat(s, chat)
            if wa._key(head) != wa._key(chat) and not wa._key(head).startswith(wa._key(chat)):
                raise wa.WaError(f"The open chat is '{head}', not your own chat, so I didn't type anything.")
            wa._type(s, text)
            if wa._key(wa._header(s)) != wa._key(head):
                raise wa.WaError("The open chat changed while I was typing, so I didn't send.")
            bgchrome._enter(s)
        finally:
            s.close()


# ------------------------------------------------------------------ the loop

_queue: list[str] = []
_worker: dict = {"task": None}


async def _answer(runner, send, chat: str, req: str, now: float | None) -> None:
    logger.info("WhatsApp remote request: %s", req[:80])
    try:
        reply = await runner(req)
    except Exception as e:  # noqa: BLE001
        logger.warning("WhatsApp remote request failed", exc_info=True)
        reply = f"That didn't work: {e}"
    try:
        await asyncio.to_thread(send, chat, reply_text(reply))
        d2 = settings()  # re-read: the page may have changed a setting while the request ran
        d2["last"] = {"at": now or time.time(), "request": req[:120]}
        _write(d2)
    except Exception:
        logger.warning("couldn't post the WhatsApp reply", exc_info=True)


async def _drain(runner, send, chat: str, now: float | None) -> None:
    while _queue:
        await _answer(runner, send, chat, _queue.pop(0), now)


async def run_once(runner: Callable[[str], Awaitable[str]], read=read_chat, send=post, now: float | None = None,
                   wait: bool = False) -> int:
    """One check. Requests run one at a time in the background, so the chat keeps being read while one works:
    'Zuvo stop' and 'Zuvo status' are answered at once, never queued behind the work. Returns how many came in."""
    d = settings()
    if not d["on"] or not d["chat"]:
        return 0
    msgs = await asyncio.to_thread(read, d["chat"])
    todo, changed = new_commands(msgs, d)
    if changed:
        _write(d)
    for _k, req in todo:
        if STOP.match(req) or STATUS.match(req):
            if STOP.match(req):
                _queue.clear()  # a stop also drops what was waiting
            await _answer(runner, send, d["chat"], req, now)
        elif len(_queue) < 5:
            _queue.append(req)
        else:
            await asyncio.to_thread(send, d["chat"], reply_text("Five requests are already waiting. Send it again later."))
    t = _worker["task"]
    if _queue and (t is None or t.done()):
        _worker["task"] = asyncio.create_task(_drain(runner, send, d["chat"], now))
    if wait and _worker["task"] is not None:
        await _worker["task"]
    return len(todo)


def agent_runner(get_agent: Callable[[], object]) -> Callable[[str], Awaitable[str]]:
    """Run a request on the agent without interrupting work in progress, and return its final reply."""

    async def run(text: str) -> str:
        from . import remote_hook

        agent = get_agent()
        if agent is None:
            return "Zuvo isn't ready yet on the PC."
        if STOP.match(text):  # "Zuvo stop": never queued behind the work it should stop
            if not getattr(agent, "busy", False):
                return "Nothing is running on the PC."
            await agent.stop()
            return "Stopped what I was doing on the PC."
        if STATUS.match(text):
            goal = " ".join(str(getattr(agent, "_goal_text", "") or "").split())[:200]
            return f"Working on: {goal}" if getattr(agent, "busy", False) and goal else "Free. Nothing is running on the PC."
        waited = 0.0
        while getattr(agent, "busy", False) and waited < WAIT_BUSY_S:
            await asyncio.sleep(2)
            waited += 2
        if getattr(agent, "busy", False):
            return "I'm still busy with something on the PC. Send it again in a few minutes."
        res = await remote_hook.submit(text, "whatsapp", "whatsapp-self")
        if not res.get("ok"):
            return res.get("error", "I couldn't start that.")
        task = getattr(agent, "task", None)
        if task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=WAIT_RUN_S)
            except TimeoutError:
                return "Still working on it (or waiting for your approval on the PC or the phone app)."
            except Exception:  # noqa: BLE001
                pass
        return getattr(agent, "last_reply", "") or "Done."

    return run


async def loop(get_agent: Callable[[], object]) -> None:
    """Supervised task (main.py): checks the chat every few seconds while it's switched on."""
    runner = agent_runner(get_agent)
    await asyncio.sleep(15)
    while True:
        d = settings()
        if d["on"] and d["chat"]:
            try:
                await run_once(runner)
            except Exception:
                logger.info("WhatsApp remote check failed (WhatsApp Web signed out or not open?)", exc_info=True)
        await asyncio.sleep(d["seconds"] if d["on"] else 30)
