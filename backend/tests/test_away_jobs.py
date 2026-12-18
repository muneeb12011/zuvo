"""Screen jobs while you're away (away.py + JobManager._away_loop)."""

from __future__ import annotations

import asyncio
import time

import pytest

from app import away, background, config, db, jobs, memory, tools
from app.providers import AssistantTurn, ToolCall
from app.tools.automation import start_background_job


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "m.db")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "a.db")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIRM_LEVEL", "normal")
    monkeypatch.setattr(jobs, "AWAY_TICK", 0.01)
    monkeypatch.delenv("JARVIS_AWAY_MIN", raising=False)
    tools.load_all()


class Brain:
    def __init__(self):
        self.turns = [AssistantTurn("Checking.", [ToolCall("c1", "get_datetime", {})], provider="t"),
                      AssistantTurn("Done.", provider="t")]
        self.current = type("P", (), {"supports_vision": True})()

    def complete(self, system, messages, specs):
        return self.turns.pop(0)

    def status(self):
        return []


def test_state_reads_lock_idle_and_zuvos_own_input(monkeypatch):
    monkeypatch.setattr(background, "_borrow", {"pos": None, "at": 0.0, "ours": None})
    assert away.state(idle_fn=lambda: 999, locked_fn=lambda: True) == "locked"
    assert away.state(idle_fn=lambda: 400, locked_fn=lambda: False) == "away"
    assert away.state(idle_fn=lambda: 0.5, locked_fn=lambda: False) == "here"
    assert away.state(idle_fn=lambda: 60, locked_fn=lambda: False) == "between"
    # Zuvo clicked 0.5 s ago and the cursor is where it left it: that input wasn't you
    monkeypatch.setattr(background, "_borrow", {"pos": None, "at": time.monotonic() - 0.5, "ours": None})
    assert away.state(idle_fn=lambda: 0.5, locked_fn=lambda: False) == "away"
    monkeypatch.setenv("JARVIS_AWAY_MIN", "10")
    assert away.away_seconds() == 600


def test_tool_queues_a_screen_job():
    r = start_background_job("Fill the 20 forms in the HR portal", "HR forms", when_away=True)
    assert r.ok and r.ui["away"] is True and "pauses the moment you touch" in r.text
    n = start_background_job("x", "y", tonight=True, when_away=True)
    assert n.ui["away"] is True and "unlocked" in n.text


def test_a_screen_job_waits_runs_while_away_and_pauses_when_you_return(monkeypatch):
    where = {"st": "here"}
    monkeypatch.setattr(away, "state", lambda: where["st"])

    async def go():
        sent = []

        async def broadcast(e):
            sent.append(e)

        mgr = jobs.JobManager(broadcast, Brain())
        job = await mgr.start("check the time", "Time", away=True)
        assert job.title.startswith(away.PREFIX) and job.away and job.agent.allow_gui
        await asyncio.sleep(0.1)
        held = (job.steps, job.away_hold, job.away_state)
        assert await mgr.resume(job.id) is False or not job.gate.is_set()  # resume can't override "you're here"
        where["st"] = "away"
        await asyncio.wait_for(job.runner, 5)
        return held, job

    held, job = asyncio.run(go())
    assert held == (0, True, "here")
    assert job.status == "done" and job.steps == 1
    notes = [a["text"] for a in job.activity]
    assert any("you're using the PC" in t for t in notes) and any("stepped away" in t for t in notes)
