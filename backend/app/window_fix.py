"""Clicks that survive a window being minimised, maximised or resized after the screenshot.

Zuvo plans every click against a screenshot. When the window it is working on changes state in between (the
person minimised it, an app maximised itself, a dialog resized its parent), the old points are wrong. Before, the
click was refused and the model had to notice, take a screenshot and plan again, which on a free provider costs
a full round trip and sometimes ended in "can't click". Now Zuvo checks the window itself:

- minimised: it is restored and focused, and once it is back at the size of the screenshot the click goes ahead
  unchanged;
- moved: the point follows the window (grounding.resolve already did this);
- resized or maximised: a numbered control is found again in the live window, by its AutomationId or by its
  label and type (the nearest one to where it would be after the resize), and clicked at its new place;
- anything it can't map with certainty: no click, and a fresh screenshot goes back with the refusal, so the next
  step is planned on what is really on screen.
"""

from __future__ import annotations

import logging
import time

logger = logging.getLogger("jarvis.window_fix")

RESTORE_WAIT_S = 1.2  # a restore animation takes ~250 ms; slow PCs and Electron apps take longer


def _size(rect) -> tuple[int, int]:
    return int(rect[2]) - int(rect[0]), int(rect[3]) - int(rect[1])


def is_down(info) -> bool:
    """A minimised window, or one Windows parks off screen at -32000 when it is minimised."""
    if info is None:
        return False
    rect = tuple(info.rect)
    return bool(getattr(info, "minimized", False)) or rect == (0, 0, 0, 0) or (rect[0] <= -30000 and rect[1] <= -30000)


def restore(target, sleep=time.sleep, now=None):
    """Bring a minimised (or covered) target window back to the front. Returns its live WindowInfo, or None when
    it is gone. Never raises."""
    from . import grounding, winapi

    read = now or grounding._window_now
    info = read(target)
    if info is None:
        return None
    if not is_down(info):
        return info
    try:
        winapi.focus(target.hwnd)  # SW_RESTORE + SetForegroundWindow
    except Exception:
        logger.debug("restore failed", exc_info=True)
        return info
    waited = 0.0
    while waited < RESTORE_WAIT_S:
        sleep(0.1)
        waited += 0.1
        info = read(target)
        if info is None or not is_down(info):
            break
    sleep(0.15)  # the last frames of the animation still move the contents
    logger.info("restored minimised '%s' before acting on it", getattr(target, "title", ""))
    return read(target) or info


def _norm(s: str) -> str:
    return " ".join((s or "").lower().split())


def expected_center(el, r0, r1) -> tuple[float, float]:
    """Where a control would be after its window went from r0 to r1, if it scaled with the window."""
    w0, h0 = _size(r0)
    w1, h1 = _size(r1)
    cx, cy = el.center
    fx = (cx - r0[0]) / max(1, w0)
    fy = (cy - r0[1]) / max(1, h0)
    return r1[0] + fx * w1, r1[1] + fy * h1


def relocate(el, r0, r1, live: list):
    """The same control in the live window after a resize, or None when it can't be told apart with certainty.

    Matched by AutomationId first (stable across sizes), then by label and control type. Several candidates: the
    one nearest to where the control would be if it scaled with the window, but only when it is clearly nearer
    than the runner-up (a list of identical "Reply" buttons must not be guessed). Pixel-read targets (SeenText,
    SeenIcon) have no identity in the accessibility tree and are never relocated."""
    kind = getattr(el, "control_type", "") or ""
    if kind in ("SeenText", "SeenIcon"):
        return None
    aid = getattr(el, "aid", "") or ""
    name = _norm(getattr(el, "name", ""))
    pool = [e for e in live if aid and getattr(e, "aid", "") == aid and e.control_type == kind]
    if not pool and name:
        pool = [e for e in live if e.control_type == kind and _norm(e.name) == name]
    if not pool:
        return None
    if len(pool) == 1:
        return pool[0]
    ex, ey = expected_center(el, r0, r1)
    ranked = sorted(pool, key=lambda e: (e.center[0] - ex) ** 2 + (e.center[1] - ey) ** 2)
    d0 = ((ranked[0].center[0] - ex) ** 2 + (ranked[0].center[1] - ey) ** 2) ** 0.5
    d1 = ((ranked[1].center[0] - ex) ** 2 + (ranked[1].center[1] - ey) ** 2) ** 0.5
    return ranked[0] if d1 - d0 >= 24 and d0 <= max(80.0, 0.12 * _size(r1)[0]) else None
