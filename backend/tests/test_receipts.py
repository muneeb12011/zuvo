"""Receipts (receipts.py): every request that did something ends with a card of what was done, checked or not,
undoable in one go, with the screen before and after. Lookups get none."""

import asyncio
import base64
import io

import pytest
from PIL import Image

from app import config, receipts


@pytest.fixture(autouse=True)
def _data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def _png(w=1600, h=900) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (30, 60, 90)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


STEPS = [
    {"tool": "screenshot", "label": "screenshot", "ok": True, "mutates": False, "screen": True, "undo_id": None},
    {"tool": "rename_path", "label": "rename path: path=a.pdf", "ok": True, "mutates": True, "screen": False, "undo_id": 7},
    {"tool": "click_element", "label": "click element", "ok": False, "mutates": True, "screen": True, "undo_id": None},
    {"tool": "move_path", "label": "move path: path=b.pdf", "ok": True, "mutates": True, "screen": False, "undo_id": 9},
]


def test_a_lookup_gets_no_receipt():
    only_reads = [{"tool": "weather", "label": "weather", "ok": True, "mutates": False, "screen": False}]
    assert receipts.build(1, "what's the weather", "completed", 1.0, only_reads) is None


def test_a_receipt_says_what_was_done_checked_and_undoable():
    r = receipts.build(5, "rename the invoices", "completed", 12.44, STEPS,
                       {"verdict": "done", "reason": "Both files have the new names."}, _png(), _png(), 3, 4200)
    assert r["changed"] == 2 and r["failed"] == 1 and r["undo_ids"] == [7, 9]
    assert r["check"] == {"state": "checked", "reason": "Both files have the new names."}
    assert r["seconds"] == 12.4 and r["model_calls"] == 3
    shot = Image.open(io.BytesIO(base64.b64decode(r["before"])))
    assert max(shot.size) == receipts.THUMB_EDGE and shot.format == "JPEG"  # small, not the full screenshot
    pub = receipts.public(r)
    assert pub["can_undo"] and "undo_ids" not in pub and pub["before"]
    assert "before" not in receipts.public(r, images=False)


def test_checker_states_and_no_screen_means_no_pictures():
    files_only = [s for s in STEPS if not s["screen"]]
    r = receipts.build(1, "g", "completed", 1, files_only, None, _png(), _png())
    assert r["check"]["state"] == "not_checked" and r["before"] == "" and r["after"] == ""
    assert receipts.build(1, "g", "completed", 1, STEPS, {"verdict": "not_done", "reason": "x"})["check"]["state"] == "failed"
    assert receipts.build(1, "g", "completed", 1, STEPS, {"verdict": "unsure"})["check"]["state"] == "unsure"


def test_saved_listed_shared_and_pruned(monkeypatch):
    monkeypatch.setattr(receipts, "KEEP", 3)
    ids = []
    for n in range(5):
        r = receipts.build(n, f"task {n}", "completed", 2, STEPS)
        receipts.save(r)
        ids.append(r["id"])
    listed = receipts.recent()
    assert len(listed) == 3 and all("before" not in x for x in listed)
    assert receipts.get(ids[0]) is None and receipts.get(ids[-1])["goal"] == "task 4"
    assert receipts.get("../../etc") is None  # ids are plain hex, never a path
    text = receipts.share_text(receipts.get(ids[-1]))
    assert text.startswith("Zuvo: task 4") and "+ rename path: path=a.pdf" in text and "x click element" in text


def test_undo_all_goes_newest_first_once(monkeypatch):
    from app import undo

    order: list[int] = []
    monkeypatch.setattr(undo, "undo_entry", lambda i: order.append(i) or f"undid {i}")
    r = receipts.build(1, "g", "completed", 1, STEPS)
    receipts.save(r)
    assert receipts.undo_all(r["id"]) == ["undid 9", "undid 7"] and order == [9, 7]
    assert receipts.undo_all(r["id"]) == ["Already undone."] and order == [9, 7]
    assert receipts.public(receipts.get(r["id"]))["can_undo"] is False


def test_the_agent_sends_a_receipt_after_a_task_that_changed_something(monkeypatch):
    from app.agent import Agent
    from app.providers import ToolCall
    from app.tools import ToolResult

    seen: list[dict] = []

    async def emit(m):
        seen.append(m)

    async def go():
        agent = Agent(emit, persist=True)
        agent.allow_gui = False
        agent._receipt_steps, agent._before_shot, agent._last_shot, agent._last_verdict = [], None, None, None
        agent._started_at = 0
        tool = type("T", (), {"mutates": True, "ui_thread": False})()
        agent._note_receipt_step(ToolCall("c1", "rename_path", {"path": "a.pdf"}), tool, ToolResult("ok"), 7)
        agent._last_verdict = {"verdict": "done", "reason": "renamed"}
        await agent._send_receipt(1, "rename a.pdf", "completed")

    asyncio.run(go())
    sent = [m for m in seen if m.get("type") == "receipt"]
    assert sent and sent[0]["receipt"]["goal"] == "rename a.pdf" and sent[0]["receipt"]["can_undo"]
    assert sent[0]["receipt"]["steps"][0]["label"] == "rename path: path=a.pdf"
    assert receipts.recent()[0]["id"] == sent[0]["receipt"]["id"]
