"""
Screen jobs while you're away: background jobs that need the mouse and keyboard ("when_away"), run only while you
are away from the PC, and pause the moment you come back.

  away    = the PC is unlocked and you haven't touched the mouse or keyboard for AWAY_MIN minutes (5 by default,
            JARVIS_AWAY_MIN). Windows counts Zuvo's own clicks as input too; background.after_input notes when and
            where Zuvo last clicked, so input that was Zuvo's (same moment, cursor still where Zuvo left it) is not
            counted as you.
  here    = you used the mouse or keyboard in the last few seconds: running away-jobs pause at their next step.
  locked  = the PC is locked (or on the sign-in screen): Windows doesn't let any program click there, so the jobs
            wait. A screen-off or screensaver PC that isn't locked is fine.

Jobs keep every approval rule; the main conversation always gets the screen first (screen_lease). jobs.py runs the
loop (JobManager._away_loop) and holds each away-job's gate; this module only answers "where is the person?".
"""

from __future__ import annotations

import os

from .platform_utils import IS_WINDOWS

PREFIX = "When you're away: "
BACK_S = 3.0  # input in the last 3 s that wasn't Zuvo's = you're here


def away_seconds() -> float:
    try:
        return max(30.0, float(os.environ.get("JARVIS_AWAY_MIN", "5")) * 60)
    except ValueError:
        return 300.0


def locked() -> bool:
    """The PC is locked or on the sign-in screen (the input desktop can't be switched to)."""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes

        u = ctypes.windll.user32
        h = u.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
        if not h:
            return True
        try:
            return not u.SwitchDesktop(h)
        finally:
            u.CloseDesktop(h)
    except Exception:
        return False


def _quiet(seconds: float, idle_fn=None) -> bool:
    from . import background

    return background._user_idle(seconds, idle_fn or background._idle)


def state(idle_fn=None, locked_fn=None) -> str:
    """'locked', 'away' or 'here' (or 'between': quiet, but not long enough yet)."""
    if (locked_fn or locked)():
        return "locked"
    if _quiet(away_seconds(), idle_fn):
        return "away"
    if not _quiet(BACK_S, idle_fn):
        return "here"
    return "between"


def describe(st: str) -> str:
    mins = round(away_seconds() / 60)
    return {
        "locked": "The PC is locked, so screen work waits. Leave it unlocked (screen off is fine) for screen jobs.",
        "here": f"Paused: you're using the PC. It carries on after {mins} min without the mouse or keyboard.",
        "between": f"Waiting for you to step away ({mins} min without the mouse or keyboard).",
        "away": "You stepped away: working on the screen now.",
    }[st]

