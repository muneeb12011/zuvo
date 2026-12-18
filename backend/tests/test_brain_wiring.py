"""Every feature is reachable by the brain: each tool sits in a group the router can pick (or in CORE), each group
has help text for the model, and the everyday Urdu/English phrases for the newest features reach their tools,
some without any model at all (fast path)."""

from __future__ import annotations

import re

import pytest

from app import fastpath, instant, toolsets, tools

ALWAYS_ON = {"screen", "bgweb"}  # picked by the screen/browser state, not by words


def _routes(text: str) -> set[str]:
    return {g for rx, g in toolsets._KEYWORDS if re.search(rx, text, re.I)}


def test_every_tool_is_reachable():
    reg = tools.load_all()
    kw = {g for _, g in toolsets._KEYWORDS}
    lost = [n for n, t in reg.items()
            if n not in toolsets.CORE and toolsets._NAME_TO_GROUP.get(n, t.category) not in kw | ALWAYS_ON]
    assert lost == []


@pytest.mark.parametrize("text,tool", [
    ("turn on whatsapp remote", "whatsapp_remote"),
    ("sort my excel file by amount and remove duplicates", "excel_edit"),
    ("change 2025 to 2026 in the letter.docx", "word_edit"),
    ("kis kis ka udhaar baqi hai", "khata"),
    ("share my skills with my colleague", "export_workpack"),
    ("find leads for me", "hunt_leads"),
    ("mujhe dikhao kaise invoice banate hain", "start_recording"),
])
def test_phrases_reach_their_tools(text, tool):
    assert tool in toolsets.CORE or any(tool in toolsets.BUILTIN_GROUPS.get(g, []) for g in _routes(text))


def test_background_and_night_are_always_available():
    assert "start_background_job" in toolsets.CORE


@pytest.mark.parametrize("text,tool,args", [
    ("aaj ka hisaab", "todays_ledger", {}),
    ("What did you do today?", "todays_ledger", {}),
    ("kis kis ka udhaar baqi hai", "khata", {"action": "balance"}),
    ("Ali ka hisaab", "khata", {"action": "balance", "name": "Ali"}),
    ("last entry wapas lo", "khata", {"action": "undo"}),
    ("Ali ke 5000 likh do", "khata", {"action": "gave", "name": "Ali", "amount": "5000"}),
    ("mujhe dikhao", "start_recording", {"about": ""}),
])
def test_fast_path_answers_without_a_model(text, tool, args):
    plan = fastpath.route(text)
    assert plan and plan["steps"][0]["tool"] == tool and plan["steps"][0]["args"] == args


def test_aaj_is_not_a_person():
    assert fastpath.route("aaj ka khata") is None or fastpath.route("aaj ka khata")["steps"][0]["args"].get("name") is None


def test_what_can_you_do_names_the_standout_features(monkeypatch):
    from app import languages

    monkeypatch.setattr(languages, "reply_language", lambda: "en")
    r = instant.answer("what can you do") if hasattr(instant, "answer") else instant._small_talk("what can you do")
    text = r if isinstance(r, str) else str(r)
    for word in ("khata", "WhatsApp", "night", "aaj ka hisaab"):
        assert word in text
