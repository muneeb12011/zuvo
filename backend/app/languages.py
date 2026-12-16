"""
Urdu and English together.

Pakistani speech mixes the two inside one sentence, so the assistant has to hear both, answer in kind, and be
spoken aloud by a voice that can pronounce each part. Three small pieces live here:

  - split_by_script(): cuts a sentence into Urdu runs (Arabic script) and English runs (Latin script), so each
    run can be spoken by its own voice.
  - rules(): the instruction added to the model's prompt so it answers in the language the person used.
  - has_urdu(): a cheap check.

Urdu is written in Urdu script wherever it will be spoken, because a Latin-letter "Roman Urdu" sentence read by an
English voice is unintelligible. Anything the person must type or read back exactly (file names, paths,
commands) stays as it is.
"""

from __future__ import annotations

import re

from . import config

# Arabic, Arabic Supplement, Arabic Presentation Forms A and B: everything Urdu is written with.
_URDU = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN = re.compile(r"[A-Za-z]")


def has_urdu(text: str) -> bool:
    return bool(_URDU.search(text or ""))


def split_by_script(text: str) -> list[tuple[str, str]]:
    """[("ur", "ہاں جی، ہو گیا۔"), ("en", " Chrome "), ("ur", "کھل گیا ہے۔")]

    Spaces, digits and punctuation stay with the run they sit in, so numbers inside an Urdu sentence are read
    in Urdu and a full stop stays with its sentence.
    """
    runs: list[list[str]] = []  # [script, text]
    pending = ""  # neutral characters seen before the first letter
    for ch in text or "":
        script = "ur" if _URDU.match(ch) else "en" if _LATIN.match(ch) else None
        if script is None:
            if runs:
                runs[-1][1] += ch
            else:
                pending += ch
        elif runs and runs[-1][0] == script:
            runs[-1][1] += ch
        else:
            runs.append([script, pending + ch])
            pending = ""
    if not runs and pending.strip():
        runs.append(["en", pending])
    return [(s, t) for s, t in runs if t.strip()]


def speech_runs(text: str) -> list[tuple[str, str]]:
    """Runs to speak, each with the voice for its script. A short English bit inside an Urdu sentence (an app name,
    "OK", "email") is read by the Urdu voice too, so an Urdu reply sounds like one Urdu speaker instead of jumping
    to an English voice for one word. Longer English stays with the English voice."""
    runs = split_by_script(text)
    if not any(s == "ur" for s, _ in runs):
        return runs
    out: list[list[str]] = []
    for script, part in runs:
        if script == "en" and len(re.findall(r"[A-Za-z0-9]+", part)) <= 3:
            script = "ur"
        if out and out[-1][0] == script:
            out[-1][1] += part
        else:
            out.append([script, part])
    return [(s, t) for s, t in out]


def reply_language() -> str:
    """The one language Zuvo replies in: "en" or "ur".

    It is the language chosen in Talk's "I speak" switch (config.LANGUAGE), which saying "talk in English" or
    "Urdu mein baat karo" also flips. Only JARVIS_REPLY_LANGUAGE=en in backend/.env forces English. An "English
    only" preference saved by older versions (standing_prefs.json) is ignored: on the PC it kept Urdu mode
    answering in English (2026-12-15)."""
    import os

    if os.environ.get("JARVIS_REPLY_LANGUAGE", "").strip().lower() == "en":
        return "en"
    return "ur" if config.LANGUAGE == "ur" else "en"


def name(lang: str | None = None) -> str:
    return "Urdu" if (lang or reply_language()) == "ur" else "English"


# ------------------------------------------------------------------ is this text in the chosen language?

# Things that stay exactly as they are in any language, so they never count for or against one: code, links,
# e-mail addresses, file paths and names, quoted text (someone else's words, a subject line), and words with digits
# or underscores (IDs, model names).
_EXACT = re.compile(
    r"```.*?```|`[^`\n]*`"
    r"|https?://\S+|www\.\S+"
    r"|[\w.+-]+@[\w-]+\.[\w.]+"
    r"|[A-Za-z]:[\\/][^\s]*|(?:~|\.{1,2})?/[\w.-]+(?:/[\w.-]+)+"
    r"|\b[\w-]+\.(?:[a-z0-9]{2,5})\b"
    r'|"[^"\n]{1,200}"|“[^”\n]{1,200}”|«[^»\n]{1,200}»'
    r"|\b\w*[\d_]\w*\b",
    re.S,
)

# Common Roman Urdu words. Left out on purpose: words that are also everyday English (main, me, the, to, so, he,
# hi, us, hum, bin, par), so an English sentence is never taken for Urdu.
_ROMAN_URDU = frozenset(
    "hai hain hay kya kia nahi nahin nhi nai mein mujhe mujhy aap apka apki apko tum tumhe tumhara karo karna kardo "
    "kar raha rahi rahe gaya gayi gaye hoga hogi tha thi ka ki ke ko se bhi aur theek thik acha accha achha ji jee "
    "haan bas abhi sab kuch koi yeh woh wo kaise kese kyun kyon kab kahan jab tab phir hamara mera meri tera teri "
    "bohat bahut zaroor shukriya batao bata dekho dekh chalo chal wala wali wale diya diye liya liye".split()
)


def _strip_exact(text: str) -> str:
    return _EXACT.sub(" ", text or "")


def roman_urdu_share(text: str) -> float:
    """Share of the words that are Roman Urdu (0..1); 0 for fewer than three words."""
    words = re.findall(r"[a-z']+", _strip_exact(text).lower())
    if len(words) < 3:
        return 0.0
    hits = sum(1 for w in words if w in _ROMAN_URDU)
    return hits / len(words) if hits >= 2 else 0.0


def mismatch(text: str, lang: str | None = None) -> bool:
    """True when `text` is clearly not in the chosen language: Urdu (in either script) while English is chosen, or
    English / Roman Urdu while Urdu is chosen. Names, paths, links, code and quotes don't count, and very short
    text ("OK.", "Chrome.") never counts as wrong."""
    import os

    if os.environ.get("JARVIS_INTEL", "on") == "off":
        return False
    lang = lang or reply_language()
    body = _strip_exact(text)
    urdu = len(_URDU.findall(body))
    latin = len(_LATIN.findall(body))
    if lang == "en":
        # Urdu script is wrong in English mode at any length ("ہاں جی"); Roman Urdu needs a few words to be sure.
        if urdu >= 3 and urdu / (urdu + latin) > 0.2:
            return True
        return urdu + latin >= 8 and roman_urdu_share(body) >= 0.3
    if urdu + latin < 8:
        return False
    # Urdu chosen: app and site names in an Urdu sentence are fine; a sentence that is mostly Latin letters is not.
    return urdu / (urdu + latin) < 0.4


def fix_note(lang: str | None = None) -> str:
    """What the agent is told when its reply came out in the wrong language (agent.py asks once)."""
    lang = lang or reply_language()
    if lang == "ur":
        return ("[Your last reply was not in Urdu. The user chose Urdu. Write the same reply again in Urdu, in Urdu "
                "script (never Roman letters). Keep app and site names, file names, paths, links, code, numbers and "
                "quoted text exactly as they are. No notes about your thinking.]")
    return ("[Your last reply was not in English. The user chose English. Write the same reply again only in "
            "English. Keep names, file names, paths, links, code, numbers and quoted text exactly as they are. No "
            "notes about your thinking.]")


def rewrite_system(lang: str | None = None) -> str:
    """System prompt for rewriting one spoken sentence into the chosen language (talk.py)."""
    if (lang or reply_language()) == "ur":
        return ("Rewrite the user's text in natural, spoken Urdu written in Urdu script, the way an educated "
                "Pakistani says it. Same meaning, same length. Keep app and site names, file names and numbers as "
                "they are. Output only the rewritten text, nothing else.")
    return ("Rewrite the user's text in natural spoken English. Same meaning, same length. Keep names, file names "
            "and numbers as they are. Output only the rewritten text, nothing else.")


def rules(spoken: bool = False) -> str:
    """The language instruction for the system prompt: exactly one language, the one the user chose."""
    pure = (" Write only the reply itself: never your private reasoning, plans or notes, and never words in "
            "another language or script (no Chinese, Hindi or other scripts).")
    exact = (" Names, file names, paths, commands, links, code, tool arguments and other people's words you quote "
             "(a message, a subject line) stay exactly as they are and are never translated.")
    if reply_language() == "en":
        return (
            "LANGUAGE: The user chose English. Reply only in English, every time: even when they write or speak "
            "Urdu or Roman Urdu, and even if earlier messages in this conversation were in Urdu. Never answer in "
            "Urdu or Roman Urdu." + exact + pure + "\n\n"
        )
    # Urdu chosen: real Urdu, not English with an Urdu word or two, and not English because the message was.
    return (
        "LANGUAGE: The user chose Urdu. Reply only in proper, natural Urdu (اردو) written in Urdu script, the way "
        "an educated Pakistani speaks it, every time: even when their message is in English or has English words "
        "in it, and even if earlier messages in this conversation were in English. Use everyday Urdu words "
        "(شکریہ، ضرور، ابھی، ہو گیا، کھول دیا، بھیج دیا، فائل، فولڈر) instead of English ones, and Urdu, not Hindi, "
        "vocabulary (شکریہ not dhanyavaad). Never write Urdu in Roman letters: your reply is read aloud by an Urdu "
        "voice, and Roman letters are read by the English voice. Only app and website names, file names, paths, "
        "commands, e-mail addresses and code stay in Latin letters. Example: "
        "'جی، ہو گیا۔ Chrome کھل گیا ہے اور فائل ڈیسک ٹاپ پر محفوظ کر دی ہے۔' Numbers may stay as digits." + exact + pure
        + "\n\n"
    )
