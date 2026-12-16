"""AI Accounts (ai_accounts.py): the user's own ChatGPT / Claude / Gemini ... web accounts, each in its own private
Chrome profile, driven through the DevTools protocol. A fake chat page stands in for the sites."""

from __future__ import annotations

import json

import pytest

from app import ai_accounts, bgchrome, config, guard, toolsets
from app.tools import ai_accounts_tools


class FakePage:
    """A chat site: a message box, answers that stream in, and the states the real sites show."""

    def __init__(self, url="https://claude.ai/new"):
        self.url, self.title = url, "Claude"
        self.composer, self.challenge, self.limit, self.signed_in = True, False, False, True
        self.replies: list[str] = []
        self.typed, self.pending, self.busy_polls = "", "", 0
        self.answer = lambda prompt: f"Answer to: {prompt}"
        self.sent: list[str] = []

    def probe(self) -> dict:
        if self.pending and self.busy_polls > 0:
            self.busy_polls -= 1
            busy, last = True, self.pending[: len(self.pending) // 2]
            reps = self.replies + [last]
        else:
            if self.pending:
                self.replies.append(self.pending)
                self.pending = ""
            busy, reps = False, self.replies
        tail = "You've reached your usage limit. Try again later." if self.limit else "Message Claude"
        title = "Just a moment..." if self.challenge else self.title
        return {"url": self.url if self.signed_in else "https://claude.ai/login", "title": title,
                "composer": self.composer and self.signed_in, "busy": busy, "count": len(reps),
                "last": reps[-1] if reps else "", "tail": tail, "head": "Verify you are human" if self.challenge else "",
                "body_len": 100}


class FakeWS:
    def __init__(self, page: FakePage):
        self.page, self.out = page, []

    def send(self, raw: str) -> None:
        msg = json.loads(raw)
        m, p = msg["method"], msg.get("params", {})
        result: dict = {}
        if m == "Runtime.evaluate":
            js = p["expression"]
            if "body_len" in js:
                value = json.dumps(self.page.probe())
            elif "execCommand('selectAll')" in js:
                value = self.page.composer and self.page.signed_in
            elif ".click(); return true" in js:
                value = self._send_text()
            elif js == "document.readyState":
                value = "complete"
            else:
                value = None
            result = {"result": {"value": value}}
        elif m == "Input.insertText":
            self.page.typed += p["text"]
        elif m == "Input.dispatchKeyEvent" and p.get("type") == "keyDown":
            self._send_text()
        elif m == "Page.navigate":
            self.page.url = p["url"]
        elif m == "Browser.getWindowForTarget":
            result = {"windowId": 1}
        self.out.append({"id": msg["id"], "result": result})

    def _send_text(self) -> bool:
        text, self.page.typed = self.page.typed, ""
        self.page.sent.append(text)
        self.page.pending, self.page.busy_polls = self.page.answer(text), 2
        return True

    def recv(self, timeout=None) -> str:
        return json.dumps(self.out.pop(0))

    def close(self) -> None:
        pass


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    pages: dict[int, FakePage] = {}
    launched: list[list[str]] = []
    slept: list[float] = []

    def launch(args, **kw):
        launched.append(args)
        from pathlib import Path

        prof = Path(next(a.split("=", 1)[1] for a in args if a.startswith("--user-data-dir=")))
        port = 9000 + len(launched)
        (prof / "DevToolsActivePort").write_text(f"{port}\n/x")
        pages[port] = FakePage(args[-1] if args[-1].startswith("http") else "https://claude.ai/new")
        return object()

    def http(method, url):
        port = int(url.split(":")[2].split("/")[0])
        if url.endswith("/json/version"):
            if port not in pages:
                raise OSError("not running")
            return {"Browser": "Chrome/140"}
        return [{"type": "page", "url": pages[port].url, "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/page"}]

    monkeypatch.setattr(ai_accounts, "LAUNCH", launch)
    monkeypatch.setattr(ai_accounts, "SLEEP", lambda s: slept.append(s))
    monkeypatch.setattr(bgchrome, "HTTP", http)
    monkeypatch.setattr(bgchrome, "CONNECT", lambda url: FakeWS(pages[int(url.split(":")[2].split("/")[0])]))
    from app import chrome

    monkeypatch.setattr(chrome, "chrome_exe", lambda: "chrome.exe")
    monkeypatch.setattr(ai_accounts, "_procs", {})
    monkeypatch.setattr(ai_accounts, "_ports", {})
    monkeypatch.setattr(ai_accounts, "_board", {})
    monkeypatch.setattr(ai_accounts, "_notify", [None])
    monkeypatch.setattr(ai_accounts, "_ask_locks", {})

    def page_of(acct):
        return pages[ai_accounts._ports[acct["id"]]]

    return type("Site", (), {"pages": pages, "launched": launched, "slept": slept, "page": staticmethod(page_of)})


# ------------------------------------------------------------------ the list


def test_add_label_default_and_find(site):
    a = ai_accounts.add("claude", "Work Claude")
    b = ai_accounts.add("claude")
    g = ai_accounts.add("gpt")
    assert a["default"] and not b["default"] and b["label"] == "Claude 2" and g["service"] == "chatgpt"
    assert ai_accounts.get("work claude")["id"] == a["id"]
    assert ai_accounts.get("claude")["id"] == a["id"]  # two Claude accounts: the default one
    assert ai_accounts.get("chatgpt")["id"] == g["id"] and ai_accounts.get("openai")["id"] == g["id"]
    ai_accounts.update(b["id"], default=True)
    assert ai_accounts.get("claude")["id"] == b["id"]
    with pytest.raises(ai_accounts.AccountError):
        ai_accounts.add("claude", "work claude")  # names are unique
    with pytest.raises(ai_accounts.AccountError):
        ai_accounts.add("myspace")


def test_custom_sites_need_a_real_https_address(site):
    with pytest.raises(ai_accounts.AccountError):
        ai_accounts.add("custom", "Local", url="javascript:alert(1)")
    c = ai_accounts.add("custom", "Kimi", url="https://kimi.example.com/chat")
    assert c["url"] == "https://kimi.example.com/chat" and ai_accounts._host(c) == "kimi.example.com"


def test_remove_deletes_its_profile_and_passes_default_on(site):
    a, b = ai_accounts.add("gemini"), ai_accounts.add("gemini")
    ai_accounts.set_rule("research", a["id"])
    ai_accounts.show(a["id"])  # starts its window and profile
    assert (config.DATA_DIR / "ai-accounts" / a["id"]).exists()
    assert ai_accounts.remove(a["id"])
    assert not (config.DATA_DIR / "ai-accounts" / a["id"]).exists()
    assert ai_accounts.get("gemini")["id"] == b["id"] and ai_accounts.accounts()[0]["default"]
    assert "research" not in ai_accounts._load()["rules"]


# ------------------------------------------------------------------ reading a page


@pytest.mark.parametrize("probe,state", [
    ({"composer": True, "url": "https://claude.ai/new", "tail": "Message Claude"}, "ready"),
    ({"composer": True, "busy": True, "url": "https://claude.ai/chat/1"}, "working"),
    ({"composer": False, "url": "https://claude.ai/login"}, "signed out"),
    ({"composer": True, "url": "https://accounts.google.com/signin"}, "signed out"),
    ({"composer": True, "title": "Just a moment...", "url": "https://chatgpt.com/"}, "needs you"),
    ({"composer": True, "url": "https://chatgpt.com/", "tail": "You've reached your message limit. Try again later."}, "limit"),
    ({"composer": True, "url": "https://gemini.google.com/app", "tail": "You've hit the daily limit for 2.5 Pro"}, "limit"),
])
def test_classify(probe, state):
    assert ai_accounts.classify(probe) == state


# ------------------------------------------------------------------ asking


def test_ask_types_sends_waits_and_reads_the_whole_answer(site):
    a = ai_accounts.add("claude", "Work Claude")
    pushes = []
    ai_accounts.set_notify(lambda p: pushes.append(p))
    reply = ai_accounts.ask(a["id"], "Review this function for bugs")
    page = site.page(a)
    assert reply == "Answer to: Review this function for bugs"  # the full answer, not the half streamed so far
    assert page.sent == ["Review this function for bugs"]
    acct = ai_accounts.public()[0]
    assert acct["today"] == 1 and acct["state"] == "ready" and "Answer to" in acct["last_reply"]
    assert any(p["accounts"][0]["state"] == "working" for p in pushes)  # the board showed it working
    assert "--start-minimized" in site.launched[0]  # never in your way


def test_two_questions_are_paced_like_a_person(site):
    a = ai_accounts.add("chatgpt")
    ai_accounts.ask(a["id"], "one")
    site.slept.clear()
    ai_accounts.ask(a["id"], "two")
    assert any(s > 5 for s in site.slept)  # waited before the second question


def test_the_daily_cap_stops_it(site):
    a = ai_accounts.add("chatgpt", cap=1)
    ai_accounts.ask(a["id"], "one")
    with pytest.raises(ai_accounts.LimitReached, match="daily cap"):
        ai_accounts.ask(a["id"], "two")
    assert site.page(a).sent == ["one"]


def test_a_human_check_is_left_for_the_user(site):
    a = ai_accounts.add("chatgpt")
    ai_accounts.show(a["id"])
    site.page(a).challenge = True
    with pytest.raises(ai_accounts.NeedsYou, match="human"):
        ai_accounts.ask(a["id"], "hello")
    assert site.page(a).sent == [] and site.page(a).typed == ""  # nothing typed into a challenge page
    assert ai_accounts.public()[0]["state"] == "needs you"


def test_signed_out_asks_the_user_to_sign_in(site):
    a = ai_accounts.add("gemini")
    ai_accounts.show(a["id"])
    site.page(a).signed_in = False
    with pytest.raises(ai_accounts.NeedsYou, match="sign in"):
        ai_accounts.ask(a["id"], "hello")


def test_a_limit_page_is_reported(site):
    a = ai_accounts.add("claude")
    ai_accounts.show(a["id"])
    site.page(a).limit = True
    with pytest.raises(ai_accounts.LimitReached):
        ai_accounts.ask(a["id"], "hello")
    assert ai_accounts.public()[0]["state"] == "limit"


# ------------------------------------------------------------------ choosing


def test_rules_pick_the_account_and_a_limit_moves_to_another_service_only(site):
    work = ai_accounts.add("claude", "Work Claude")
    spare = ai_accounts.add("claude", "Spare Claude")
    gpt = ai_accounts.add("chatgpt", "GPT")
    ai_accounts.set_rule("writing", work["id"])
    ai_accounts.show(work["id"])
    site.page(work).limit = True
    used, reply, notes = ai_accounts.ask_best("Draft a cover letter", kind="writing")
    assert used["id"] == gpt["id"] and "Answer to" in reply and notes  # moved to ANOTHER service, and said so
    assert spare["id"] not in ai_accounts._ports  # the second Claude account was never used to get round the limit


def test_a_named_account_never_quietly_becomes_another(site):
    c = ai_accounts.add("claude", "Work Claude")
    ai_accounts.add("chatgpt")
    ai_accounts.show(c["id"])
    site.page(c).limit = True
    with pytest.raises(ai_accounts.LimitReached):
        ai_accounts.ask_best("hello", account="work claude")


def test_no_accounts_says_how_to_add_one(site):
    with pytest.raises(ai_accounts.AccountError, match="Add one"):
        ai_accounts.choose()


# ------------------------------------------------------------------ the tools and how Zuvo finds them


def test_ask_tool_names_who_answered(site):
    ai_accounts.add("claude", "Work Claude")
    r = ai_accounts_tools.ask_ai_account("What is 2+2?", account="claude")
    assert r.ok and r.text.startswith("Work Claude (Claude) answered:") and "What is 2+2?" in r.text


def test_tools_fail_softly_without_accounts(site):
    assert "No AI accounts yet" in ai_accounts_tools.ai_accounts_list().text
    assert not ai_accounts_tools.read_ai_account("claude").ok


def test_another_ais_answer_is_outside_content():
    from app.tools import REGISTRY, load_all

    load_all()
    assert guard.is_untrusted(REGISTRY["ask_ai_account"]) and guard.is_untrusted(REGISTRY["read_ai_account"])
    assert not REGISTRY["ask_ai_account"].ui_thread  # no mouse or keyboard: background jobs can use it


@pytest.mark.parametrize("said", ["ask Claude to review my resume", "get a second opinion on this plan",
                                  "what did ChatGPT say", "use my Gemini account for this"])
def test_the_tools_switch_on_from_the_users_words(said):
    import re

    assert any(g == "ai_accounts" and re.search(p, said.lower()) for p, g in toolsets._KEYWORDS)


def test_the_hud_actions_are_allowed():
    from app import schemas

    import typing

    allowed = next(typing.get_args(v) for v in vars(schemas).values() if "hotpatch_check" in typing.get_args(v))
    for name in ("ai_account_add", "ai_account_ask", "ai_account_open", "ai_account_rule", "ai_accounts_refresh"):
        assert name in allowed
