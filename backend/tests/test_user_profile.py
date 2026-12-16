"""The user's profile: what setup asks, what the agent is told, and the update_profile tool."""

import os

import pytest

from app import config, memory, onboarding, prompts, settings, user_profile
from app.tools import load_all


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "m.db")
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    for attr in ("USER_NAME", "USER_TITLE", "HOME_CITY", "USER_ROLE", "USER_STACK", "USER_WORK", "USER_ABOUT"):
        monkeypatch.setattr(config, attr, "", raising=False)
    monkeypatch.setattr(settings, "set_startup", lambda _on: None)
    monkeypatch.setattr(os, "environ", os.environ.copy())


def test_empty_profile_has_every_field():
    p = user_profile.get()
    assert p["role"] == "" and p["stack"] == [] and p["tone"] == "friendly"
    assert user_profile.is_empty()
    assert "what kind of work they do" in user_profile.missing()


def test_update_cleans_and_dedupes():
    p = user_profile.update({"role": "  Founder\n of an agency ", "stack": "Python, python, React;  Figma", "tone": "BRIEF"})
    assert p["role"] == "Founder of an agency"
    assert p["stack"] == ["Python", "React", "Figma"]
    assert p["tone"] == "brief"
    assert user_profile.update({"tone": "rude"})["tone"] == "brief"  # unknown tone ignored
    p = user_profile.update({"stack": ["Go", "React"]}, merge_lists=True)
    assert p["stack"] == ["Python", "React", "Figma", "Go"]
    assert user_profile.remove_from("stack", ["react"])["stack"] == ["Python", "Figma", "Go"]
    assert user_profile.update({"stack": []})["stack"] == []


def test_profile_reaches_config_for_talk():
    user_profile.update({"role": "Developer", "stack": ["Python", "FastAPI"], "work": "Jarvis", "focus": ["Coding"]})
    assert config.USER_ROLE == "Developer"
    assert config.USER_STACK == "Python, FastAPI"
    assert config.USER_WORK == "Jarvis"
    assert "coding" in config.USER_ABOUT


def test_agent_prompt_uses_the_profile(monkeypatch):
    monkeypatch.setattr(config, "USER_NAME", "Sam")
    monkeypatch.setattr(config, "USER_TITLE", "boss")
    user_profile.update(
        {"role": "Founder of a web agency", "work": "Getting clients for the agency", "stack": ["Next.js", "Figma"]}
    )
    text = prompts.system_prompt(voice=False, request="write a comment")
    assert "ABOUT THE USER" in text
    assert "Founder of a web agency" in text and "Next.js, Figma" in text
    assert "Getting clients for the agency" in text
    assert "update_profile" in text


def test_prompt_asks_for_gaps_only_when_missing(monkeypatch):
    assert "You don't yet know" in user_profile.prompt_block()
    monkeypatch.setattr(config, "USER_NAME", "Sara")
    user_profile.update({"role": "Student", "work": "Thesis", "stack": ["Word"]})
    assert "You don't yet know" not in user_profile.prompt_block()


def test_wizard_saves_profile_and_state_reports_it():
    res = onboarding.save({"user_name": "Ali", "profile": {"role": "Designer", "focus": ["Design", "Email"]}})
    assert res["ok"]
    st = res["state"]["profile"]
    assert st["role"] == "Designer" and st["focus"] == ["Design", "Email"]
    assert st["name"] == "Ali"
    assert st["tones"] and st["stack_suggestions"]


def test_summary_line():
    assert user_profile.summary_line() == ""
    config.USER_NAME = "Ali"
    user_profile.update({"role": "designer", "work": "a logo pack", "stack": ["Figma"]})
    assert user_profile.summary_line() == "Ali is a designer, currently working on a logo pack, using Figma."


def test_update_profile_tool_adds_and_reads():
    tools = load_all()
    t = tools["update_profile"]
    res = t.func(role="Freelance developer", stack=["Python"], call_me="boss")
    assert "Profile updated." in res.text
    assert config.USER_TITLE == "boss"
    res = t.func(stack=["Docker"])
    assert user_profile.get()["stack"] == ["Python", "Docker"]  # added, not replaced
    res = t.func()
    assert res.text.startswith("Profile:") and "Freelance developer" in res.text
    assert res.ui["type"] == "profile"


def test_update_profile_is_always_available():
    from app import toolsets

    assert "update_profile" in toolsets.CORE


# ------------------------------------------------------------------ who they are, not assumed (2026-12-16)


def test_field_and_level_are_saved_and_checked():
    p = user_profile.update({"field": "Business", "level": "new"})
    assert p["field"] == "business" and p["level"] == "new"
    p = user_profile.update({"field": "astronaut", "level": "wizard"})  # not on the list: ignored
    assert p["field"] == "business" and p["level"] == "new"
    assert user_profile.update({"field": ""})["field"] == ""  # can be cleared


def test_nobody_is_a_developer_by_default():
    assert not user_profile.is_tech()
    topics = user_profile.feed_topics()
    assert not any(w in " ".join(topics) for w in ("programming", "software", "machine learning"))
    block = user_profile.prompt_block()
    assert "Never assume they write code" in block and "default to their stack" not in block
    focus, stack = user_profile.suggestions()
    assert focus[0] != "Coding" and stack[0] != "Python"


def test_a_field_brings_its_own_suggestions_and_feed_topics():
    focus, stack = user_profile.suggestions("teacher")
    assert "Lesson plans" in focus and "Google Classroom" in stack and "Python" not in stack
    user_profile.update({"field": "student"})
    assert user_profile.feed_topics() == ["study tips", "online courses", "scholarships"]
    pub = user_profile.public()
    assert pub["focus_suggestions"][0] == "Study plans" and len(pub["fields"]) == len(user_profile.FIELDS)
    assert [lv["id"] for lv in pub["levels"]] == ["new", "basic", "comfortable", "expert"]


def test_developers_still_get_developer_things():
    user_profile.update({"field": "software"})
    assert user_profile.is_tech() and "programming" in user_profile.feed_topics()
    assert "default to their stack" in user_profile.prompt_block()


def test_older_installs_with_a_developer_stack_stay_technical():
    user_profile.update({"role": "Full-stack developer", "stack": ["TypeScript", "FastAPI"]})  # no field picked yet
    assert user_profile.is_tech() and "programming" in user_profile.feed_topics()


def test_a_beginner_gets_plain_step_by_step_help():
    user_profile.update({"field": "business", "level": "new"})
    block = user_profile.prompt_block()
    assert "Field: Business owner / shop" in block and "one step at a time" in block and "No jargon" in block


def test_missing_asks_what_kind_of_work_first():
    assert "what kind of work they do" in user_profile.missing()
    user_profile.update({"field": "teacher"})
    assert "what kind of work they do" not in user_profile.missing()


def test_the_tool_can_save_the_field_from_conversation():
    from app.tools.profile_tools import update_profile

    r = update_profile(field="creator", level="comfortable")
    assert user_profile.get()["field"] == "creator" and "field: creator" in r.text


def test_experience_and_purpose_are_saved_and_told_to_the_model():
    p = user_profile.update({"experience": "Beginner", "purpose": ["Learn something new", "Pass my theory test"]})
    assert p["experience"] == "beginner" and p["purpose"] == ["Learn something new", "Pass my theory test"]
    assert user_profile.update({"experience": "grandmaster"})["experience"] == "beginner"  # not on the list
    block = user_profile.prompt_block()
    assert "In their field: Beginner" in block and "Why they use you: Learn something new" in block
    assert "here to learn" in block


def test_someone_here_only_to_get_work_done_is_not_given_lessons():
    user_profile.update({"experience": "expert", "purpose": ["Get my work done faster"]})
    assert not user_profile.is_learning() and "here to learn" not in user_profile.prompt_block()


def test_the_field_list_covers_far_more_than_developers():
    ids = [f["id"] for f in user_profile.FIELDS]
    assert len(ids) >= 24 and ids[-1] == "other" and len(set(ids)) == len(ids)
    for want in ("engineering", "legal", "realestate", "hospitality", "hr", "jobseeker", "personal", "agriculture"):
        assert want in ids
    assert all(f["goals"] and f["tools"] and f["topics"] for f in user_profile.FIELDS if f["id"] != "other")
    assert sum(1 for f in user_profile.FIELDS if f.get("tech")) == 1  # only Software & IT is "technical"
    pub = user_profile.public()
    assert [e["id"] for e in pub["experiences"]] == ["beginner", "intermediate", "advanced", "expert"]
    assert "Learn something new" in pub["purpose_suggestions"]


def test_the_tool_saves_experience_and_purpose():
    from app.tools.profile_tools import update_profile

    r = update_profile(experience="intermediate", purpose=["Grow my business"])
    assert user_profile.get()["experience"] == "intermediate" and "here for: Grow my business" in r.text


def test_talk_mode_hears_the_whole_profile():
    from app import talk

    user_profile.update({"field": "sales", "level": "basic", "experience": "beginner",
                         "purpose": ["Grow my business", "Learn something new"]})
    about = talk._about_them()
    assert "What they do: Sales & marketing" in about
    assert "learn something new" in about and "Not a programmer" in about  # nothing cut off at the end


def test_old_coding_chips_dont_steer_a_marketers_feeds():
    user_profile.update({"field": "sales", "stack": ["Python", "React"], "focus": ["Finding leads"]})
    words = user_profile.interest_words().lower()
    assert "react" not in words and "python" not in words and "finding leads" in words and "digital marketing" in words
    user_profile.update({"field": "software"})
    assert "react" in user_profile.interest_words().lower()


def test_changing_the_field_refreshes_feeds(monkeypatch):
    from app import discover

    calls = []
    monkeypatch.setattr(discover, "refresh_soon", lambda: calls.append(1))
    user_profile.update({"field": "teacher"})
    user_profile.update({"work": "term planning"})  # same field: no refresh
    user_profile.update({"field": "student"})
    assert calls == [1, 1]
