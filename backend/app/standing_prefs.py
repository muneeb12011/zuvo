"""
Standing preferences the user states in their own words and expects to stick: "use Chrome only", "talk in
English with me". Saved in <data folder>/standing_prefs.json, so a restart doesn't forget them.

Only the user's own words change these (main._handle_user_text, the HUD and the paired phone); a web page, a
file or the model can't. Settings can also set them: JARVIS_BROWSER=chrome|any and JARVIS_REPLY_LANGUAGE=en|auto
in backend/.env win over the saved value.
"""

from __future__ import annotations

import json
import os
import re
import threading

from . import config

FILE = config.DATA_DIR / "standing_prefs.json"
_lock = threading.Lock()
# The user asked for Chrome only on 2026-11-28; Chrome-only is the default for a fresh install too, because the
# separate automation browser is never signed in. JARVIS_BROWSER=any brings the old behaviour back.
DEFAULTS = {"browser": "chrome", "reply_language": "auto", "chrome_profile": "", "learning": "on"}


def _load() -> dict:
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get(key: str) -> str:
    env = {"browser": "JARVIS_BROWSER", "reply_language": "JARVIS_REPLY_LANGUAGE"}.get(key)
    if env and os.environ.get(env):
        return os.environ[env].strip().lower()
    return str(_load().get(key, DEFAULTS.get(key, "")))


def set(key: str, value: str) -> None:  # noqa: A001 - reads well at the call sites: standing_prefs.set(...)
    with _lock:
        data = _load()
        data[key] = value
        FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def chrome_only() -> bool:
    if os.environ.get("JARVIS_INTEL", "on") == "off":  # the benchmark's "before" run (intel_bench.py)
        return False
    try:  # a task rule ("use Edge for this task") or a newer standing rule wins (constraints.py)
        from . import constraints

        rule = constraints.effective("browser")
        if rule is not None:
            return rule.value == "chrome"
    except Exception:
        pass
    return get("browser") != "any"


def english_only() -> bool:
    return get("reply_language") == "en"


def all_prefs() -> dict:
    return {k: get(k) for k in DEFAULTS}


# --- the user's words

_CHROME = re.compile(
    r"\b(use|work (on|in)|do (it|everything|all|work) (on|in)|open (it )?(on|in)|only|strictly|always)\b[^.?!]{0,40}"
    r"\bchrome\b|\b(existing|open|opened|my|already open(ed)?) chrome\b|\bchrome (only|hi|he)\b"
    r"|\b(don'?t|dont|do not|never|stop)\b[^.?!]{0,25}\b(use|open|using|opening)\b[^.?!]{0,25}"
    r"\b(edge|this browser|that browser|new browser|other browser|separate browser|another browser)\b",
    re.I,
)
_ANY_BROWSER = re.compile(r"\b(any browser is fine|use (the )?default browser|you can use edge|use edge)\b", re.I)
# "Talk to me in English" / "Urdu mein baat karo": switch the language Zuvo listens and replies in. Only about how
# Zuvo talks to you: "reply to Ali in English" or "write the email in Urdu" is about a message, not a switch.
_ENGLISH = re.compile(
    r"\b(talk|speak)\b(?: to me| with me)?[^.?!,]{0,15}\b(in )?english\b"
    r"|\b(reply|answer|respond)\b (?:to me |me )(?:only )?in english\b"
    r"|\benglish (mein|me|main) (baat karo|baat kro|bolo|bat karo)\b"
    r"|\b(?:from now on|always) (?:in )?english\b|^\s*english only\s*[.!]?\s*$", re.I)
_URDU = re.compile(
    r"\b(talk|speak)\b(?: to me| with me)?[^.?!,]{0,15}\b(in )?urdu\b"
    r"|\b(reply|answer|respond)\b (?:to me |me )(?:only )?in urdu\b"
    r"|\burdu (mein|me|main) (baat karo|baat kro|bolo|bat karo)\b"
    r"|\b(?:from now on|always) (?:in )?urdu\b|^\s*urdu only\s*[.!]?\s*$"
    r"|اردو میں (?:بات کرو|بات کریں|بولو|بولیں)", re.I)
_PROFILE = re.compile(r"\b(?:open|use)\s+(?:the\s+)?([a-z][\w-]{1,30})(?:'s)?\s+chrome\b", re.I)
_NOT_NAMES = {"my", "the", "existing", "open", "opened", "google", "new", "this", "that", "your", "only", "same"}


def learn(text: str, switch_language=None) -> list[str]:
    """Save any standing preference stated in `text`. Returns short notes of what changed (for the HUD).

    switch_language(lang) changes the language Zuvo listens and replies in (voice.set_language), the same switch
    as Talk's "I speak". Without it (the benchmark), the old saved English-only preference is used."""
    t = (text or "")[:600]
    notes: list[str] = []
    if _ANY_BROWSER.search(t):
        if get("browser") != "any":
            set("browser", "any")
            notes.append("Okay: I may use other browsers again.")
    elif _CHROME.search(t) and get("browser") != "chrome":
        set("browser", "chrome")
        notes.append("Saved: web work only in your open Chrome.")
    m = _PROFILE.search(t)
    if m and m.group(1).lower() not in _NOT_NAMES and get("chrome_profile").lower() != m.group(1).lower():
        set("chrome_profile", m.group(1))
        notes.append(f"Saved: Chrome profile '{m.group(1)}'.")
    wants = "en" if _ENGLISH.search(t) else "ur" if _URDU.search(t) else ""
    if wants and switch_language is not None:
        if config.LANGUAGE != wants or (wants == "ur" and english_only()):  # already there: no model reload
            if switch_language(wants):
                notes.append("Switched to English: I'll listen and reply in English." if wants == "en"
                             else "اردو میں بدل دیا: اب میں اردو میں سنوں گا اور جواب دوں گا۔")
    elif wants == "en" and get("reply_language") != "en":
        set("reply_language", "en")
        notes.append("Saved: I'll reply in English.")
    elif wants == "ur" and get("reply_language") != "auto":
        set("reply_language", "auto")
        notes.append("Saved: I'll answer in Urdu.")
    return notes
