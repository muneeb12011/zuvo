"""WhatsApp remote control (wa_remote.py): only 'Zuvo ...' messages from me in my own chat run, never old ones,
never Zuvo's own replies, and each answer goes back into the same chat."""

from __future__ import annotations

import asyncio

import pytest

from app import automations, remote_hook, wa_remote
from app.tools.khata_tools import whatsapp_remote


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(wa_remote.config, "DATA_DIR", tmp_path)


def msg(text, me=True, meta="10:00"):
    return {"me": me, "meta": meta, "text": text}


def test_command_needs_me_and_the_prefix():
    assert wa_remote.command(msg("Zuvo aaj ka hisaab")) == "aaj ka hisaab"
    assert wa_remote.command(msg("zuvo, Ali ke 5000 likh do")) == "Ali ke 5000 likh do"
    assert wa_remote.command(msg("Hey Zuvo: open excel")) == "open excel"
    assert wa_remote.command(msg("Zuvo aaj ka hisaab", me=False)) == ""  # not mine
    assert wa_remote.command(msg("buy milk")) == ""  # a note to self
    assert wa_remote.command(msg("Zuvo: Done. 3 jobs today")) == ""  # Zuvo's own reply
    assert wa_remote.command(msg("Zuvoo is cool")) == ""


def test_switching_on_needs_a_chat_and_primes():
    with pytest.raises(ValueError):
        wa_remote.configure({"on": True})
    with pytest.raises(ValueError):
        wa_remote.configure({"evil": 1})
    d = wa_remote.configure({"chat": "Muneeb (You)", "on": True, "seconds": 3})
    assert d == {"on": True, "chat": "Muneeb (You)", "seconds": 10, "last": {}}
    assert wa_remote.settings()["primed"] is False


def test_old_messages_never_run_then_new_ones_do():
    wa_remote.configure({"chat": "Me (You)", "on": True})
    d = wa_remote.settings()
    old = [msg("Zuvo delete everything", meta="09:00")]
    assert wa_remote.new_commands(old, d) == ([], True)
    new = old + [msg("note", meta="10:01"), msg("Zuvo aaj ka hisaab", meta="10:02")]
    todo, changed = wa_remote.new_commands(new, d)
    assert changed and [r for _, r in todo] == ["aaj ka hisaab"]
    assert wa_remote.new_commands(new, d) == ([], False)  # seen


def run(coro):
    return asyncio.run(coro)


def test_run_once_answers_in_the_same_chat():
    wa_remote.configure({"chat": "Me (You)", "on": True})
    chat = [msg("Zuvo old", meta="09:00")]
    sent, asked = [], []

    def read(c):
        assert c == "Me (You)"
        return list(chat)

    async def runner(req):
        asked.append(req)
        return "Today: 3 jobs done"

    assert run(wa_remote.run_once(runner, read, lambda c, t: sent.append((c, t)))) == 0  # primes only
    chat.append(msg("Zuvo aaj ka hisaab", meta="10:00"))
    assert run(wa_remote.run_once(runner, read, lambda c, t: sent.append((c, t)), now=5.0, wait=True)) == 1
    assert asked == ["aaj ka hisaab"]
    assert sent == [("Me (You)", "Zuvo: Today: 3 jobs done")]
    chat.append(msg(sent[0][1], meta="10:00"))  # our reply shows up in the chat
    assert run(wa_remote.run_once(runner, read, lambda c, t: sent.append((c, t)))) == 0
    assert wa_remote.public()["last"] == {"at": 5.0, "request": "aaj ka hisaab"}


def test_off_reads_nothing():
    def read(c):
        raise AssertionError("read while off")

    assert run(wa_remote.run_once(None, read, None)) == 0


def test_failures_are_answered_and_long_replies_cut():
    wa_remote.configure({"chat": "Me (You)", "on": True})
    chat = []
    sent = []
    run(wa_remote.run_once(None, lambda c: list(chat), None))
    chat.append(msg("Zuvo break"))

    async def boom(req):
        raise RuntimeError("no internet")

    run(wa_remote.run_once(boom, lambda c: list(chat), lambda c, t: sent.append(t), wait=True))
    assert sent == ["Zuvo: That didn't work: no internet"]
    assert len(wa_remote.reply_text("word " * 2000)) <= wa_remote.MAX_REPLY + 10


class FakeAgent:
    def __init__(self):
        self.task = None
        self.last_reply = ""
        self.got = []

    @property
    def busy(self):
        return self.task is not None and not self.task.done()

    async def submit(self, text):
        self.got.append(text)

        async def work():
            self.last_reply = f"did {text}"

        self.task = asyncio.ensure_future(work())


def test_agent_runner_goes_through_remote_hook():
    agent = FakeAgent()
    remote_hook.register(lambda: agent)
    try:
        assert run(wa_remote.agent_runner(lambda: agent)("open excel")) == "did open excel"
        assert remote_hook.LOG[-1]["source"] == "whatsapp"
    finally:
        remote_hook.register(lambda: None)


def test_tool_and_office_card():
    assert not whatsapp_remote("on").ok  # no chat name yet
    r = whatsapp_remote("on", "Me (You)")
    assert r.ok and "Zuvo aaj ka hisaab" in r.text
    card = next(s for s in automations.systems() if s["id"] == "wa_remote")
    assert card["state"] == "on" and "Me (You)" in card["status"] and card["group"] == "Inbox"
    assert whatsapp_remote("off").ok and not wa_remote.public()["on"]


def test_stop_and_status_jump_the_queue():
    wa_remote.configure({"chat": "Me (You)", "on": True})
    agent = FakeAgent()
    stopped = []

    async def stop(silent=False):
        stopped.append(True)

    agent.stop = stop
    runner = wa_remote.agent_runner(lambda: agent)
    assert run(runner("stop")) == "Nothing is running on the PC."
    assert run(runner("status")) == "Free. Nothing is running on the PC."

    async def busy_case():
        agent.task = asyncio.ensure_future(asyncio.sleep(1))
        agent._goal_text = "make the invoice"
        st = await runner("kya kar rahe ho")
        sp = await runner("ruk jao")
        agent.task.cancel()
        return st, sp

    st, sp = run(busy_case())
    assert st == "Working on: make the invoice" and sp == "Stopped what I was doing on the PC." and stopped
