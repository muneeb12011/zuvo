"""Instant answers (no AI, no internet), offline mode, and the Gemini 2.5 thinking budget."""

from __future__ import annotations

import pytest

from app import friendly_errors, instant, languages, providers


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setattr(languages, "reply_language", lambda: "en")
    monkeypatch.delenv("JARVIS_INSTANT", raising=False)


@pytest.mark.parametrize("text", ["hi", "Hi Zuvo!", "hello", "thanks", "thank you so much", "how are you",
                                  "who are you", "what can you do", "bye", "salam"])
def test_small_talk_is_answered_without_a_model(text):
    assert instant.answer(text)


@pytest.mark.parametrize("text,want", [
    ("what is 15% of 2300", "345"),
    ("(120*3)/4", "90"),
    ("2+2", "4"),
    ("(2+3)*4", "20"),
    ("convert -40 c to f", "-40"),
    ("convert 5 km to miles", "3.1"),
])
def test_sums_and_conversions(text, want):
    out = instant.answer(text)
    assert out and want in out


def test_time_and_date():
    assert instant.answer("what time is it")
    assert instant.answer("what's today's date")


@pytest.mark.parametrize("text", [
    "what time is my meeting", "hi, email Ali the report", "what time is it in Tokyo", "open chrome",
    "fill the sheet with these leads", "hello\nworld", "x" * 120, "", "2**99999999", "__import__('os')",
])
def test_anything_more_goes_to_the_agent(text):
    assert instant.answer(text) is None


def test_switch_off(monkeypatch):
    monkeypatch.setenv("JARVIS_INSTANT", "off")
    assert instant.answer("hi") is None


def test_urdu_mode_answers_in_urdu(monkeypatch):
    monkeypatch.setattr(languages, "reply_language", lambda: "ur")
    out = instant.answer("thanks")
    assert out and any("\u0600" <= c <= "\u06ff" for c in out)


def test_offline_reply_says_what_still_works_and_what_it_knows(monkeypatch):
    from app import memories

    monkeypatch.setattr(memories, "prompt_block", lambda text: "Saved facts:\n- Ali's number is 0300 1234567")
    out = instant.offline_reply("what's Ali's number")
    assert "can't reach my AI" in out and "0300 1234567" in out


def test_out_of_reach_only_for_connection_and_limits():
    p = friendly_errors._PREFIX
    assert friendly_errors.out_of_reach(f"{p} gemini: Can't reach the server (timed out) | groq: 429 Too Many Requests")
    assert friendly_errors.out_of_reach(f"{p} gemini: quota exceeded")
    assert not friendly_errors.out_of_reach(f"{p} gemini: 401 invalid api key")  # fixable in Settings: say so
    assert not friendly_errors.out_of_reach(f"{p} gemini: 429 quota | groq: 401 unauthorized")


def test_thinking_budget_by_tier():
    def at(tier, model):
        tok = providers.MODEL_PICK.set({"tier": tier} if tier else None)
        try:
            return providers._thinking_budget(model)
        finally:
            providers.MODEL_PICK.reset(tok)

    assert at("fast", "gemini-2.5-flash") == 0
    assert at("strong", "gemini-2.5-flash") is None
    assert at(None, "gemini-2.5-flash") == 512
    assert at(None, "gemini-2.5-flash-lite") == 0
    assert at("fast", "gemini-2.5-pro") is None  # Pro can't switch thinking off
    assert at("fast", "llama-3.3-70b") is None


@pytest.mark.parametrize("hour,want", [(2, "up late"), (4, "up late"), (5, "Good morning"), (11, "Good morning"),
                                       (13, "Good afternoon"), (19, "Good evening"), (23, "up late")])
def test_greeting_follows_the_pcs_clock(monkeypatch, hour, want):
    import datetime as real

    class Clock(real.datetime):
        @classmethod
        def now(cls, tz=None):
            return real.datetime(2026, 12, 19, hour, 5).astimezone()

    monkeypatch.setattr(instant.dt, "datetime", Clock)
    assert want in instant.answer("hello")
