"""Clicks that survive a window being minimised, maximised or resized after the screenshot."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import grounding, uia, winapi, window_fix
from app.tools import screen


def win(rect=(100, 100, 900, 700), minimized=False):
    return SimpleNamespace(hwnd=7, pid=70, title="Sheet1 - Excel", rect=rect, minimized=minimized, name="excel.exe")


def el(i, name, rect, kind="Button", aid=""):
    return uia.Element(i, name, kind, rect, aid)


T = grounding.Target(7, 70, "Sheet1 - Excel", (100, 100, 900, 700), "excel.exe")


def test_minimised_window_is_restored_and_waited_for(monkeypatch):
    states = iter([win(rect=(-32000, -32000, -31840, -31972), minimized=True), win(minimized=True), win()])
    focused = []
    monkeypatch.setattr(winapi, "focus", lambda h: focused.append(h) or True)
    info = window_fix.restore(T, sleep=lambda s: None, now=lambda t: next(states, win()))
    assert focused == [7] and not window_fix.is_down(info)


def test_a_window_that_is_up_is_left_alone(monkeypatch):
    monkeypatch.setattr(winapi, "focus", lambda h: pytest.fail("focused a window that was fine"))
    assert window_fix.restore(T, sleep=lambda s: None, now=lambda t: win()).rect == T.rect


def test_relocate_by_automation_id_then_label():
    old = el(3, "Save", (200, 150, 260, 170), aid="SaveBtn")
    live = [el(1, "Save", (50, 50, 90, 70)), el(9, "Save", (700, 120, 760, 140), aid="SaveBtn")]
    assert window_fix.relocate(old, T.rect, (0, 0, 1920, 1040), live).id == 9
    old2 = el(3, "Insert", (200, 150, 260, 170))
    live2 = [el(5, "Insert", (300, 160, 360, 180)), el(6, "Home", (100, 160, 160, 180))]
    assert window_fix.relocate(old2, T.rect, (0, 0, 1920, 1040), live2).id == 5


def test_relocate_never_guesses_between_lookalikes():
    old = el(3, "Reply", (200, 300, 260, 320))
    live = [el(5, "Reply", (400, 600, 460, 620)), el(6, "Reply", (410, 640, 470, 660))]
    assert window_fix.relocate(old, T.rect, (0, 0, 1920, 1040), live) is None
    assert window_fix.relocate(el(4, "Go", (1, 1, 5, 5), kind="SeenText"), T.rect, (0, 0, 9, 9), [el(1, "Go", (1, 1, 5, 5), kind="SeenText")]) is None


def _frame(monkeypatch, now_rect, live):
    f = SimpleNamespace(target=T, scaled_size=(1280, 720), original_size=(1920, 1080), offset=(0, 0))
    monkeypatch.setitem(screen.STATE, "frame", f)
    monkeypatch.setattr(grounding, "_window_now", lambda t: win(rect=now_rect))
    monkeypatch.setattr(uia, "interactive_elements", lambda *a, **k: live)
    monkeypatch.setattr(screen, "hit_point", lambda m, view: (*m.center, ""))
    monkeypatch.setattr(grounding, "check_point", lambda x, y, t: "")
    monkeypatch.setattr(grounding, "physical_send", lambda x, y, kind: (int(x), int(y)))


def test_maximised_window_clicks_the_control_at_its_new_place(monkeypatch):
    _frame(monkeypatch, (0, 0, 1920, 1040), [el(8, "Insert", (330, 70, 390, 90), kind="TabItem")])
    x, y = screen._element_point(el(2, "Insert", (300, 120, 360, 140), kind="TabItem"))
    assert (x, y) == (360, 80)
    assert "found the control again" in screen.STATE.get("hit_note", "")


def test_unmappable_resize_refuses_with_a_fresh_screenshot(monkeypatch):
    _frame(monkeypatch, (0, 0, 1920, 1040), [])
    monkeypatch.setattr(screen, "_observe", lambda note="", **k: SimpleNamespace(text=note, ok=True, image_b64="img"))
    with pytest.raises(grounding.WindowChanged):
        screen._element_point(el(2, "Insert", (300, 120, 360, 140)))
    res = screen._refuse("Not clicked", grounding.WindowChanged("'Sheet1 - Excel' changed size."))
    assert res.ok is False and res.image_b64 == "img" and "new screenshot" in res.text
    plain = screen._refuse("Not clicked", grounding.OutOfBounds("off every screen"))
    assert plain.image_b64 is None and plain.text == "Not clicked: off every screen"


def test_moved_window_still_follows(monkeypatch):
    _frame(monkeypatch, (300, 200, 1100, 800), [])
    assert screen._element_point(el(2, "Insert", (300, 120, 360, 140))) == (530, 230)
