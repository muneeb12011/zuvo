"""Zuvo's free brain (providers.ZuvoProvider + relay/zuvo-brain): off until a Worker address is set, then the
backup for a user with no working key; it authenticates with a random install id only."""

from __future__ import annotations

import re

from app import config, providers


def test_off_until_the_relay_address_is_set(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "ZUVO_BRAIN_BASE_URL", "", raising=False)
    assert not providers.ZuvoProvider().configured
    assert not (tmp_path / "install_id").exists()  # no id is made for a brain that isn't used


def test_uses_a_stable_random_install_id(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "ZUVO_BRAIN_BASE_URL", "https://zuvo-brain.example.workers.dev/v1", raising=False)
    p = providers.ZuvoProvider()
    assert p.configured and re.fullmatch(r"[a-f0-9]{32}", p.api_key)
    assert providers.ZuvoProvider().api_key == p.api_key  # same PC, same id
    monkeypatch.setattr(config, "ZUVO_BRAIN_BASE_URL", "http://plain.example/v1", raising=False)
    assert not providers.ZuvoProvider().configured  # never over plain http


def test_it_answers_first_with_no_keys_and_follows_saved_keys_otherwise(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "ZUVO_BRAIN_BASE_URL", "https://zuvo-brain.example.workers.dev/v1", raising=False)
    monkeypatch.setattr(config, "LLM_OFF", [], raising=False)
    for attr in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "GROQ_API_KEY",
                 "OPENROUTER_API_KEY", "MISTRAL_API_KEY", "CEREBRAS_API_KEY", "XAI_API_KEY", "TOGETHER_API_KEY"):
        monkeypatch.setattr(config, attr, "", raising=False)
    monkeypatch.setattr(config, "OPENAI_BASE_URL", "https://api.openai.com/v1", raising=False)
    order = providers.with_saved_keys(["gemini", "ollama"])
    assert order[0] == "zuvo" and order[-1] == "ollama"  # a fresh install answers on day one
    monkeypatch.setattr(config, "GEMINI_API_KEY", "user-key", raising=False)
    order = providers.with_saved_keys(["gemini", "ollama"])
    assert order.index("gemini") < order.index("zuvo") < order.index("ollama")  # the user's own key goes first
    monkeypatch.setattr(config, "LLM_OFF", ["zuvo"], raising=False)
    assert "zuvo" not in providers.with_saved_keys(["gemini", "ollama"])  # switched off in Settings stays off


def test_settings_lists_the_free_brain_without_a_key(tmp_path, monkeypatch):
    from app import onboarding

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "ZUVO_BRAIN_BASE_URL", "https://zuvo-brain.example.workers.dev/v1", raising=False)
    row = next(r for r in onboarding.providers_state()["providers"] if r["id"] == "zuvo")
    assert row["free"] and not row["needs_key"] and row["model"] == "auto"

    class Turn:
        model = "gemini/gemini-2.5-flash"

    monkeypatch.setattr(providers.ZuvoProvider, "complete", lambda self, *a: Turn())
    assert onboarding._test_zuvo() == (True, "Zuvo's free brain answered (gemini/gemini-2.5-flash).")
    monkeypatch.setattr(config, "ZUVO_BRAIN_BASE_URL", "", raising=False)
    assert not onboarding._test_zuvo()[0]


def test_the_shipped_address_is_the_https_relay():
    assert config.ZUVO_BRAIN_DEFAULT.startswith("https://") and config.ZUVO_BRAIN_DEFAULT.endswith("/v1")
