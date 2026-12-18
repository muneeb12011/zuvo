"""screen_border.py: the border follows the screen lease, hides only after a short free gap, and Esc stops once."""

from __future__ import annotations

import time

from app import screen_border, screen_lease


class FakeBorder(screen_border.Border):
    def __init__(self, on_escape, monkeypatch=None):
        import threading

        self.posted: list[int] = []
        self.on_escape, self.shown, self.ok, self._tid = on_escape, False, True, 1  # no real Win32 thread, even on Windows
        self._hide_timer, self._lock, self._last_escape = None, threading.Lock(), 0.0

    def _post(self, msg: int) -> None:
        self.posted.append(msg)


def test_border_follows_the_lease_without_flicker(monkeypatch):
    monkeypatch.setattr(screen_border, "HIDE_AFTER", 0.05)
    lease = screen_lease.ScreenLease()
    b = screen_border.follow(lease, lambda: None, factory=FakeBorder)
    lease._watchers[-1]({"holder": "Zuvo"})
    assert b.posted == [screen_border._WM_APP_SHOW]
    lease._watchers[-1]({"holder": ""})
    lease._watchers[-1]({"holder": "Zuvo"})  # taken again within the gap: no hide in between
    time.sleep(0.12)
    assert screen_border._WM_APP_HIDE not in b.posted
    lease._watchers[-1]({"holder": ""})
    time.sleep(0.12)
    assert b.posted[-1] == screen_border._WM_APP_HIDE
    screen_border.close()
    assert screen_border.BORDER is None


def test_holding_esc_stops_once():
    stops = []
    b = FakeBorder(lambda: stops.append(1))
    b._escape()
    b._escape()  # key repeat while held
    assert stops == [1]


def test_off_windows_there_is_no_border(monkeypatch):
    monkeypatch.setattr(screen_border.sys, "platform", "linux")
    assert screen_border.follow(screen_lease.ScreenLease(), lambda: None) is None
