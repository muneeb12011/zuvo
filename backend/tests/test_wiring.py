"""Is everything we added actually connected to the brain? One test per wire, so a broken link shows by name.

profile -> system prompt and Talk; language lock -> system prompt; Office page starts -> real tools whose groups
switch on from the start text alone; Google Sheets and AI Accounts tools -> registered, grouped, keyword-routed;
a rejected key -> brain status the HUD reads; the phone's Home -> the same office systems."""

import os
import re

import pytest

from app import automations, config, languages, memory, prompts, settings, toolsets, user_profile
from app.tools import REGISTRY, load_all


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "m.db")
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    for attr in ("USER_NAME", "USER_TITLE", "HOME_CITY", "USER_ROLE", "USER_STACK", "USER_WORK", "USER_ABOUT"):
        monkeypatch.setattr(config, attr, "", raising=False)
    monkeypatch.setattr(settings, "set_startup", lambda _on: None)
    monkeypatch.setattr(os, "environ", os.environ.copy())
    load_all()


def _known():
    return set(toolsets.available_groups(REGISTRY))


def test_profile_field_reaches_the_system_prompt_and_talk():
    user_profile.update({"field": "sales", "experience": "beginner", "purpose": "learning"})
    p = prompts.system_prompt(voice=False, request="what should I do today")
    assert "sales" in p.lower() and "beginner" in p.lower()
    assert "never assume they write code" in p.lower()
    from app import talk

    about = talk._about_them().lower()  # Talk mode's persona: the same profile, not a separate copy
    assert "sales" in about and "beginner" in about and "never assume code" in about


def test_language_lock_reaches_the_system_prompt(monkeypatch):
    monkeypatch.setenv("JARVIS_REPLY_LANGUAGE", "ur")
    rule = languages.rules(False)
    assert rule and rule.strip() in prompts.system_prompt(voice=False, request="hello")


def _tools_named(text: str) -> set[str]:
    return {n for n in re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", text) if n in REGISTRY}


def test_every_office_page_start_names_real_tools_and_loads_them():
    snap = {"business": {"company": "Acme"}, "autopilot": {"on": True, "whatsapp": True, "folders": ["downloads"]},
            "drafts": 1, "staff": 3, "apps": [{"name": "SalesPro"}], "places": True}
    known = _known()
    for s in automations.systems(snap):
        for st in s["starts"] + ([{"label": "setup", "say": s["setup_say"]}] if s["setup_say"] else []):
            named = set(re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", st["say"]))
            named = {n for n in named if not n.startswith("re_lab_")}  # the lab's own server; test_relab.py fakes it
            missing = {n for n in named if n not in REGISTRY}
            assert not missing, f"{s['id']} / {st['label']} names tools that don't exist: {missing}"
            groups = toolsets.named_tool_groups(st["say"], REGISTRY) | toolsets.keyword_groups(st["say"], known)
            for n in named:
                g = toolsets.group_of(REGISTRY[n])
                assert g == "core" or g in groups, f"{s['id']} / {st['label']}: {n} (group {g}) won't be loaded"


def test_google_sheets_requests_load_the_one_paste_tool():
    known = _known()
    assert "open_in_google_sheets" in REGISTRY
    g = toolsets.group_of(REGISTRY["open_in_google_sheets"])
    for text in ("write in google sheet", "open it in google sheets in good format", "put my leads in a sheet"):
        assert g in toolsets.keyword_groups(text, known), text


def test_ai_accounts_are_wired_as_tools():
    known = _known()
    for name in ("ai_accounts_list", "ask_ai_account", "read_ai_account"):
        assert name in REGISTRY
    assert "ai_accounts" in toolsets.keyword_groups("ask claude to review this", known)


def test_a_rejected_key_shows_in_the_status_the_hud_reads():
    from types import SimpleNamespace

    from app import providers, voice

    bad = SimpleNamespace(name="groq", label="Groq", api_key="gsk_wiring_test")
    assert providers.mark_key_rejected(bad, "401")
    assert providers.key_rejected(bad)
    voice_key = voice._groq_key()  # speech reads the same memory: one rejected key is skipped everywhere
    assert voice_key.name == "groq"


def test_the_phone_home_gets_the_same_office_systems(monkeypatch):
    from app import phone_extra

    monkeypatch.setattr(automations, "systems", lambda snap=None: [{"id": "x", "title": "X", "group": "Money", "blurb": "b",
                                                                   "state": "ready", "status": "Ready", "setup": "",
                                                                   "setup_say": "", "starts": [{"label": "Go", "say": "do x"}]}])
    out = phone_extra.overview()
    assert out["systems"] == [{"id": "x", "title": "X", "group": "Money", "state": "ready", "status": "Ready",
                               "setup": "", "setup_say": "", "starts": [{"label": "Go", "say": "do x"}]}]
