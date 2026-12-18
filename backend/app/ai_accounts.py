"""
AI Accounts: your ChatGPT, Claude, Gemini, Grok, DeepSeek, Perplexity and Copilot accounts (free or paid, signed in
with whichever Google or other account you like), side by side inside Zuvo.

Each account is its own private Chrome profile (DATA_DIR/ai-accounts/<id>), run by Zuvo minimized in the background
and driven through Chrome's DevTools protocol on 127.0.0.1, like Zuvo's own background Chrome (bgchrome.py): your
mouse, keyboard and windows are never touched. You sign in once per account in its window ("Open"); the profile
keeps the sign-in. Zuvo never sees or types a password.

What Zuvo does with them:
  - reads each account's state: signed out / ready / working / limit reached / needs you (a "verify you're human"
    check) and its last reply;
  - asks one of them a question when you say so ("ask Claude to review this"), and reads the answer back;
  - keeps a live board of which account is doing what, today's message count and a daily cap;
  - routes by your rules (writing -> Claude work account, code -> ChatGPT ...), and when an account hits its limit
    or needs you, moves the question to an account on a DIFFERENT service. Switching between two accounts of the
    same service is always your own click: the services' terms forbid rotating accounts to get round their limits.

Care for your accounts (their terms don't allow automated use of the chat sites, and they flag accounts for it):
asks are paced (MIN_GAP seconds apart per account), capped per day (cap, default 40), and a human-check page is
never touched: Zuvo stops and shows you the window.

Seams for tests: bgchrome.CONNECT / bgchrome.HTTP (the DevTools connection) and LAUNCH (starting Chrome).
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Callable

from . import bgchrome, config
from .platform_utils import IS_WINDOWS

logger = logging.getLogger(__name__)

LAUNCH = subprocess.Popen  # tests swap this
SLEEP = time.sleep  # tests swap this
MIN_GAP = 12.0  # seconds between two questions to the same account
DEFAULT_CAP = 40  # questions per account per day
ASK_TIMEOUT = 180.0
KINDS = ("chat", "writing", "code", "research", "review", "ideas", "translate")

# One adapter per site: the page's own selectors, with a generic fallback for anything they miss (sites change).
SERVICES: dict[str, dict[str, str]] = {
    "chatgpt": {"name": "ChatGPT", "url": "https://chatgpt.com/", "host": "chatgpt.com",
                "composer": "#prompt-textarea",
                "reply": "[data-message-author-role=assistant]",
                "stop": "button[data-testid=stop-button],button[aria-label*='Stop' i]",
                "send": "button[data-testid=send-button],button[aria-label*='Send' i]"},
    "claude": {"name": "Claude", "url": "https://claude.ai/new", "host": "claude.ai",
               "composer": "div.ProseMirror[contenteditable=true],div[contenteditable=true]",
               "reply": ".font-claude-response,.font-claude-message,[data-is-streaming]",
               "stop": "button[aria-label*='Stop' i]",
               "send": "button[aria-label*='Send' i]"},
    "gemini": {"name": "Gemini", "url": "https://gemini.google.com/app", "host": "gemini.google.com",
               "composer": "rich-textarea div[contenteditable=true],div[contenteditable=true]",
               "reply": "model-response message-content,message-content,.model-response-text",
               "stop": "button[aria-label*='Stop' i]",
               "send": "button[aria-label*='Send' i]"},
    "grok": {"name": "Grok", "url": "https://grok.com/", "host": "grok.com",
             "composer": "textarea,div[contenteditable=true]",
             "reply": "[class*=message-bubble],[data-testid*=message]",
             "stop": "button[aria-label*='Stop' i]",
             "send": "button[type=submit],button[aria-label*='Submit' i],button[aria-label*='Send' i]"},
    "deepseek": {"name": "DeepSeek", "url": "https://chat.deepseek.com/", "host": "chat.deepseek.com",
                 "composer": "textarea",
                 "reply": ".ds-markdown",
                 "stop": "[class*=stop]",
                 "send": "[role=button][aria-disabled=false]"},
    "perplexity": {"name": "Perplexity", "url": "https://www.perplexity.ai/", "host": "perplexity.ai",
                   "composer": "textarea,div[contenteditable=true]",
                   "reply": ".prose",
                   "stop": "button[aria-label*='Stop' i]",
                   "send": "button[aria-label*='Submit' i],button[aria-label*='Send' i]"},
    "copilot": {"name": "Copilot", "url": "https://copilot.microsoft.com/", "host": "copilot.microsoft.com",
                "composer": "textarea,div[contenteditable=true]",
                "reply": "[data-content=ai-message],[class*=ai-message]",
                "stop": "button[aria-label*='Stop' i]",
                "send": "button[aria-label*='Submit' i],button[aria-label*='Send' i]"},
    "custom": {"name": "Other chat", "url": "", "host": "", "composer": "", "reply": "", "stop": "", "send": ""},
}

_LIMIT = re.compile(
    r"(you('ve| have)? (reached|hit|used up) (your|the) (\w+ )?(usage |message |free |daily )?(limit|cap)"
    r"|usage (limit|cap) reached|limit resets?|out of (free )?messages|upgrade (now )?to (keep|continue)"
    r"|too many (requests|messages)|try again (later|after|at|in \d))", re.I)
_CHALLENGE = re.compile(
    r"(verify (you are|you're) (a )?human|are you a robot|unusual (activity|traffic)|just a moment\.\.\."
    r"|checking your browser|complete the security check|captcha)", re.I)
_SIGNIN = re.compile(r"(/auth|/login|/signin|/sign-in|accounts\.google\.com|login\.live\.com|/u/login)", re.I)


class AccountError(RuntimeError):
    """Something the user should hear in plain words."""


class LimitReached(AccountError):
    pass


class NeedsYou(AccountError):
    pass


_lock = threading.RLock()
_procs: dict[str, Any] = {}
_ports: dict[str, int] = {}
_board: dict[str, dict] = {}  # account id -> {"state", "task", "started", "last_reply", "error"}
_ask_locks: dict[str, threading.Lock] = {}
_notify: list[Callable[[dict], None] | None] = [None]


# ------------------------------------------------------------------ the saved list


def _file() -> Path:
    return Path(config.DATA_DIR) / "ai_accounts.json"


def _root() -> Path:
    p = Path(config.DATA_DIR) / "ai-accounts"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("accounts", [])
            data.setdefault("rules", {})
            data.setdefault("fallback", True)
            return data
    except Exception:
        pass
    return {"accounts": [], "rules": {}, "fallback": True}


def _save(data: dict) -> None:
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_file())


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def accounts() -> list[dict]:
    return list(_load()["accounts"])


def get(ref: str) -> dict | None:
    """An account by id, label or service name ("claude", "Work GPT"). Ambiguous names return None."""
    ref = (ref or "").strip().lower()
    if not ref:
        return None
    items = accounts()
    for a in items:
        if a["id"] == ref or a["label"].lower() == ref:
            return a
    by_service = [a for a in items if a["service"] == ref or SERVICES[a["service"]]["name"].lower() == ref
                  or (ref in ("gpt", "openai") and a["service"] == "chatgpt")]
    if len(by_service) == 1:
        return by_service[0]
    if by_service:  # several accounts of that service: the one marked default for it, else the first
        return next((a for a in by_service if a.get("default")), by_service[0])
    loose = [a for a in items if ref in a["label"].lower()]
    return loose[0] if len(loose) == 1 else None


def add(service: str, label: str = "", url: str = "", cap: int = DEFAULT_CAP) -> dict:
    service = (service or "").strip().lower()
    if service in ("gpt", "openai"):
        service = "chatgpt"
    if service not in SERVICES:
        raise AccountError(f"I don't know the service '{service}'. Pick one of: " + ", ".join(SERVICES))
    if service == "custom":
        url = (url or "").strip()
        if not re.match(r"^https://[\w.-]+\.[a-z]{2,}(/|$)", url, re.I):
            raise AccountError("Give the chat site's full address, starting with https://")
    with _lock:
        data = _load()
        same = [a for a in data["accounts"] if a["service"] == service]
        name = SERVICES[service]["name"]
        label = (label or "").strip()[:40] or (name if not same else f"{name} {len(same) + 1}")
        if any(a["label"].lower() == label.lower() for a in data["accounts"]):
            raise AccountError(f"There is already an account called '{label}'.")
        acct = {"id": uuid.uuid4().hex[:10], "service": service, "label": label, "url": url or SERVICES[service]["url"],
                "cap": max(1, min(int(cap or DEFAULT_CAP), 500)), "default": not same, "created": time.time(),
                "day": _today(), "today": 0, "last_ask": 0.0, "last_used": 0.0}
        data["accounts"].append(acct)
        _save(data)
    _push()
    return acct


def update(acct_id: str, **changes) -> dict:
    with _lock:
        data = _load()
        acct = next((a for a in data["accounts"] if a["id"] == acct_id), None)
        if acct is None:
            raise AccountError("That account isn't in the list any more.")
        if "label" in changes and str(changes["label"]).strip():
            acct["label"] = str(changes["label"]).strip()[:40]
        if "cap" in changes:
            acct["cap"] = max(1, min(int(changes["cap"]), 500))
        if changes.get("default"):
            for a in data["accounts"]:
                if a["service"] == acct["service"]:
                    a["default"] = a["id"] == acct_id
        _save(data)
    _push()
    return acct


def remove(acct_id: str) -> bool:
    """Take an account off the list and delete its private profile (its sign-in on this PC)."""
    with _lock:
        data = _load()
        before = len(data["accounts"])
        gone = next((a for a in data["accounts"] if a["id"] == acct_id), None)
        data["accounts"] = [a for a in data["accounts"] if a["id"] != acct_id]
        if gone and gone.get("default"):
            nxt = next((a for a in data["accounts"] if a["service"] == gone["service"]), None)
            if nxt:
                nxt["default"] = True
        data["rules"] = {k: v for k, v in data["rules"].items() if v != acct_id}
        _save(data)
    _stop(acct_id)
    _board.pop(acct_id, None)
    shutil.rmtree(_root() / acct_id, ignore_errors=True)
    _push()
    return len(data["accounts"]) < before


def set_rule(kind: str, acct_id: str) -> dict:
    kind = (kind or "").strip().lower()
    if kind not in KINDS:
        raise AccountError("Rules are for: " + ", ".join(KINDS))
    with _lock:
        data = _load()
        if acct_id and not any(a["id"] == acct_id for a in data["accounts"]):
            raise AccountError("That account isn't in the list any more.")
        if acct_id:
            data["rules"][kind] = acct_id
        else:
            data["rules"].pop(kind, None)
        _save(data)
    _push()
    return data["rules"]


def _count(acct_id: str) -> None:
    with _lock:
        data = _load()
        for a in data["accounts"]:
            if a["id"] == acct_id:
                if a.get("day") != _today():
                    a["day"], a["today"] = _today(), 0
                a["today"] = int(a.get("today", 0)) + 1
                a["last_ask"] = a["last_used"] = time.time()
        _save(data)


# ------------------------------------------------------------------ the account's Chrome


def _profile(acct_id: str) -> Path:
    p = _root() / acct_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def _port_file(acct_id: str) -> int:
    try:
        return int((_profile(acct_id) / "DevToolsActivePort").read_text().split()[0])
    except Exception:
        return 0


def _http(method: str, url: str):
    return bgchrome._http(method, url)


def _alive(port: int) -> bool:
    try:
        return bool(port) and "Browser" in _http("GET", f"http://127.0.0.1:{port}/json/version")
    except Exception:
        return False


def running(acct_id: str) -> bool:
    return _alive(_ports.get(acct_id, 0)) or _alive(_port_file(acct_id))


def _start(acct: dict) -> int:
    """This account's Chrome is running (start it minimized, without focus, if not). Returns its debugging port."""
    aid = acct["id"]
    with _lock:
        if _alive(_ports.get(aid, 0)):
            return _ports[aid]
        port = _port_file(aid)
        if _alive(port):
            _ports[aid] = port
            return port
        from . import chrome

        exe = chrome.chrome_exe()
        if not exe:
            raise AccountError("I couldn't find Chrome on this PC, so AI Accounts can't open.")
        try:
            (_profile(aid) / "DevToolsActivePort").unlink()
        except OSError:
            pass
        args = [exe, "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
                f"--user-data-dir={_profile(aid)}", "--no-first-run", "--no-default-browser-check", "--start-minimized",
                "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling", "--window-size=1200,900", acct.get("url") or "about:blank"]
        kw: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if IS_WINDOWS:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 7  # SW_SHOWMINNOACTIVE: minimized, and your window keeps the focus
            kw["startupinfo"] = si
        _procs[aid] = LAUNCH(args, **kw)
        end = time.monotonic() + 15
        while time.monotonic() < end:
            port = _port_file(aid)
            if _alive(port):
                _ports[aid] = port
                return port
            SLEEP(0.25)
        raise AccountError(f"{acct['label']}'s window didn't start in time. Try again in a moment.")


def _stop(acct_id: str) -> None:
    proc = _procs.pop(acct_id, None)
    _ports.pop(acct_id, None)
    if proc is not None:
        try:
            proc.terminate()
        except Exception:
            pass


def _page(acct: dict) -> dict:
    port = _start(acct)
    pages = [t for t in _http("GET", f"http://127.0.0.1:{port}/json/list") if t.get("type") == "page"]
    host = _host(acct)
    mine = next((p for p in pages if host and host in (p.get("url") or "")), None) or (pages[0] if pages else None)
    if mine is None:
        mine = _http("PUT", f"http://127.0.0.1:{port}/json/new?{urllib.parse.quote(acct.get('url') or 'about:blank', safe=':/?=&')}")
    return mine


def _session(acct: dict):
    url = _page(acct).get("webSocketDebuggerUrl")
    if not url:
        raise AccountError(f"{acct['label']}'s window isn't reachable. Press Open and try again.")
    return bgchrome._Session(url)


def _host(acct: dict) -> str:
    host = SERVICES[acct["service"]]["host"]
    if not host and acct.get("url"):
        host = urllib.parse.urlparse(acct["url"]).netloc
    return host


# ------------------------------------------------------------------ reading the page

_PROBE_JS = r"""
(() => {
  const A = %ADAPTER%;
  const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const pick = sel => { if (!sel) return []; try { return [...document.querySelectorAll(sel)].filter(vis); }
                        catch (e) { return []; } };
  let comp = pick(A.composer).pop();
  if (!comp) comp = [...document.querySelectorAll('textarea,[contenteditable=true],[contenteditable=""]')].filter(vis).pop();
  const replies = pick(A.reply);
  const last = replies.length ? replies[replies.length - 1].innerText : '';
  const stop = pick(A.stop).length > 0;
  const body = document.body ? document.body.innerText : '';
  return JSON.stringify({url: location.href, title: document.title, composer: !!comp, busy: stop,
    count: replies.length, last: (last || '').slice(-12000), tail: body.slice(-1500), head: body.slice(0, 1500),
    body_len: body.length});
})()
"""


def _adapter_js(acct: dict) -> str:
    a = SERVICES[acct["service"]]
    return json.dumps({k: a.get(k, "") for k in ("composer", "reply", "stop", "send")})


def _probe(s, acct: dict) -> dict:
    raw = bgchrome._eval(s, _PROBE_JS.replace("%ADAPTER%", _adapter_js(acct)))
    return json.loads(raw or "{}")


def classify(p: dict) -> str:
    """signed out / ready / working / limit / needs you, from one probe of the page."""
    text = f"{p.get('title', '')}\n{p.get('head', '')}\n{p.get('tail', '')}"
    if _CHALLENGE.search(text):
        return "needs you"
    if p.get("busy"):
        return "working"
    if _LIMIT.search(p.get("tail", "") or "") or _LIMIT.search(p.get("last", "")[-600:] or ""):
        return "limit"
    if not p.get("composer") or _SIGNIN.search(p.get("url", "") or ""):
        return "signed out"
    return "ready"


def status(acct_id: str) -> dict:
    """Read one account's page now (only if its window is running: starting Chrome just to look is too heavy)."""
    acct = next((a for a in accounts() if a["id"] == acct_id), None)
    if acct is None:
        raise AccountError("That account isn't in the list any more.")
    b = _board.setdefault(acct_id, {})
    if b.get("state") == "working" and b.get("task"):
        return b  # mid-question: the asker owns the page
    if not running(acct_id):
        b.update(state="off")
        return b
    s = _session(acct)
    try:
        p = _probe(s, acct)
    finally:
        s.close()
    b.update(state=classify(p), last_reply=(p.get("last") or b.get("last_reply", ""))[-12000:], url=p.get("url", ""))
    return b


def refresh_all() -> list[dict]:
    for a in accounts():
        try:
            status(a["id"])
        except Exception as e:
            _board.setdefault(a["id"], {}).update(state="error", error=str(e)[:200])
    _push()
    return public()


# ------------------------------------------------------------------ showing the window


def show(acct_id: str) -> str:
    """Bring this account's window up (start it if needed): sign in there, or watch it work."""
    acct = next((a for a in accounts() if a["id"] == acct_id), None)
    if acct is None:
        raise AccountError("That account isn't in the list any more.")
    s = _session(acct)
    try:
        w = s.call("Browser.getWindowForTarget")
        s.call("Browser.setWindowBounds", {"windowId": w["windowId"], "bounds": {"windowState": "normal"}})
        s.call("Page.bringToFront")
    finally:
        s.close()
    _board.setdefault(acct_id, {}).setdefault("state", "ready")
    _push()
    return f"{acct['label']} is on screen. Sign in there once if you haven't; it remembers."


def hide(acct_id: str) -> str:
    acct = next((a for a in accounts() if a["id"] == acct_id), None)
    if acct is None or not running(acct_id):
        return "That window isn't open."
    s = _session(acct)
    try:
        w = s.call("Browser.getWindowForTarget")
        s.call("Browser.setWindowBounds", {"windowId": w["windowId"], "bounds": {"windowState": "minimized"}})
    finally:
        s.close()
    return f"{acct['label']} is minimized; it keeps working in the background."


# ------------------------------------------------------------------ asking


_FOCUS_JS = r"""
(() => {
  const A = %ADAPTER%;
  const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
  let c = null;
  try { c = [...document.querySelectorAll(A.composer || 'x-none')].filter(vis).pop(); } catch (e) {}
  if (!c) c = [...document.querySelectorAll('textarea,[contenteditable=true],[contenteditable=""]')].filter(vis).pop();
  if (!c) return false;
  c.focus();
  if (c.isContentEditable) { document.execCommand('selectAll'); document.execCommand('delete'); }
  else { c.value = ''; c.dispatchEvent(new Event('input', {bubbles: true})); }
  return true;
})()
"""

_SEND_JS = r"""
(() => {
  const A = %ADAPTER%;
  let b = null;
  try { b = [...document.querySelectorAll(A.send || 'x-none')].filter(e => !e.disabled).pop(); } catch (e) {}
  if (b) { b.click(); return true; }
  return false;
})()
"""


def _lock_for(acct_id: str) -> threading.Lock:
    with _lock:
        return _ask_locks.setdefault(acct_id, threading.Lock())


def _check_allowed(acct: dict) -> None:
    fresh = next((a for a in accounts() if a["id"] == acct["id"]), acct)
    today = int(fresh.get("today", 0)) if fresh.get("day") == _today() else 0
    if today >= int(fresh.get("cap", DEFAULT_CAP)):
        raise LimitReached(f"{fresh['label']} has had its {fresh['cap']} questions for today (your daily cap).")
    wait = MIN_GAP - (time.time() - float(fresh.get("last_ask", 0) or 0))
    if wait > 0:
        SLEEP(wait)  # paced like a person: never two questions back to back


def ask(acct_id: str, prompt: str, new_chat: bool = False, timeout: float = ASK_TIMEOUT) -> str:
    """Type `prompt` into this account's chat, send it, wait for the full answer and return it."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise AccountError("There's nothing to ask.")
    acct = next((a for a in accounts() if a["id"] == acct_id), None)
    if acct is None:
        raise AccountError("That account isn't in the list any more.")
    with _lock_for(acct_id):
        _check_allowed(acct)
        b = _board.setdefault(acct_id, {})
        b.update(state="working", task=prompt[:160], started=time.time(), error="")
        _push()
        s = _session(acct)
        try:
            p = _probe(s, acct)
            here = _host(acct) and _host(acct) in (p.get("url") or "")
            if new_chat or not here:
                s.call("Page.navigate", {"url": acct.get("url") or SERVICES[acct["service"]]["url"]})
                SLEEP(1.0)
                bgchrome._wait_loaded(s)
                p = _probe(s, acct)
            state = classify(p)
            if state == "needs you":
                raise NeedsYou(f"{acct['label']} is showing a 'verify you're human' check. I've left it for you: "
                               "press Open, finish it, then ask again.")
            if state == "signed out":
                raise NeedsYou(f"{acct['label']} isn't signed in. Press Open and sign in once; it remembers.")
            if state == "limit":
                raise LimitReached(f"{acct['label']} says it has reached its usage limit.")
            before_count, before_last = int(p.get("count", 0)), p.get("last", "")
            adapter = _adapter_js(acct)
            if not bgchrome._eval(s, _FOCUS_JS.replace("%ADAPTER%", adapter)):
                raise AccountError(f"I couldn't find the message box on {acct['label']}'s page.")
            s.call("Input.insertText", {"text": prompt})
            SLEEP(0.4)
            if not bgchrome._eval(s, _SEND_JS.replace("%ADAPTER%", adapter)):
                bgchrome._enter(s)
            _count(acct_id)
            reply = _wait_reply(s, acct, before_count, before_last, timeout)
        except AccountError as e:
            b.update(state="limit" if isinstance(e, LimitReached) else "needs you" if isinstance(e, NeedsYou)
                     else "error", error=str(e))
            _push()
            raise
        except bgchrome.WebError as e:
            b.update(state="error", error=str(e)[:200])
            _push()
            raise AccountError(f"{acct['label']}'s window stopped answering ({e}).") from e
        finally:
            s.close()
        b.update(state="ready", last_reply=reply, task="", finished=time.time())
        _push()
        return reply


def _wait_reply(s, acct: dict, before_count: int, before_last: str, timeout: float) -> str:
    """Until the answer has stopped growing: the stop button is gone and the text was the same twice in a row."""
    end = time.monotonic() + timeout
    seen, same = "", 0
    while time.monotonic() < end:
        SLEEP(1.0)
        p = _probe(s, acct)
        state = classify(p)
        if state == "needs you":
            raise NeedsYou(f"{acct['label']} stopped on a 'verify you're human' check. Press Open to finish it.")
        last = p.get("last", "")
        new = int(p.get("count", 0)) > before_count or (last and last != before_last)
        if state == "limit" and not new:
            raise LimitReached(f"{acct['label']} says it has reached its usage limit.")
        if not new or p.get("busy"):
            same = 0
            continue
        same = same + 1 if last == seen else 0
        seen = last
        if same >= 2:
            return last.strip()
    if seen:
        return seen.strip() + "\n\n(The answer was still coming when I stopped waiting.)"
    raise AccountError(f"{acct['label']} didn't answer within {int(timeout)} seconds.")


# ------------------------------------------------------------------ choosing an account


def choose(account: str = "", kind: str = "") -> list[dict]:
    """Accounts to try, best first: the one named, else the rule for this kind of work, else the defaults. After the
    first, only accounts on OTHER services follow (no rotating between accounts of one service to dodge limits)."""
    items = accounts()
    if not items:
        raise AccountError("No AI accounts yet. Add one in the AI Accounts section.")
    first = get(account) if account else None
    if account and first is None:
        raise AccountError(f"I couldn't tell which account '{account}' is. Your accounts: "
                           + ", ".join(a["label"] for a in items))
    if first is None and kind:
        rule = _load()["rules"].get(kind.strip().lower())
        first = next((a for a in items if a["id"] == rule), None)
    if first is None:
        first = next((a for a in items if a.get("default")), items[0])
    order = [first]
    for a in items:
        if a.get("default") and a["service"] not in {x["service"] for x in order}:
            order.append(a)
    return order


def ask_best(prompt: str, account: str = "", kind: str = "", new_chat: bool = False) -> tuple[dict, str, list[str]]:
    """Ask the chosen account; if it is limited or needs you, the next service's default account. Returns
    (account used, reply, notes about accounts that were skipped)."""
    notes: list[str] = []
    last_error: AccountError | None = None
    order = choose(account, kind)
    if account:
        order = order[:1]  # they named this account: say why it couldn't, never quietly use another one
    for acct in order:
        try:
            return acct, ask(acct["id"], prompt, new_chat=new_chat), notes
        except (LimitReached, NeedsYou) as e:
            notes.append(str(e))
            last_error = e
    raise last_error or AccountError("None of your AI accounts could answer.")


# ------------------------------------------------------------------ ask them all at once ("council")


def council_choice(ids: list[str] | None = None, limit: int = 4) -> list[dict]:
    """The accounts for one question to several AIs: the ones picked, else one per service (its default first)."""
    items = accounts()
    if not items:
        raise AccountError("No AI accounts yet. Add one in the AI Accounts section.")
    if ids:
        picked = [a for a in items if a["id"] in ids]
        if not picked:
            raise AccountError("None of those accounts are in the list any more.")
        return picked[:limit]
    out: list[dict] = []
    for a in sorted(items, key=lambda a: not a.get("default")):
        if a["service"] not in {x["service"] for x in out}:
            out.append(a)
    return out[:limit]


def ask_council(prompt: str, ids: list[str] | None = None, new_chat: bool = True,
                timeout: float = ASK_TIMEOUT) -> list[dict]:
    """The same question to several accounts at once (each in its own window, in parallel). One result per account:
    {id, label, service, service_name, text | error, seconds}. An account that fails doesn't stop the others."""
    import concurrent.futures as cf

    picked = council_choice(ids)

    def one(a: dict) -> dict:
        t = time.monotonic()
        row = {"id": a["id"], "label": a["label"], "service": a["service"], "service_name": SERVICES[a["service"]]["name"]}
        try:
            row["text"] = ask(a["id"], prompt, new_chat=new_chat, timeout=timeout)
        except AccountError as e:
            row["error"] = str(e)
        except Exception as e:  # a window that died mid-answer must not sink the other answers
            logging.getLogger(__name__).warning("council: %s failed: %s", a["id"], e)
            row["error"] = "Its window stopped answering. Open it from AI Accounts to check."
        row["seconds"] = round(time.monotonic() - t, 1)
        return row

    if not (prompt or "").strip():
        raise AccountError("There's nothing to ask.")
    with cf.ThreadPoolExecutor(max_workers=len(picked), thread_name_prefix="ai-council") as pool:
        return list(pool.map(one, picked))


def council_text(prompt: str, results: list[dict], limit: int = 3500) -> str:
    """The answers side by side as text, for the model (or the user) to compare and merge."""
    parts = [f"Question: {prompt.strip()[:600]}"]
    for r in results:
        head = f"--- {r['label']} ({r['service_name']}, {r.get('seconds', 0)} s)"
        body = r.get("text") or f"(no answer: {r.get('error', 'unknown')})"
        parts.append(f"{head}\n{body.strip()[:limit]}")
    return "\n\n".join(parts)


# ------------------------------------------------------------------ backup brain


def fallback_on() -> bool:
    return bool(_load().get("fallback", True))


def set_fallback(on: bool) -> bool:
    with _lock:
        data = _load()
        data["fallback"] = bool(on)
        _save(data)
    _push()
    return bool(on)


def fallback_answer(text: str, timeout: float = 90.0) -> tuple[dict, str] | None:
    """When no AI key can be reached (offline is different: then the websites can't be reached either), answer the
    user's message with their own default account instead of saying "I can't think right now". None = not possible."""
    text = (text or "").strip()
    if not text or not fallback_on() or not accounts():
        return None
    try:
        order = choose(kind="chat")
    except AccountError:
        return None
    for acct in order:
        try:
            return acct, ask(acct["id"], text, timeout=timeout)
        except Exception as e:  # limit, signed out, a dead window: try the next service, never raise into the agent
            logging.getLogger(__name__).info("backup brain: %s didn't answer: %s", acct["id"], e)
            continue
    return None


# ------------------------------------------------------------------ what the HUD shows


def public() -> list[dict]:
    rules = _load()["rules"]
    out = []
    for a in accounts():
        b = _board.get(a["id"], {})
        today = int(a.get("today", 0)) if a.get("day") == _today() else 0
        out.append({
            "id": a["id"], "label": a["label"], "service": a["service"], "service_name": SERVICES[a["service"]]["name"],
            "url": a.get("url", ""), "default": bool(a.get("default")), "cap": a.get("cap", DEFAULT_CAP),
            "today": today, "last_used": a.get("last_used", 0),
            "state": b.get("state") or ("off" if not _ports.get(a["id"]) else "ready"),
            "task": b.get("task", ""), "started": b.get("started", 0), "error": b.get("error", ""),
            "last_reply": (b.get("last_reply") or "")[-600:],
            "rules": [k for k, v in rules.items() if v == a["id"]],
        })
    return out


def payload() -> dict:
    return {"type": "ai_accounts", "accounts": public(), "kinds": list(KINDS), "fallback": fallback_on(),
            "services": [{"id": k, "name": v["name"]} for k, v in SERVICES.items()]}


def set_notify(callback: Callable[[dict], None] | None) -> None:
    _notify[0] = callback


def _push() -> None:
    cb = _notify[0]
    if cb is not None:
        try:
            cb(payload())
        except Exception:
            logger.debug("ai_accounts push failed", exc_info=True)


def stop_all() -> None:
    for aid in list(_procs):
        _stop(aid)
