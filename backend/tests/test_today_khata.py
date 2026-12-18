"""Khata by voice, the Today screen (aaj ka hisaab), the speed badge on learned tasks, and Urdu teach mode."""

from __future__ import annotations

import time
import typing
from decimal import Decimal

import pytest

from app import fastpath, khata, languages, ledger, receipts, schemas, skills


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(khata.config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(receipts, "_dir", lambda: (tmp_path / "receipts").mkdir(exist_ok=True) or tmp_path / "receipts")
    monkeypatch.setattr(skills, "DB_PATH", tmp_path / "skills.db")
    monkeypatch.setattr(languages, "reply_language", lambda: "en")
    monkeypatch.delenv("JARVIS_HOURLY_RATE", raising=False)
    return tmp_path


@pytest.mark.parametrize("raw,want", [(5000, "5000"), ("5,000", "5000"), ("Rs 5,000", "5000"), ("5k", "5000"),
                                      ("2.5 lakh", "250000"), ("5 hazar", "5000"), ("۵۰۰۰", "5000"), ("12.50", "12.50")])
def test_amounts_people_say(raw, want):
    assert khata.amount(raw) == Decimal(want)


@pytest.mark.parametrize("raw", ["", "abc", "0", "-5", "5 apples"])
def test_bad_amounts_are_refused(raw):
    with pytest.raises(ValueError):
        khata.amount(raw)


def test_udhaar_payments_and_balances():
    khata.add("Ali Traders", "5000", "gave")
    khata.add("ali", "2,000", "got")  # 'ali' finds 'Ali Traders' (the only match)
    khata.add("Sara", "1500", "gave", phone="0300-1234567")
    rows = khata.owed()
    assert [(r["name"], r["owed"]) for r in rows] == [("Ali Traders", Decimal(3000)), ("Sara", Decimal(1500))]
    assert rows[1]["phone"] == "03001234567"
    assert khata.total_owed() == Decimal(4500)
    assert "3,000 baqi" in khata.statement("ali")
    assert "2 people owe" in khata.summary_text()


def test_undo_takes_back_only_the_last_entry():
    khata.add("Ali", "5000", "gave", now=1)
    khata.add("Ali", "1000", "got", now=2)
    assert "payment" in khata.undo_last("Ali")
    assert khata.owed()[0]["owed"] == Decimal(5000)
    assert "No khata" in khata.undo_last("Nobody")


def test_reminders_carry_amount_and_date_and_follow_language():
    khata.add("Ali", "5000", "gave")
    row = khata.owed()[0]
    en = khata.reminder(row, urdu=False, today=time.mktime((2026, 12, 18, 12, 0, 0, 0, 0, -1)))
    assert "5,000" in en and "18 Dec" in en
    ur = khata.reminder(row, urdu=True)
    assert any("\u0600" <= c <= "\u06ff" for c in ur) and "5,000" in ur


def test_khata_tools():
    from app.tools import khata_tools

    assert khata_tools.khata_tool("gave", "Ali", "5k").ok
    assert "owes" in khata_tools.khata_tool("got", "Ali", "1000").text
    assert not khata_tools.khata_tool("gave", "", "").ok
    rem = khata_tools.khata_remind()
    assert rem.ok and "whatsapp_send" in rem.text and "4,000" in rem.text
    assert "Nobody to remind" in khata_tools.khata_remind(name="Sara").text


@pytest.mark.parametrize("text,intent", [
    ("Ali ke 5000 likh do", "khata_gave"), ("ali bhai ke 5,000 udhaar likh do", "khata_gave"),
    ("Ali ne 2000 de diye", "khata_got"), ("mujhe dikhao", "teach"), ("watch me", "teach"),
    ("main dikhata hoon invoice kaise banate hain", "teach"),
])
def test_voice_commands_skip_the_model(text, intent):
    assert fastpath.classify(text)[0] == intent


def test_khata_route_and_no_false_matches(monkeypatch):
    from app import experience

    monkeypatch.setattr(experience, "failed_before", lambda tool, args: False)
    plan = fastpath.route("Ali ke 5,000 likh do")
    assert plan["steps"] == [{"tool": "khata", "args": {"action": "gave", "name": "Ali", "amount": "5,000"}}]
    assert fastpath.classify("Ali ke 5000 likh do aur Sara ke 200") is None
    assert fastpath.classify("done") is None  # only means "stop watching" while recording


def test_speed_badge():
    s = skills.save("monthly report", [{"kind": "keys", "keys": ["ctrl", "s"]}])
    assert skills.speed_line(s) == ""
    skills.set_first_seconds(s.id, 48)
    skills._mark_run(s.id, True, "", 6.2)
    s = skills.find(s.id)
    assert skills.speed_line(s) == "First time 48 s, now 6 s"
    assert s.public()["speed"] == "First time 48 s, now 6 s"


def test_manual_time_estimate():
    steps = [{"tool": "excel_build", "ok": True, "mutates": True}, {"tool": "click", "ok": True, "screen": True},
             {"tool": "screenshot", "ok": True, "screen": True}, {"tool": "excel_build", "ok": False, "mutates": True},
             {"tool": "read_file", "ok": True}]
    assert receipts.manual_seconds(steps) == 904


def test_today_ledger_counts_todays_jobs_and_time_saved():
    now = time.time()
    r = receipts.build(1, "make the invoice for Ali", "completed", 12, [{"tool": "make_sales_document", "ok": True, "mutates": True}])
    receipts.save(r)
    old = receipts.build(2, "yesterday's job", "completed", 5, [{"tool": "excel_build", "ok": True, "mutates": True}])
    old["ts"] = now - 3 * 86400
    receipts.save(old)
    khata.add("Ali", "5000", "gave")
    d = ledger.today(now)
    assert d["done_count"] == 1 and d["done"][0]["goal"] == "make the invoice for Ali"
    assert d["saved_minutes"] == 10 and d["saved_worth"] == ""
    assert d["money"]["owed_khata"] == "5000" and d["money"]["khata_people"] == 1
    assert "hourly rate" in ledger.text(d)
    ledger.set_hourly_rate("1,200")
    d = ledger.today(now)
    assert d["saved_worth"] == "200" and "worth" in ledger.text(d)


def test_ledger_survives_broken_readers(monkeypatch):
    monkeypatch.setattr(receipts, "recent", lambda n=30: 1 / 0)
    d = ledger.today()
    assert d["done_count"] == 0 and isinstance(d["waiting"], list)


def test_todays_ledger_tool_opens_the_screen():
    from app.tools import khata_tools

    res = khata_tools.todays_ledger(hourly_rate="1500")
    assert res.ok and "1,500" in res.text and res.ui["type"] == "ledger" and res.ui["open"]
    assert {"ledger_get", "ledger_rate"} <= set(typing.get_args(schemas.HUD_ACTIONS))


def test_a_skill_from_a_work_pack_asks_on_its_first_run():
    from app import autonomy

    s = skills.save("price list", [{"kind": "wait", "seconds": 1}], source="pack")
    r = skills.approval_reason(s, {})
    assert isinstance(r, autonomy.HardConfirm) and "imported skill 'price list'" in str(r)
    own = skills.save("my list", [{"kind": "wait", "seconds": 1}])
    assert skills.approval_reason(own, {}) is None
