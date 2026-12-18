"""
The automation finder: Zuvo notices work you keep doing by hand and offers to take it over.

Other assistants wait to be told what to automate. This one reads the private activity timeline (activity.py:
which window was in front, sampled every few seconds, all on this PC) and looks for two shapes of repeated work:

  BACK AND FORTH  Many switches between the same two windows in a short time, like copying rows from an email into
                  a sheet, or from a PDF into a form. ("You went between Gmail and the 'Leads' sheet 24 times in
                  18 minutes.")
  SAME ROUTINE    The same few windows opened in the same order on several different days. ("Most days around 9:10
                  you open Outlook, then the 'Daily sales' workbook, then WhatsApp.")

Each idea comes with a ready request ("Take it over" sends it to Zuvo, who then asks what goes where or offers
"Show me once"), and can be dismissed for good. Ideas are offered at most one at a time and at most once a day, only
while the person is around (a HUD is open), never about password managers or Zuvo itself, and the whole thing
follows the activity timeline switch in Settings. Nothing leaves the PC unless the person taps "Take it over".
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

PINGPONG_WINDOW_S = 20 * 60  # look for back-and-forth inside this much time
PINGPONG_MIN_SWITCHES = 10  # A->B->A... at least this many switches
ROUTINE_MIN_DAYS = 3  # the same sequence on at least this many different days
ROUTINE_LEN = 3  # windows in a routine
MIN_SPAN_S = 4  # a window shown for less than this is passing through, not work
LOOKBACK_DAYS = 14
OFFER_EVERY_S = 24 * 3600
CHECK_EVERY_S = 30 * 60
_SKIP_APPS = {"lockapp.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
              "applicationframehost.exe", "taskmgr.exe", "zuvo.exe", "jarvis.exe"}
_BROWSER_SUFFIX = re.compile(r"\s+[-–—]\s+(google chrome|microsoft edge|mozilla firefox|brave|opera)\s*$", re.I)
_NOISE = re.compile(r"\(\d+\)|\[\d+\]|\b\d{1,2}:\d{2}\b|\d+|[•●*]", re.U)
_SITE_SUFFIX = re.compile(r"\s+[-–—|]\s+[^-–—|]{1,30}$")


def window_key(app: str, title: str) -> str:
    """One name for 'the same window' across visits: unread counts, clocks and numbers dropped, the browser's own
    name dropped, Chrome pages keyed by the page's title. '' when the window should be ignored."""
    a = (app or "").lower()
    if not a or a in _SKIP_APPS or title == "(private)":
        return ""
    t = _BROWSER_SUFFIX.sub("", title or "")
    t = _NOISE.sub(" ", t)
    t = " ".join(t.split()).strip(" -–—|").lower()
    if not t:
        return ""
    return f"{a}|{t[:60]}"


_COUNTS = re.compile(r"\(\d+\)|\[\d+\]")
_EMAIL = re.compile(r"\S+@\S+")
NAMES: dict[str, str] = {}  # window key -> its latest real title, for labels people recognise


def label(key: str) -> str:
    """'chrome.exe|inbox - me@x.com - gmail' -> "Gmail ('Inbox')": plain words for a person, no email addresses."""
    from .activity import friendly

    app, _, title = key.partition("|")
    raw = _BROWSER_SUFFIX.sub("", NAMES.get(key, title))
    raw = " ".join(_EMAIL.sub(" ", _COUNTS.sub(" ", raw)).split())
    words = [w.strip(" -–—|") for w in re.split(r"\s+[-–—|]\s+", raw)]
    words = [w for w in words if w]
    site = words[-1].title() if len(words) > 1 else ""
    page = words[0] if words else raw
    name = site if app in ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe") and site else friendly(app)
    return f"{name} ('{page[:40]}')" if page and page.lower() != name.lower() else name


def _visits(rows: list[tuple]) -> list[tuple[float, float, str]]:
    """(start, end, key) for each visit to a window, short pass-throughs dropped and repeats merged."""
    out: list[tuple[float, float, str]] = []
    for start, end, app, title in rows:
        k = window_key(app, title)
        if not k or end - start < MIN_SPAN_S:
            continue
        NAMES[k] = title
        if out and out[-1][2] == k:
            out[-1] = (out[-1][0], end, k)
        else:
            out.append((start, end, k))
    return out


def _idea_id(kind: str, keys: tuple[str, ...]) -> str:
    parts = sorted(keys) if kind == "pingpong" else list(keys)
    return hashlib.sha1(json.dumps([kind, *parts]).encode()).hexdigest()[:12]


def back_and_forth(visits: list[tuple[float, float, str]]) -> list[dict]:
    """Bursts of switching between the same two windows."""
    best: dict[tuple[str, str], dict] = {}
    i = 0
    while i < len(visits) - 2:
        a, b = visits[i][2], visits[i + 1][2]
        j = i + 1
        while j + 1 < len(visits) and visits[j + 1][2] == (a if (j - i) % 2 else b) and \
                visits[j + 1][1] - visits[i][0] <= PINGPONG_WINDOW_S:
            j += 1
        switches = j - i
        if switches >= PINGPONG_MIN_SWITCHES:
            pair = tuple(sorted((a, b)))
            minutes = max(1, round((visits[j][1] - visits[i][0]) / 60))
            cur = best.get(pair)
            entry = {"switches": switches, "minutes": minutes, "when": visits[i][0]}
            if cur is None:
                best[pair] = {**entry, "times": 1}
            else:
                cur["times"] += 1
                if switches > cur["switches"]:
                    cur.update(entry)
            i = j
        else:
            i += 1
    ideas = []
    for (a, b), e in best.items():
        la, lb = label(a), label(b)
        day = time.strftime("%A", time.localtime(e["when"]))
        more = f", and {e['times'] - 1} more time{'s' if e['times'] > 2 else ''} like that" if e["times"] > 1 else ""
        ideas.append({
            "id": _idea_id("pingpong", (a, b)), "kind": "pingpong", "score": e["switches"] * e["times"],
            "title": f"Copying between {la} and {lb}?",
            "detail": (f"On {day} you went back and forth between {la} and {lb} {e['switches']} times in "
                       f"{e['minutes']} minutes{more}. That looks like moving information by hand."),
            "ask": (f"I keep moving information by hand between {la} and {lb}. Take that job over: ask me what goes "
                    "where (or say 'show me once'), then do it for me."),
        })
    return ideas


def routines(visits: list[tuple[float, float, str]]) -> list[dict]:
    """The same ROUTINE_LEN windows in the same order on several different days."""
    seen: dict[tuple[str, ...], dict[str, float]] = defaultdict(dict)
    for n in range(len(visits) - ROUTINE_LEN + 1):
        seq = tuple(v[2] for v in visits[n : n + ROUTINE_LEN])
        if len(set(seq)) < ROUTINE_LEN or visits[n + ROUTINE_LEN - 1][1] - visits[n][0] > 30 * 60:
            continue
        day = time.strftime("%Y-%m-%d", time.localtime(visits[n][0]))
        seen[seq].setdefault(day, visits[n][0])
    ideas = []
    for seq, days in seen.items():
        if len(days) < ROUTINE_MIN_DAYS:
            continue
        hours = Counter(time.strftime("%H", time.localtime(t)) for t in days.values())
        hour, n_at = hours.most_common(1)[0]
        when = f" around {int(hour)}:00" if n_at >= ROUTINE_MIN_DAYS else ""
        names = [label(k) for k in seq]
        ideas.append({
            "id": _idea_id("routine", seq), "kind": "routine", "score": len(days) * 3,
            "title": "The same routine on " + f"{len(days)} days",
            "detail": f"On {len(days)} different days{when} you opened " + ", then ".join(names) + ".",
            "ask": ("I often open " + ", then ".join(names) + f"{when}. Set that up so you do it for me "
                    "(a routine if it fits a time, or a skill I can say by name). Ask me anything you need first."),
        })
    return ideas


def find(rows: list[tuple], dismissed: set[str] | None = None) -> list[dict]:
    """All ideas from activity rows (start, end, app, title), best first, without the dismissed ones."""
    visits = _visits(sorted(rows))
    ideas = back_and_forth(visits) + routines(visits)
    ideas = [i for i in ideas if i["id"] not in (dismissed or set())]
    ideas.sort(key=lambda i: -i["score"])
    return ideas


# ------------------------------------------------------------------ store and loop

_KV_DISMISSED = "automine_dismissed"
_KV_OFFERED = "automine_offered"


def _kv_json(key: str, default):
    from . import memory

    try:
        return json.loads(memory.kv_get(key, "") or "null") or default
    except ValueError:
        return default


def dismissed() -> set[str]:
    return set(_kv_json(_KV_DISMISSED, []))


def dismiss(idea_id: str) -> None:
    from . import memory

    ids = sorted(dismissed() | {str(idea_id)[:20]})[-500:]
    memory.kv_set(_KV_DISMISSED, json.dumps(ids))


def current(days: int = LOOKBACK_DAYS) -> list[dict]:
    """Ideas from the last `days` of the activity timeline (none when the timeline is switched off)."""
    from . import activity

    if not activity.enabled():
        return []
    now = time.time()
    return find(activity._rows(now - days * 86400, now), dismissed())


def next_offer(now: float | None = None) -> dict | None:
    """The best idea not offered before, at most one a day. Marks it offered."""
    from . import memory

    now = now or time.time()
    offered = _kv_json(_KV_OFFERED, {})
    if now - max(offered.values(), default=0) < OFFER_EVERY_S:
        return None
    for idea in current():
        if idea["id"] not in offered:
            offered[idea["id"]] = now
            memory.kv_set(_KV_OFFERED, json.dumps(dict(list(offered.items())[-500:])))
            return idea
    return None


async def run(broadcast: Callable[[dict], Awaitable[None]], someone_there: Callable[[], bool]) -> None:
    """Every half hour: if a HUD is open and a new idea is ready, offer it in the chat."""
    import asyncio

    await asyncio.sleep(10 * 60)  # never in the first minutes after a start
    while True:
        try:
            if someone_there():
                idea = await asyncio.to_thread(next_offer)
                if idea is not None:
                    await broadcast({"type": "automation_idea", "idea": idea})
        except Exception:
            logger.debug("automation finder failed", exc_info=True)
        await asyncio.sleep(CHECK_EVERY_S)
