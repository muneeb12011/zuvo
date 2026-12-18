"""
Fast path: ordinary one-line commands run without asking the model (INTELLIGENCE-2.md).

"Open Notepad", "set volume to 30", "open my Downloads folder", "create a folder called Projects", "open a new
tab", "search Microsoft 365", "close this tab" each took one to three model calls (and sometimes the wrong tool).
They're recognised here by plain patterns and turned into the same step list a compiled shortcut uses
(compiler.py), so they run through agent._execute: the permission engine, active rules, contracts, undo and the
action log all still apply. Anything longer, vaguer or with more than one request goes to the model as before.

Rules of thumb that keep this safe:
  - only short, single-clause commands ("open notepad and email Ali" is not one);
  - only apps that are really installed (an alias or a Start-menu name), so "open the report" isn't an app;
  - a follow-up ("new tab", "search X", "close it") goes to the window we were working in (worldstate.py).

JARVIS_FASTPATH=off turns it off.
"""

from __future__ import annotations

import os
import re

_POLITE = re.compile(r"^\W*(?:(?:hey|ok|okay|please|pls|zuvo|jarvis|can you|could you|now|just|bro)\W+)*", re.I)
_TAIL = re.compile(r"(?:\W+(?:please|pls|now|right now|for me|bro|thanks|thank you))*\W*$", re.I)
_MULTI = re.compile(r"\b(and then|then|after that|also|aur|phir)\b|[,;]\s*\w+\s+\w+", re.I)

_FOLDERS = {"downloads": "downloads", "download": "downloads", "documents": "documents", "docs": "documents",
            "desktop": "desktop", "pictures": "pictures", "photos": "pictures", "music": "music", "videos": "videos"}
_SITE = r"(?P<site>(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|pk|co|ai|dev|app|new|edu|gov|me|tv|uk|in)(?:/\S*)?)"

PATTERNS: list[tuple[str, re.Pattern]] = [
    # "Mujhe dikhao" teach mode: start watching the person do a task (show me once), in Urdu or English
    ("teach", re.compile(r"^(?:mujhe dikhao|main dikhata hoo?n|main dikhati hoo?n|main (?:aap ko |tumhe |apko )?(?:sikhata|sikhati) hoo?n|"
                         r"dekho main kaise karta hoo?n|dekho main karta hoo?n|dekho aur seekho|seekh lo|sikh lo|watch me(?: do (?:it|this))?|"
                         r"let me show you(?: how)?|i'?ll show you(?: how)?)(?:\W+(?P<about>.{3,60}))?$", re.I)),
    ("teachstop", re.compile(r"^(?:done|bas|bas karo|ho gaya|ho gya|khatam|ruk jao|stop watching|done showing|i'?m done|that'?s it)$", re.I)),
    # Khata by voice: "Ali ke 5000 likh do" (udhaar given), "Ali ne 2000 de diye" (payment received)
    ("khata_gave", re.compile(r"^(?P<name>[a-z][a-z .']{1,30}?) (?:ke|ka|ki|k) (?:khate (?:mein|me) )?(?P<amt>\d[\d,]*(?:\.\d+)?(?: ?(?:k|hazar|hazaar|lakh|lac))?)"
                              r"(?: (?:rupay|rupaye|rupees|rs))?(?: (?:udhaa?r|udhar))? (?:likh do|likh lo|likho|likhdo|daal do|dal do|add kar do)$", re.I)),
    ("khata_got", re.compile(r"^(?P<name>[a-z][a-z .']{1,30}?) ne (?P<amt>\d[\d,]*(?:\.\d+)?(?: ?(?:k|hazar|hazaar|lakh|lac))?)(?: (?:rupay|rupaye|rupees|rs))?"
                             r" (?:de diye|dey diye|diye|diay|de diya|jama (?:karwa|kara) diye|wapas kar diye|wapas diye|paid|pay kar diye)$", re.I)),
    # Today / khata questions: answered from local data, no model needed
    ("ledger", re.compile(r"^(?:aaj ka hisaa?b(?: kitaab)?|aaj ka kaam|aaj kya kiya|aaj kya kya kiya|today'?s (?:ledger|work|report)|"
                          r"what did you do today|what have you done today|time saved(?: today)?)\??$", re.I)),
    ("khata_list", re.compile(r"^(?:kis kis (?:ka|ke|ki) (?:udhaa?r|udhar|paise) (?:baqi|baaki|reh ?ta|rehta) hai|kis kis ne (?:paise )?dene hain|"
                              r"(?:mera |poora |pura )?khata dikhao|udhaa?r (?:ki )?list|who owes(?: me)?(?: money)?|show (?:my |the )?khata)\??$", re.I)),
    ("khata_one", re.compile(r"^(?P<name>[a-z][a-z .']{1,30}?) (?:ka|ke|ki) (?:khata|hisaa?b|balance|udhaa?r|udhar)(?: (?:kitna|kya) (?:hai|hy|he))?"
                             r"(?: dikhao| batao)?\??$", re.I)),
    ("khata_undo", re.compile(r"^(?:khata (?:ki )?(?:last|pichli|aakhri) entry (?:wapas|cancel|hata do|mita do)|undo (?:the )?(?:last )?khata(?: entry)?|"
                              r"(?:last|pichli|aakhri) (?:khata )?entry (?:wapas lo|wapas le lo|cancel karo|hata do|mita do))$", re.I)),
    ("volume", re.compile(r"^(?:set |turn |put )?(?:the )?(?:volume|sound|awaz)(?: level)?(?: to| at)? (?P<n>\d{1,3})(?: ?%| percent)?$", re.I)),
    ("mute", re.compile(r"^(?:mute|unmute)(?: the)?(?: sound| volume| audio)?$", re.I)),
    ("folder", re.compile(r"^(?:open|show)(?: me)?(?: my| the)? (?P<f>downloads?|documents|docs|desktop|pictures|photos|music|videos)(?: folder)?$", re.I)),
    ("mkdir", re.compile(r"^(?:create|make|new)(?: a)?(?: new)? folder(?: called| named)? [\"']?(?P<name>[\w .()-]{1,60}?)[\"']?"
                         r"(?: (?:in|on|inside) (?:my |the )?(?P<where>downloads?|documents|docs|desktop|pictures|music|videos|[a-z]:\\[^\"']+))?$", re.I)),
    ("newtab", re.compile(r"^(?:open |make |create )?(?:a |the |one )?new tab(?: (?:in|on) (?:the )?(?:existing |same |open |my )?chrome)?"
                          r"(?:(?: and)? (?:search(?: for)?|go to|open) (?P<q>.{2,80}))?$", re.I)),
    ("search", re.compile(r"^(?:search|google|look up)(?: for)? (?P<q>.{2,80}?)(?: on google| in chrome| on chrome| there)?$", re.I)),
    ("closetab", re.compile(r"^close (?:this|the|that) tab$", re.I)),
    ("site", re.compile(r"^(?:open|go to|visit)(?: the)? " + _SITE + r"(?: (?:in|on) (?:my )?chrome)?$", re.I)),
    ("app", re.compile(r"^(?:open|launch|start|run)(?: the| my)? (?P<app>[a-z][\w .+-]{1,30}?)(?: app| application)?$", re.I)),
]

_NOT_APPS = {"file", "folder", "tab", "new tab", "it", "that", "this", "them", "window", "the file", "browser", "page",
             "link", "website", "site", "document", "pdf", "sheet", "excel sheet", "word file", "email", "mail"}


def enabled() -> bool:
    return os.environ.get("JARVIS_FASTPATH", "on").lower() != "off" and os.environ.get("JARVIS_INTEL", "on") != "off"


def _clean(text: str) -> str:
    t = _POLITE.sub("", (text or "").strip())
    return _TAIL.sub("", t).strip()


def _app_known(name: str) -> bool:
    n = name.lower().strip()
    if n in _NOT_APPS or len(n) < 2:
        return False
    try:
        from .tools import system

        return system.app_known(n)
    except Exception:
        return False


def classify(text: str) -> tuple[str, dict] | None:
    """(intent, slots) for a simple command, else None."""
    t = _clean(text)
    if not t or len(t) > 90 or len(t.split()) > 12 or "\n" in t:
        return None
    for intent, rx in PATTERNS:
        m = rx.match(t)
        if not m:
            continue
        slots = {k: (v or "").strip() for k, v in m.groupdict().items()}
        if intent not in ("newtab",) and _MULTI.search(re.sub(r"(?<=\d),(?=\d)", "", t)):  # "5,000" is one number
            return None
        if intent == "app" and not _app_known(slots["app"]):
            return None
        if intent == "teachstop" and not _recording():
            return None  # "bas" / "done" only mean "stop watching" while Zuvo is watching
        if intent == "search" and re.search(r"\b(files?|folders?|downloads|documents|desktop|pc|computer|emails?|inbox|"
                                            r"drive|disk)\b", slots["q"], re.I):
            return None  # "search my files for X" is a file search, not the web
        return intent, slots
    return None


def _recording() -> bool:
    try:
        from .tools.skill_tools import RECORDER

        return bool(RECORDER.active)
    except Exception:
        return False


def _step(tool: str, **args) -> dict:
    return {"tool": tool, "args": args}


def route(text: str) -> dict | None:
    """A step plan in the compiler's shape, or None to let the model handle it."""
    if not enabled():
        return None
    hit = classify(text)
    if hit is None:
        return None
    intent, s = hit
    from . import standing_prefs, worldstate

    if intent == "teach":
        steps = [_step("start_recording", about=s.get("about", ""))]
    elif intent == "teachstop":
        steps = [_step("stop_recording")]
    elif intent in ("khata_gave", "khata_got"):
        steps = [_step("khata", action="gave" if intent == "khata_gave" else "got", name=s["name"].strip().title(),
                       amount=s["amt"])]
    elif intent == "ledger":
        steps = [_step("todays_ledger")]
    elif intent == "khata_list":
        steps = [_step("khata", action="balance")]
    elif intent == "khata_one":
        if s["name"].strip().lower() in ("aaj", "aj", "today", "mera", "poora", "pura", "sab", "is", "us"):
            return None
        steps = [_step("khata", action="balance", name=s["name"].strip().title())]
    elif intent == "khata_undo":
        steps = [_step("khata", action="undo")]
    elif intent == "volume":
        steps = [_step("set_volume", percent=max(0, min(100, int(s["n"]))))]
    elif intent == "mute":
        steps = [_step("media_control", action="mute")]
    elif intent == "folder":
        steps = [_step("open_path", path=_FOLDERS[s["f"].lower()])]
    elif intent == "mkdir":
        where = s.get("where") or ""
        base = _FOLDERS.get(where.lower(), where) if where else ""
        if not base:
            last = worldstate.get("folder")
            base = last.label if last else "desktop"
        sep = "\\" if re.match(r"^[a-z]:\\", base, re.I) else "/"
        steps = [_step("make_folder", path=base.rstrip("\\/") + sep + s["name"].strip())]
    elif intent in ("newtab", "search", "closetab"):
        if not standing_prefs.chrome_only():
            if intent == "search":
                import urllib.parse

                steps = [_step("open_url", url="https://www.google.com/search?q=" + urllib.parse.quote_plus(s["q"]))]
            else:
                return None  # another browser: the model drives it with the screen tools
        elif intent == "closetab":
            steps = [_step("chrome_tab", action="close")]
        else:
            steps = [_step("chrome_tab", action="new_tab", text=s.get("q", ""))]
    elif intent == "site":
        steps = [_step("open_url", url=s["site"])]
    elif intent == "app":
        steps = [_step("open_app", name=s["app"])]
    else:
        return None
    from . import experience

    if any(experience.failed_before(st["tool"], st["args"]) for st in steps):
        return None  # this failed here before: let the model choose another way (it sees the pitfall)
    return {"id": None, "name": intent, "status": "builtin", "builtin": True, "steps": steps}
