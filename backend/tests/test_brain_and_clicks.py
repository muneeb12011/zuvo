"""Fixes from the PC's own traces (2026-12-15, ZUVO-WORKPLAN.md):

1. An invalid Groq key was tried first on every request after every restart: a rejected key is now remembered (by
   fingerprint) until it changes, skipped by the agent and Talk mode, and the HUD is told once.
2. 144 of 165 model calls ran on flash-lite: the "last good" model stuck forever, so hard steps never went back to a
   full model. Full models now come first for normal and hard steps; fast steps don't change the sticky model.
3. On the quiz, a refused click left the task half done and the next answer said "done". An answer with undone
   screen steps is now sent back to finish (twice at most), unless it says what couldn't be done.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app import agent as agent_mod
from app import config, db, experience, memory, providers, talk, worldstate
from app.providers import AssistantTurn, ToolCall


@pytest.fixture(autouse=True)
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "m.db")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "a.db")
    monkeypatch.setattr(experience, "FILE", tmp_path / "experience.json")
    monkeypatch.setattr(config, "CONFIRM_LEVEL", "normal")
    monkeypatch.setattr(providers, "_key_alert", [None])
    monkeypatch.setattr(providers, "_light_alerted", [0.0])
    worldstate.clear()
    monkeypatch.setattr(worldstate, "WINDOWS", lambda: [])
    yield
    worldstate.clear()


# ------------------------------------------------------------------ 1. a rejected key


class KeyProvider:
    configured = True
    supports_vision = True

    def __init__(self, name, key, answer=None, status=None):
        self.name, self.label, self.api_key, self.model = name, name.capitalize(), key, "m"
        self.answer, self.status, self.calls = answer, status, 0

    def complete(self, system, messages, tools):
        self.calls += 1
        if self.status == 401:
            raise providers.ProviderKeyRejected(f"{self.label} rejected the API key: Invalid API Key")
        return AssistantTurn(self.answer or "ok", provider=self.name)


def _brain(*ps):
    b = providers.Brain.__new__(providers.Brain)
    b.providers, b._benched_until, b.last_provider, b._follows_settings = list(ps), {}, "", False
    return b


def test_a_rejected_key_is_skipped_after_a_restart_until_it_changes():
    alerts = []
    providers.set_key_alert(lambda label, text: alerts.append((label, text)))
    groq, gemini = KeyProvider("groq", "gsk_bad", status=401), KeyProvider("gemini", "AIza", answer="hi")
    assert _brain(groq, gemini).complete("s", [], []).text == "hi" and groq.calls == 1
    assert len(alerts) == 1 and "Settings > Brain" in alerts[0][1]

    restarted = _brain(groq, gemini)  # a new Brain: the old in-memory bench is gone, the rejection is not
    restarted.complete("s", [], [])
    restarted.complete("s", [], [])
    assert groq.calls == 1 and len(alerts) == 1  # never tried again, and told only once
    assert restarted.status()[0]["key_rejected"] is True

    groq.api_key, groq.status, groq.answer = "gsk_new", None, "fixed"  # a new key in Settings
    assert _brain(groq, gemini).complete("s", [], []).text == "fixed"


def test_the_key_itself_is_never_stored():
    providers.mark_key_rejected(KeyProvider("groq", "gsk_secret_value"))
    assert "gsk_secret_value" not in (memory.kv_get("dead_keys", "") or "")


def test_talk_mode_puts_a_rejected_key_last():
    groq, gemini = KeyProvider("groq", "gsk_bad"), KeyProvider("gemini", "AIza")
    providers.mark_key_rejected(groq)
    order = [p.name for p in talk.candidates(SimpleNamespace(providers=[groq, gemini]))]
    assert order == ["gemini", "groq"]


def test_talk_mode_records_a_rejected_key_itself():
    groq = KeyProvider("groq", "gsk_bad")
    resp = SimpleNamespace(ok=False, status_code=401, text='{"error":{"code":"invalid_api_key"}}')
    with pytest.raises(RuntimeError):
        talk._check(resp, "Groq", groq)
    assert providers.key_rejected(groq)


def test_a_403_is_not_taken_for_a_bad_key():
    gemini = KeyProvider("gemini", "AIza")
    resp = SimpleNamespace(ok=False, status_code=403, text="region not supported")
    with pytest.raises(RuntimeError):
        talk._check(resp, "Gemini", gemini)
    assert not providers.key_rejected(gemini)


# ------------------------------------------------------------------ 2. full models for real work


def _gemini(order, good):
    g = providers.GeminiProvider()
    g._candidates = list(order)
    g._bench_loaded = True
    g._good = good
    return g


ORDER = ["gemini-2.5-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview"]


def test_a_sticky_light_model_no_longer_comes_first_for_real_work():
    g = _gemini(ORDER, good="gemini-3.1-flash-lite-preview")  # what the PC had saved
    assert g._usable()[0] == "gemini-2.5-flash"
    assert set(g._usable()[2:]) == {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview"}


def test_a_sticky_full_model_still_comes_first():
    assert _gemini(ORDER, good="gemini-3.6-flash")._usable()[0] == "gemini-3.6-flash"


def test_light_models_still_answer_when_every_full_one_is_out_of_quota():
    g = _gemini(ORDER, good=None)
    g._benched = {"gemini-2.5-flash": 9e12, "gemini-3.6-flash": 9e12}
    assert g._usable()[0] in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview")


def test_fast_steps_may_start_light_and_never_change_the_sticky_model(monkeypatch):
    g = _gemini(ORDER, good="gemini-3.1-flash-lite-preview")
    token = providers.MODEL_PICK.set({"tier": "fast", "models": {"gemini": "gemini-3.1-flash-lite-preview"}})
    try:
        assert g._usable()[0] == "gemini-3.1-flash-lite-preview"  # a routine step may use the light one it picked
        assert providers._fast_call()
    finally:
        providers.MODEL_PICK.reset(token)
    assert not providers._fast_call()


def test_a_routine_step_whose_fast_model_isnt_available_uses_a_full_one():
    """PC, 2026-12-16: "gemini can't use gemini-2.5-flash-lite", and every routine step then ran on the last light model."""
    g = _gemini(ORDER, good="gemini-3.1-flash-lite-preview")
    token = providers.MODEL_PICK.set({"tier": "fast", "models": {}})
    try:
        assert g._usable()[0] == "gemini-2.5-flash"
    finally:
        providers.MODEL_PICK.reset(token)


def test_a_hard_step_on_a_light_model_tells_the_user_once():
    alerts = []
    providers.set_key_alert(lambda label, text: alerts.append(text))
    providers._light_only_alert()
    providers._light_only_alert()
    assert len(alerts) == 1 and "lighter model" in alerts[0]


@pytest.mark.parametrize("model,light", [("gemini-3.1-flash-lite-preview", True), ("gemini-2.5-flash-lite", True),
                                         ("gemini-2.5-flash", False), ("gemini-3.6-flash", False),
                                         ("claude-haiku-4-5", True), ("openai/gpt-oss-120b", False)])
def test_which_models_are_light(model, light):
    assert providers._is_light(model) is light


# ------------------------------------------------------------------ 3. an answer with undone screen steps


class Brain:
    def __init__(self, turns):
        self.turns, self.seen = list(turns), []
        self.current = SimpleNamespace(supports_vision=True)
        self.providers = []

    def complete(self, system, messages, tools):
        self.seen.append([dict(m) for m in messages])
        return self.turns.pop(0)

    def status(self):
        return []


def _run(turns, monkeypatch, fail_ids=()):
    from app.tools import REGISTRY, Tool, ToolResult, load_all

    load_all()  # the real tools register on import; the fake click below must replace them, not be replaced

    clicked = []

    def fake_click(id: int, button: str = "left", double: bool = False):  # noqa: A002
        clicked.append(id)
        if id in fail_ids:
            return ToolResult("Not clicked: the screen changed and [27] is no longer there.", ok=False)
        return ToolResult(f"Clicked [{id}].")

    params = {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}
    monkeypatch.setitem(REGISTRY, "click_element", Tool("click_element", "Click a numbered control.", params,
                                                        fake_click, category="screen"))
    monkeypatch.setenv("JARVIS_PLATFORM_GATE", "off")  # this test machine has no screen; the click is faked
    events = []

    async def emit(e):
        events.append(e)

    async def go():
        a = agent_mod.Agent(emit, brain=Brain(turns))
        a.allow_gui = True
        await a.submit("tick the correct answers in the quiz on my screen")
        await a.task
        return a

    a = asyncio.run(go())
    return a, [e["text"] for e in events if e["type"] == "reply"], clicked


def _click(i, n):
    return ToolCall(f"c{n}", "click_element", {"id": i})


def test_a_half_done_screen_task_is_sent_back_to_finish(monkeypatch):
    turns = [AssistantTurn("", [_click(26, 1), _click(27, 2)], provider="fake"),
             AssistantTurn("Done, all answers ticked.", provider="fake"),  # not true: 27 was refused
             AssistantTurn("", [_click(31, 3)], provider="fake"),
             AssistantTurn("All 7 answers are ticked now.", provider="fake")]
    a, replies, clicked = _run(turns, monkeypatch, fail_ids=(27,))
    assert clicked == [26, 27, 31]
    assert replies == ["All 7 answers are ticked now."]
    notes = [m["text"] for m in a.brain.seen[2] if m["role"] == "user" and "Not finished" in m.get("text", "")]
    assert notes and "click_element" in notes[0]


def test_an_honest_answer_about_what_failed_is_accepted(monkeypatch):
    turns = [AssistantTurn("", [_click(27, 1)], provider="fake"),
             AssistantTurn("I couldn't tick question 3: the option isn't on the page any more.", provider="fake")]
    a, replies, _ = _run(turns, monkeypatch, fail_ids=(27,))
    assert len(a.brain.seen) == 2 and replies and "couldn't" in replies[0]


def test_it_is_sent_back_at_most_twice(monkeypatch):
    turns = [AssistantTurn("", [_click(27, 1)], provider="fake"), AssistantTurn("Done.", provider="fake"),
             AssistantTurn("", [_click(28, 2)], provider="fake"), AssistantTurn("Done.", provider="fake"),
             AssistantTurn("", [_click(29, 3)], provider="fake"), AssistantTurn("Done.", provider="fake")]
    a, replies, clicked = _run(turns, monkeypatch, fail_ids=(27, 28, 29))
    assert len(clicked) == 3 and len(a.brain.seen) == 6


def test_a_clean_screen_task_costs_no_extra_call(monkeypatch):
    turns = [AssistantTurn("", [_click(26, 1)], provider="fake"), AssistantTurn("Ticked it.", provider="fake")]
    a, replies, _ = _run(turns, monkeypatch)
    assert len(a.brain.seen) == 2 and replies == ["Ticked it."]


def test_a_fenced_tool_error_still_counts_as_an_error():
    from app import guard, router

    fenced = guard.fence("click_element", "ERROR: Not clicked: [27] is gone")
    assert guard.is_error(fenced) and guard.is_error("ERROR: plain") and not guard.is_error(guard.fence("x", "Clicked."))
    history = [{"role": "assistant", "text": "", "tool_calls": [1]}, {"role": "tool", "name": "click_element", "content": fenced}]
    assert router.StepPolicy("tick the quiz").tier(2, history) == ("strong", "recovering from a failed step")


def test_speech_skips_a_rejected_groq_key(monkeypatch):
    from app import voice

    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_bad", raising=False)
    assert voice.groq_usable() and voice.fast_stt_name() in ("groq", "local")
    providers.mark_key_rejected(voice._groq_key())
    assert not voice.groq_usable() and voice.fast_stt_name() == "local"
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_new", raising=False)
    assert voice.groq_usable()  # a new key is tried again


def test_the_rejected_key_alert_updates_the_hud_status():
    b = _brain(KeyProvider("groq", "gsk_bad", status=401), KeyProvider("gemini", "AIza"))
    b.complete("s", [], [])
    assert [s["key_rejected"] for s in b.status()] == [True, False]
