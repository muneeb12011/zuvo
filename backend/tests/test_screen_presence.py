"""The person always sees when Zuvo drives the screen: screen_lease tells its watchers whenever the mouse and
keyboard change hands, and main.py turns that into a "screen" message for every HUD (renderer.ts screenChanged)."""

import asyncio

from app import main
from app.screen_lease import ScreenLease


def test_watchers_hear_every_change_of_hands():
    async def go():
        lease = ScreenLease()
        seen: list[str] = []
        lease.watch(lambda s: seen.append(s["holder"]))
        await lease.acquire("you", "your request")
        await lease.acquire("you", "your request")  # re-entrant: no second message
        waiter = asyncio.create_task(lease.acquire("h", "helper 'Sheet'"))
        await asyncio.sleep(0)
        lease.release("you")  # handed straight to the helper
        await waiter
        lease.release("h")
        lease.release("h")  # idempotent: no extra message
        return seen

    assert asyncio.run(go()) == ["your request", "helper 'Sheet'", ""]


def test_a_broken_watcher_never_blocks_the_screen():
    async def go():
        lease = ScreenLease()
        good: list[str] = []

        def bad(_s):
            raise RuntimeError("boom")

        lease.watch(bad)
        lease.watch(lambda s: good.append(s["holder"]))
        await lease.acquire("you", "your request")
        lease.release("you")
        return lease.holder, good

    holder, good = asyncio.run(go())
    assert holder == "" and good == ["your request", ""]


def test_reset_tells_watchers_only_when_someone_held_it():
    lease = ScreenLease()
    seen: list[dict] = []
    lease.watch(seen.append)
    lease.reset()
    assert seen == []
    asyncio.run(lease.acquire("you", "your request"))
    lease.reset()
    assert [s["holder"] for s in seen] == ["your request", ""]


def test_main_broadcasts_screen_changes_to_every_hud(monkeypatch):
    sent: list[dict] = []

    async def fake_broadcast(payload):
        sent.append(payload)

    async def go():
        lease = ScreenLease()
        monkeypatch.setattr(main.screen_lease, "LEASE", lease)
        monkeypatch.setattr(main.hub, "broadcast", fake_broadcast)
        main._watch_screen(asyncio.get_running_loop())
        await lease.acquire("job", "a background job")
        lease.release("job")
        for _ in range(5):
            await asyncio.sleep(0)

    asyncio.run(go())
    assert [(m["type"], m["holder"]) for m in sent] == [("screen", "a background job"), ("screen", "")]


# ---------------------------------------------------------------- one action, then look: no clicks on a stale screen

from app import uia  # noqa: E402
from app.tools import screen  # noqa: E402


def _el(id_, name, ctype="Button", aid="", rect=(10, 10, 50, 30)):
    return uia.Element(id_, name, ctype, rect, aid)


def test_stale_target_only_refuses_a_clear_mismatch():
    was = _el(3, "Option A")
    assert screen.stale_target(was, None) == ""  # no UI Automation answer: can't tell, don't block
    assert screen.stale_target(was, _el(0, "Option A")) == ""
    assert screen.stale_target(was, _el(0, "option a ", "Text")) == ""  # the button's own text inside it
    assert screen.stale_target(was, _el(0, "")) == ""  # unnamed: can't tell
    assert screen.stale_target(_el(4, "SeenText x", "SeenText"), _el(0, "Other")) == ""  # pixel-only target
    why = screen.stale_target(was, _el(0, "Option C"))
    assert "screen changed" in why and "[3] 'Option A'" in why and "Option C" in why
    # The app's own AutomationId wins over the label (a renamed but identical control is the same control).
    assert screen.stale_target(_el(5, "Save", aid="btnSave"), _el(0, "Saved", aid="btnSave")) == ""
    assert screen.stale_target(_el(5, "Save", aid="btnSave"), _el(0, "Save", aid="btnNext")) != ""


def test_a_chained_click_after_the_page_changed_is_refused(monkeypatch):
    clicks: list = []
    monkeypatch.setattr(screen.background, "press", lambda *a, **k: "")
    monkeypatch.setattr(screen, "_element_point", lambda el, kind="click_element": el.center)
    monkeypatch.setattr(screen.actuator, "click", lambda x, y, **k: clicks.append((x, y)))
    monkeypatch.setattr(screen, "_observe", lambda note="", **k: screen.ToolResult(note))
    monkeypatch.setitem(screen.STATE, "elements", [_el(1, "Next"), _el(2, "Option A", rect=(10, 40, 50, 60))])
    under = {"now": _el(0, "Question 2 of 10", "Text")}
    monkeypatch.setattr(screen.uia, "element_at", lambda x, y: under["now"])

    monkeypatch.setitem(screen.STATE, "acted_since_look", False)
    assert screen.click_element(1).ok and len(clicks) == 1  # fresh screenshot: no extra check

    monkeypatch.setitem(screen.STATE, "acted_since_look", True)  # a chained action ran since the screenshot
    res = screen.click_element(2)
    assert not res.ok and "screen changed" in res.text and len(clicks) == 1

    under["now"] = _el(0, "Option A")
    assert screen.click_element(2).ok and len(clicks) == 2  # same control still there: click it


def test_deferred_actions_mark_the_screen_unseen(monkeypatch):
    monkeypatch.setitem(screen.STATE, "deferred", True)
    monkeypatch.setitem(screen.STATE, "acted_since_look", False)
    monkeypatch.setattr(screen.time, "sleep", lambda s: None)
    screen._observe("Clicked [1]")
    assert screen.STATE["acted_since_look"] is True


# ---------------------------------------------------------------- smaller prompts: only the newest control list


def test_only_the_newest_screen_keeps_its_numbered_controls():
    from app.agent import Agent

    async def nop(_m):
        return None

    agent = Agent(nop, persist=False)
    listing = "\n".join(f"[{n}] Button 'Option {n}' at ({n * 10},{n * 5})" for n in range(1, 61))
    agent.history = [{"role": "user", "text": "do the quiz"}]
    for step in range(10):
        agent.history += [
            {"role": "assistant", "text": "", "tool_calls": [{"id": f"c{step}", "name": "click_element", "args": {"id": 1}}]},
            {"role": "tool", "tool_call_id": f"c{step}", "name": "click_element",
             "content": f"Clicked [1] Button 'Next' (step {step}).\nScreen 1280x720 pixels.\n{listing}"},
        ]
    before = sum(len(str(m.get("content", m.get("text", "")))) for m in agent.history)
    sent = agent._prepared_history()
    after = sum(len(str(m.get("content", m.get("text", "")))) for m in sent)
    tools = [m for m in sent if m["role"] == "tool"]
    assert tools[-1]["content"].count("\n[") == 60  # the newest screen is whole
    for m in tools[:-1]:
        assert "[2] Button" not in m["content"] and "Clicked [1] Button 'Next'" in m["content"]
        assert "numbered controls of this older screen removed" in m["content"]
    assert after < before * 0.2  # about 80% less text resent on the last step of a 10-step screen task
    assert agent.history[2]["content"].count("\n[") == 60  # only what is sent changes; the record keeps everything
