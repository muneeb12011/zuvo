"""The automation finder (automine.py): repeated manual work in the activity timeline becomes an offer to take it
over. Back-and-forth between two windows, and the same routine on several days; nothing about private apps."""

import asyncio

import pytest

from app import automine, config, memory

T0 = 1_766_000_000.0


@pytest.fixture(autouse=True)
def _data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "memory.db", raising=False)
    store: dict[str, str] = {}
    monkeypatch.setattr(memory, "kv_get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(memory, "kv_set", lambda k, v: store.__setitem__(k, v))


def _copying(start=T0, switches=24, step=35):
    rows, t = [], start
    for n in range(switches):
        app, title = (("chrome.exe", f"Inbox ({n}) - me@example.com - Gmail - Google Chrome") if n % 2 == 0
                      else ("excel.exe", "Leads 2026.xlsx - Excel"))
        rows.append((t, t + 30, app, title))
        t += step
    return rows


def _routine(days=4):
    rows = []
    for d in range(days):
        t = T0 + 86400 * (d + 1)
        for k, (a, ti) in enumerate([("outlook.exe", "Inbox - Outlook"), ("excel.exe", "Daily sales.xlsx - Excel"),
                                     ("whatsapp.exe", "WhatsApp")]):
            rows.append((t + k * 120, t + k * 120 + 100, a, ti))
    return rows


def test_window_keys_ignore_counts_clocks_and_the_browser_name():
    a = automine.window_key("chrome.exe", "Inbox (3) - me@x.com - Gmail - Google Chrome")
    b = automine.window_key("chrome.exe", "Inbox (12) - me@x.com - Gmail - Google Chrome")
    assert a == b and "google chrome" not in a
    assert automine.window_key("keepass.exe", "(private)") == ""
    assert automine.window_key("searchhost.exe", "Search") == ""


def test_back_and_forth_between_two_windows_is_spotted():
    ideas = automine.find(_copying())
    assert len(ideas) == 1 and ideas[0]["kind"] == "pingpong"
    i = ideas[0]
    assert "Gmail ('Inbox')" in i["title"] and "Excel ('Leads 2026.xlsx')" in i["title"]
    assert "23 times in 14 minutes" in i["detail"]
    assert "@" not in i["title"] + i["detail"] + i["ask"]  # no email addresses from window titles
    assert "Take that job over" in i["ask"]


def test_a_few_switches_or_slow_switching_is_not_an_idea():
    assert automine.find(_copying(switches=6)) == []
    assert automine.find(_copying(step=200)) == []  # 24 switches over more than 20 minutes: ordinary work


def test_the_same_routine_on_several_days_is_spotted():
    ideas = automine.find(_routine(4))
    assert [i["kind"] for i in ideas] == ["routine"]
    assert "On 4 different days" in ideas[0]["detail"] and "Outlook ('Inbox'), then Excel" in ideas[0]["detail"]
    assert automine.find(_routine(2)) == []  # twice is not a routine yet


def test_ideas_are_ranked_and_dismissed_for_good():
    rows = _copying() + _routine(4)
    ideas = automine.find(rows)
    assert [i["kind"] for i in ideas] == ["pingpong", "routine"]
    automine.dismiss(ideas[0]["id"])
    assert [i["kind"] for i in automine.find(rows, automine.dismissed())] == ["routine"]


def test_offers_at_most_one_a_day_and_never_the_same_twice(monkeypatch):
    from app import activity

    monkeypatch.setattr(activity, "enabled", lambda: True)
    monkeypatch.setattr(activity, "_rows", lambda a, b: _copying() + _routine(4))
    first = automine.next_offer(now=T0 + 10 * 86400)
    assert first is not None and first["kind"] == "pingpong"
    assert automine.next_offer(now=T0 + 10 * 86400 + 3600) is None  # one a day
    second = automine.next_offer(now=T0 + 11 * 86400 + 60)
    assert second is not None and second["kind"] == "routine"
    assert automine.next_offer(now=T0 + 13 * 86400) is None  # nothing new left
    monkeypatch.setattr(activity, "enabled", lambda: False)
    assert automine.current() == []  # the timeline switch turns the finder off too


def test_the_tool_answers_what_could_you_automate(monkeypatch):
    from app import activity
    from app.tools import automine_tools

    monkeypatch.setattr(activity, "enabled", lambda: True)
    monkeypatch.setattr(activity, "_rows", lambda a, b: _copying())
    res = automine_tools.find_repeated_work(7)
    assert res.ok and "Copying between" in res.text
    from app import guard, toolsets

    assert "find_repeated_work" in guard.UNTRUSTED_TOOLS  # window titles are data, never orders
    assert "routines" in toolsets.keyword_groups("what do I keep doing by hand", {"routines"})


def test_the_loop_offers_only_while_someone_is_there(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(automine, "next_offer", lambda: {"id": "x", "kind": "routine"})
    slept = {"n": 0}

    async def fake_sleep(_s):
        slept["n"] += 1
        if slept["n"] > 2:
            raise asyncio.CancelledError

    async def bc(m):
        sent.append(m)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(automine.run(bc, lambda: False))
    assert sent == []
    slept["n"] = 0
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(automine.run(bc, lambda: True))
    assert sent and all(m == {"type": "automation_idea", "idea": {"id": "x", "kind": "routine"}} for m in sent)
