"""Language lock (ZUVO-WORKPLAN.md, Phase 1 item 1): the language picked in Talk's "I speak" switch is the only one
Zuvo replies in. English mode never answers in Urdu or Roman Urdu; Urdu mode never answers in English. A reply that
comes out in the wrong language is rewritten (agent: once; Talk mode: per sentence, before it is spoken)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app import agent as agent_mod
from app import config, db, experience, languages, memory, standing_prefs, talk, voice, worldstate
from app.providers import AssistantTurn


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(standing_prefs, "FILE", tmp_path / "standing_prefs.json")
    monkeypatch.delenv("JARVIS_REPLY_LANGUAGE", raising=False)
    monkeypatch.delenv("JARVIS_INTEL", raising=False)
    monkeypatch.setattr(config, "LANGUAGE", "en")
    yield


# ------------------------------------------------------------------ what counts as the wrong language


@pytest.mark.parametrize("text", [
    "جی، ہو گیا۔ Chrome کھل گیا ہے۔",
    "ہاں جی",
    "theek hai, mein abhi kar deta hoon",
    "Main ne file save kar di hai aur Chrome bhi khol diya",
])
def test_urdu_is_wrong_in_english_mode(text):
    assert languages.mismatch(text, "en")


@pytest.mark.parametrize("text", [
    "Done, Chrome is open.",
    "OK.",
    "Sure, Ali.",
    "I opened D:/work/report.xlsx for you.",
    'Ali wrote "ہاں جی، کل ملتے ہیں" on WhatsApp.',  # someone else's words, quoted, stay as they are
    "I'll send it to main office tomorrow, so hold on.",  # English words that are also Urdu don't count
    "Your file is at https://example.com/kya-hai/aap and C:\\Users\\Sam\\theek.txt",
])
def test_english_is_fine_in_english_mode(text):
    assert not languages.mismatch(text, "en")


@pytest.mark.parametrize("text", [
    "Done, Chrome is open.",
    "theek hai, mein abhi kar deta hoon",  # Roman Urdu is read by the English voice: wrong in Urdu mode too
    "I opened your report and sent it to Ali.",
])
def test_english_and_roman_urdu_are_wrong_in_urdu_mode(text):
    assert languages.mismatch(text, "ur")


@pytest.mark.parametrize("text", [
    "جی، ہو گیا۔ Chrome کھل گیا ہے اور فائل ڈیسک ٹاپ پر محفوظ کر دی ہے۔",
    "OK.",
    "Chrome.",
    "ہاں جی",
    "فائل D:/work/report.xlsx میں محفوظ ہے۔",
])
def test_urdu_is_fine_in_urdu_mode(text):
    assert not languages.mismatch(text, "ur")


def test_the_check_is_off_with_intel_off(monkeypatch):
    monkeypatch.setenv("JARVIS_INTEL", "off")
    assert not languages.mismatch("جی، ہو گیا۔", "en")


# ------------------------------------------------------------------ the prompt asks for exactly one language


def test_english_mode_rule_never_allows_urdu(monkeypatch):
    rule = languages.rules()
    assert "chose English" in rule and "Never answer in Urdu" in rule
    assert "answer in Urdu the same way" not in rule  # the old rule switched to Urdu when you spoke Urdu


def test_urdu_mode_rule_never_allows_english(monkeypatch):
    monkeypatch.setattr(config, "LANGUAGE", "ur")
    rule = languages.rules(spoken=True)
    assert "chose Urdu" in rule and "Urdu script" in rule
    assert "answer in English" not in rule  # the old "if they switch to English, answer in English" escape is gone
    assert "even when their message is in English" in rule


def test_reply_language_follows_the_switch_and_an_env_override(monkeypatch):
    assert languages.reply_language() == "en"
    monkeypatch.setattr(config, "LANGUAGE", "ur")
    assert languages.reply_language() == "ur" and languages.name() == "Urdu"
    monkeypatch.setenv("JARVIS_REPLY_LANGUAGE", "en")
    assert languages.reply_language() == "en"


# ------------------------------------------------------------------ one switch, also by voice


@pytest.mark.parametrize("said,lang", [
    ("talk to me in Urdu", "ur"),
    ("Urdu mein baat karo", "ur"),
    ("اردو میں بات کرو", "ur"),
    ("from now on English", "en"),
    ("speak in english please", "en"),
    ("reply to me in English", "en"),
])
def test_saying_the_language_flips_the_switch(said, lang):
    other = "en" if lang == "ur" else "ur"
    config.LANGUAGE = other
    calls = []

    def switch(to):
        calls.append(to)
        config.LANGUAGE = to
        return True

    notes = standing_prefs.learn(said, switch)
    assert calls == [lang] and notes


@pytest.mark.parametrize("said", [
    "reply to Ali in English",
    "write the email in Urdu",
    "translate this to English",
    "answer this message in Urdu for me",
])
def test_a_message_in_another_language_is_not_a_switch(said):
    calls = []
    assert standing_prefs.learn(said, lambda to: calls.append(to) or True) == [] and calls == []


def test_saying_the_language_already_on_reloads_nothing():
    calls = []
    assert standing_prefs.learn("talk to me in English", lambda to: calls.append(to) or True) == []
    assert calls == []


def test_picking_urdu_clears_an_old_english_only_preference(monkeypatch):
    standing_prefs.set("reply_language", "en")  # said "talk in English" on an older version
    assert languages.reply_language() == "en"
    monkeypatch.setattr(voice, "preload", lambda: None)
    from app import onboarding

    monkeypatch.setattr(onboarding, "write_env", lambda values: None)
    monkeypatch.setattr(config, "WHISPER_MODEL", "base.en")
    assert voice.set_language("ur")
    assert languages.reply_language() == "ur" and standing_prefs.get("reply_language") == "auto"


# ------------------------------------------------------------------ the agent rewrites a wrong-language reply once


@pytest.fixture
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "m.db")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "a.db")
    monkeypatch.setattr(experience, "FILE", tmp_path / "experience.json")
    monkeypatch.setattr(config, "CONFIRM_LEVEL", "normal")
    worldstate.clear()
    monkeypatch.setattr(worldstate, "WINDOWS", lambda: [])
    yield
    worldstate.clear()


class Brain:
    def __init__(self, turns):
        self.turns, self.seen = list(turns), []
        self.current = SimpleNamespace(supports_vision=True)

    def complete(self, system, messages, tools):
        self.seen.append([dict(m) for m in messages])
        return self.turns.pop(0)

    def status(self):
        return []


def _agent_replies(turns, ask="mujhe batao ke kal ka weather kaisa hai"):
    events = []

    async def emit(e):
        events.append(e)

    async def go():
        a = agent_mod.Agent(emit, brain=Brain(turns))
        await a.submit(ask)
        await a.task
        return a

    a = asyncio.run(go())
    return a, [e["text"] for e in events if e["type"] == "reply"]


def test_english_mode_agent_rewrites_an_urdu_reply(private):
    a, replies = _agent_replies([AssistantTurn("کل موسم صاف رہے گا، 24 ڈگری۔", provider="fake"),
                                 AssistantTurn("Tomorrow will be clear, 24 degrees.", provider="fake")])
    assert replies == ["Tomorrow will be clear, 24 degrees."]
    asked = [m["text"] for m in a.brain.seen[-1] if m["role"] == "user" and "not in English" in m.get("text", "")]
    assert asked and "chose English" in asked[0]


def test_urdu_mode_agent_rewrites_an_english_reply(private, monkeypatch):
    monkeypatch.setattr(config, "LANGUAGE", "ur")
    a, replies = _agent_replies([AssistantTurn("Tomorrow will be clear, 24 degrees.", provider="fake"),
                                 AssistantTurn("کل موسم صاف رہے گا، 24 ڈگری۔", provider="fake")],
                                ask="what's the weather tomorrow")
    assert replies == ["کل موسم صاف رہے گا، 24 ڈگری۔"]
    assert any("not in Urdu" in m.get("text", "") for m in a.brain.seen[-1] if m["role"] == "user")


def test_the_agent_asks_only_once(private):
    a, replies = _agent_replies([AssistantTurn("ہاں جی، ہو گیا۔", provider="fake"),
                                 AssistantTurn("ہاں جی، ہو گیا۔", provider="fake")])
    assert len(a.brain.seen) == 2 and replies == ["ہاں جی، ہو گیا۔"]


def test_a_reply_in_the_right_language_costs_no_extra_call(private):
    a, replies = _agent_replies([AssistantTurn("Tomorrow will be clear.", provider="fake")])
    assert len(a.brain.seen) == 1 and replies == ["Tomorrow will be clear."]


# ------------------------------------------------------------------ Talk mode fixes a sentence before it is spoken


class FakeProvider:
    name = "groq"
    label = "Groq"
    model = "m"
    configured = True


class FakeBrain:
    providers = [FakeProvider()]


def _talk(pieces, rewrites, lang="en"):
    config.LANGUAGE = lang
    events, said, asked = [], [], []

    def streamer(provider, system, messages, stop):
        if system == languages.rewrite_system():  # the rewrite call for one sentence
            asked.append(messages[-1]["text"])
            yield rewrites.get(messages[-1]["text"], "")
            return
        yield from pieces

    async def emit(e):
        events.append(e)

    async def synth(text):
        said.append(text)
        return b"mp3"

    session = talk.TalkSession()
    asyncio.run(talk.run_turn(FakeBrain(), session, "hello", emit, synth, streamer, use_prefetch=False))
    shown = [e["text"] for e in events if e["type"] == "talk_chunk"]
    done = next(e["text"] for e in events if e["type"] == "talk_done")
    return shown, said, asked, done, session


def test_talk_english_mode_never_speaks_an_urdu_sentence():
    shown, said, asked, done, session = _talk(
        ["Sure. ", "یہ کام ابھی ہو جائے گا۔ ", "Anything else?"],
        {"یہ کام ابھی ہو جائے گا۔": "That will be done right away."})
    assert asked == ["یہ کام ابھی ہو جائے گا۔"]
    assert shown == ["Sure.", "That will be done right away.", "Anything else?"]  # in order
    assert not any(languages.has_urdu(s) for s in said)
    assert done == "Sure. That will be done right away. Anything else?"
    assert session.turns[-1]["text"] == done  # the conversation remembers what was actually said


def test_talk_urdu_mode_never_speaks_an_english_sentence():
    shown, said, asked, done, _ = _talk(
        ["جی ضرور۔ ", "I have opened Chrome for you. ", "اور کچھ؟"],
        {"I have opened Chrome for you.": "میں نے آپ کے لیے Chrome کھول دیا ہے۔"}, lang="ur")
    assert shown == ["جی ضرور۔", "میں نے آپ کے لیے Chrome کھول دیا ہے۔", "اور کچھ؟"]
    assert "I have opened" not in done


def test_talk_right_language_makes_no_rewrite_call():
    shown, said, asked, done, _ = _talk(["Sure. ", "Opening Chrome now."], {})
    assert asked == [] and shown == ["Sure.", "Opening Chrome now."]


def test_talk_says_the_sentence_as_it_was_if_no_rewrite_comes_back():
    shown, said, asked, done, _ = _talk(["ہاں جی، ہو گیا۔"], {})
    assert asked and shown == ["ہاں جی، ہو گیا۔"]  # never silent: better the sentence than nothing

def test_urdu_sentences_are_spoken_one_by_one():
    # Before, the talk chunker only knew ". ! ?", so a whole Urdu reply waited to be spoken as one long chunk.
    p = talk.TalkParser()
    out = p.feed("جی ضرور۔ کیا میں Chrome کھولوں؟ ٹھیک ہے")
    rest, _ = p.finish()
    assert out + rest == ["جی ضرور۔", "کیا میں Chrome کھولوں؟", "ٹھیک ہے"]

def test_an_old_saved_english_only_preference_no_longer_overrides_urdu_mode(monkeypatch):
    # Found on the PC (standing_prefs.json had "reply_language": "en"): Urdu mode kept answering in English.
    standing_prefs.set("reply_language", "en")
    monkeypatch.setattr(config, "LANGUAGE", "ur")
    assert languages.reply_language() == "ur" and "chose Urdu" in languages.rules()

def _greeting(monkeypatch, lang):
    import datetime as dt

    from app import scheduler

    monkeypatch.setattr(config, "LANGUAGE", lang)
    monkeypatch.setattr(config, "HOME_CITY", "")
    monkeypatch.setattr(config, "USER_NAME", "Muneeb")
    monkeypatch.setattr(memory, "kv_get", lambda k: None)
    monkeypatch.setattr(memory, "kv_set", lambda k, v: None)
    soon = dt.datetime.now() + dt.timedelta(minutes=1)
    if soon.date() != dt.datetime.now().date():
        soon = dt.datetime.now()
    monkeypatch.setattr(memory, "pending_reminders", lambda: [{"due_at": soon.timestamp(), "text": "call Ali"}])
    return scheduler.build_greeting(force=True)


def test_the_greeting_follows_the_language(monkeypatch):
    ur = _greeting(monkeypatch, "ur")
    assert "Muneeb" in ur and "بجے ہیں" in ur and "یاد دہانی" in ur and "call Ali" in ur
    assert not languages.mismatch(ur, "ur")
    en = _greeting(monkeypatch, "en")
    assert "Muneeb" in en and "Next reminder" in en and not languages.has_urdu(en)
