"""Screen tasks are learned by themselves: the same route finished twice becomes a skill (procedures.auto_learn_ready,
skills.auto_learn_last, Agent._auto_learn), so the third time replays in seconds instead of costing the same again."""

import asyncio

import pytest

from app import config, procedures, skills


@pytest.fixture(autouse=True)
def _stores(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "DB_PATH", tmp_path / "skills.db")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def _click(name):
    return {"kind": "click", "app": "chrome.exe", "name": name, "control_type": "Button"}


TASK = {"goal": "submit the timesheet in the portal", "steps": [
    {"kind": "open", "target": "https://portal.example.com"}, _click("Timesheet"),
    {"kind": "type", "text": "40"}, _click("Submit")]}


class _Brain:
    def __init__(self, reply='{"name": "submit timesheet", "description": "Submits the weekly timesheet.", "params": []}'):
        self.reply = reply

    def complete(self, *_a, **_k):
        return type("T", (), {"text": self.reply})()


def _route(goal, finished=True):
    acts = [("open_url", {"url": "https://portal.example.com"}, True, ""), ("click_element", {"id": 3}, True, ""),
            ("type_text", {"text": "40"}, True, ""), ("click_element", {"id": 9}, True, "")]
    return procedures.record(goal, acts, finished, 4)


def test_twice_the_same_way_is_ready_once_is_not():
    first = _route("submit the timesheet in the portal")
    assert not procedures.auto_learn_ready(first)
    second = _route("submit my timesheet in the portal")
    assert procedures.auto_learn_ready(second)
    procedures.mark_learned(second["id"], "submit timesheet")
    third = _route("submit the timesheet in the portal")
    assert not procedures.auto_learn_ready(third) and not procedures.skill_offer(third)  # learned: no more offers


def test_an_unfinished_route_is_never_learned():
    _route("submit the timesheet in the portal", finished=False)
    assert not procedures.auto_learn_ready(_route("submit the timesheet in the portal", finished=False))


def test_auto_learn_saves_a_screen_task_as_a_skill():
    skill = skills.auto_learn_last(_Brain(), TASK)
    assert skill is not None and skill.name == "submit timesheet" and skill.source == "auto"
    assert skills.find("submit timesheet").steps == TASK["steps"]
    assert skills.auto_learn_last(_Brain(), TASK) is None  # the same steps again: nothing new


def test_auto_learn_never_overwrites_your_own_skill():
    mine = skills.save("submit timesheet", [_click("Mine"), _click("Also mine")], "my own", source="demo")
    assert skills.auto_learn_last(_Brain(), TASK) is None
    assert skills.find("submit timesheet").steps == mine.steps


def test_auto_learn_skips_tool_only_tasks_and_passwords():
    tool_only = {"goal": "open the report", "steps": [{"kind": "tool", "tool": "open_path", "args": {"path": "r.xlsx"}},
                                                      _click("OK")]}
    assert skills.auto_learn_last(_Brain(), tool_only) is None  # one screen step: compiler.py's job, not a skill
    secret = {"goal": "log in to the portal", "steps": [_click("Login"), {"kind": "secret"}, _click("Go")]}
    assert skills.auto_learn_last(_Brain(), secret) is None


def test_the_agent_learns_in_the_background_and_says_so():
    from app.agent import Agent

    seen: list[dict] = []
    hooked: list[bool] = []

    async def emit(m):
        seen.append(m)

    async def go():
        agent = Agent(emit, persist=False)
        agent.brain = _Brain()

        async def hook(_ui):
            hooked.append(True)

        agent.hooks["skills_changed"] = hook
        rec = _route("submit the timesheet in the portal")
        agent._auto_learn(rec, TASK, 48.2)
        for _ in range(50):
            await asyncio.sleep(0.02)
            if hooked:
                break

    asyncio.run(go())
    notes = [m for m in seen if m.get("skill_learned")]
    assert notes and "Learned 'submit timesheet'" in notes[0]["text"] and "48 s" in notes[0]["text"]
    assert hooked == [True]
    assert any(p.get("learned") == "submit timesheet" for p in procedures._load())
