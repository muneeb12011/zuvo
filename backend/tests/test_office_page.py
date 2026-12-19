"""The Office & Automation page (automations.py), the one-paste Google Sheet tool, the phone's same-Wi-Fi check
(phone_net.py) and the send-check that no longer fires in sheets and documents."""

import json

import pytest

from app import automations, phone_net, toolsets
from app.tools import REGISTRY, load_all, sheets_tools
from app.tools import screen as screen_tools


@pytest.fixture(autouse=True)
def tools():
    load_all()


SNAP = {"business": {}, "autopilot": {"on": False, "whatsapp": False, "folders": ["downloads"]}, "drafts": 0,
        "staff": 0, "apps": [], "places": False}


def test_every_system_has_starts_and_a_known_group():
    systems = automations.systems(SNAP)
    assert len(systems) == 14 and len({s["id"] for s in systems}) == 14
    for s in systems:
        assert s["group"] in automations.GROUPS and s["starts"] and s["blurb"]
        assert s["state"] in ("ready", "setup", "on", "off")


def test_missing_setup_is_named_once_it_exists_it_goes():
    by = {s["id"]: s for s in automations.systems(SNAP)}
    assert by["invoices"]["state"] == "setup" and "company name" in by["invoices"]["setup"]
    assert by["payroll"]["state"] == "setup" and by["entry"]["state"] == "setup"
    assert by["whatsapp"]["state"] == "off"
    ready = dict(SNAP, business={"company": "Acme Traders"}, staff=4, apps=[{"name": "SalesPro"}],
                 autopilot={"on": True, "whatsapp": True, "whatsapp_minutes": 15, "folders": ["downloads"]}, drafts=2)
    by = {s["id"]: s for s in automations.systems(ready)}
    assert by["invoices"]["state"] == "ready" and by["invoices"]["status"] == "For Acme Traders" and not by["invoices"]["setup"]
    assert by["payroll"]["status"] == "4 staff" and by["entry"]["status"] == "1 program learned"
    assert by["whatsapp"]["state"] == "on" and "15 min" in by["whatsapp"]["status"] and "2 drafts" in by["whatsapp"]["status"]
    assert by["bank"]["state"] == "on" and "downloads" in by["bank"]["status"]


def test_payload_survives_broken_modules(monkeypatch):
    def boom():
        raise RuntimeError("no data dir")

    for name in ("_business", "_autopilot", "_drafts", "_staff", "_apps", "_places", "_playbooks", "_batches", "_log", "_remote", "_relab", "_ais"):
        monkeypatch.setattr(automations, name, boom)
    p = automations.payload()
    assert p["type"] == "automations" and len(p["systems"]) == 14 and p["playbooks"] == [] and p["autopilot"]["log"] == []


def test_autopilot_set_only_takes_the_page_switches(monkeypatch):
    seen = {}
    from app.smallbiz import autopilot

    monkeypatch.setattr(autopilot, "configure", lambda c: seen.update(c) or c)
    automations.set_autopilot({"on": 1, "whatsapp_minutes": 1})
    assert seen == {"on": True, "whatsapp_minutes": 3}
    with pytest.raises(ValueError):
        automations.set_autopilot({"folders": ["C:/"]})


# ------------------------------------------------------------------ Google Sheets in one paste

class _Fake:
    def __init__(self, titles):
        self.titles, self.keys, self.copied, self.opened = list(titles), [], "", ""

    def title(self):
        return self.titles.pop(0) if len(self.titles) > 1 else self.titles[0]


@pytest.fixture
def sheet(monkeypatch):
    f = _Fake(["New Tab - Google Chrome", "Untitled spreadsheet - Google Sheets - Google Chrome"])
    monkeypatch.setattr(sheets_tools, "SLEEP", lambda s: None)
    monkeypatch.setattr(sheets_tools, "TITLE", f.title)
    monkeypatch.setattr(sheets_tools, "COPY", lambda t: setattr(f, "copied", t))
    monkeypatch.setattr(sheets_tools, "KEYS", lambda k: f.keys.append("+".join(k)))
    monkeypatch.setattr(sheets_tools, "OPEN", lambda u: setattr(f, "opened", u) or f"Opened {u}")
    return f


def test_rows_go_in_with_one_paste_and_a_bold_header(sheet):
    r = sheets_tools.open_in_google_sheets(rows=[{"company": "Acme", "message": "Hi,\nwe build\tapps"}, {"company": "Beta", "email": "a@b.co"}])
    assert r.ok and sheet.opened == "https://sheets.new"
    assert sheet.copied == "company\tmessage\temail\nAcme\tHi, we build apps\t\nBeta\t\ta@b.co"
    assert sheet.keys[0] == "ctrl+v" and "ctrl+b" in sheet.keys
    assert "2 rows" in r.text


def test_a_csv_file_goes_in_too(sheet, tmp_path):
    p = tmp_path / "leads.csv"
    p.write_text("name,score\nAcme,83\n", encoding="utf-8")
    r = sheets_tools.open_in_google_sheets(source=str(p))
    assert r.ok and sheet.copied == "name\tscore\nAcme\t83"


def test_it_waits_for_the_sheet_and_gives_up_cleanly(monkeypatch, sheet):
    monkeypatch.setattr(sheets_tools, "TITLE", lambda: "New Tab - Google Chrome")
    r = sheets_tools.open_in_google_sheets(rows=[["a"]])
    assert not r.ok and "didn't finish opening" in r.text and sheet.copied == ""


def test_nothing_to_paste_is_refused(sheet):
    assert not sheets_tools.open_in_google_sheets().ok


def test_the_tool_is_routed_by_words_and_by_name():
    known = set(toolsets.available_groups(REGISTRY))
    g = toolsets.group_of(REGISTRY["open_in_google_sheets"])
    assert g in toolsets.keyword_groups("put this in google sheets", known)
    assert g in toolsets.named_tool_groups("use open_in_google_sheets for it", REGISTRY)
    assert toolsets.named_tool_groups("use not_a_real_tool", REGISTRY) == set()


# ------------------------------------------------------------------ no "NOT sent" inside sheets and documents

def test_enter_in_a_sheet_is_not_a_failed_send(monkeypatch):
    from app import uia

    monkeypatch.setattr(uia, "focused_value", lambda: "hello there")
    monkeypatch.setattr(uia, "foreground_title", lambda: "leads - Google Sheets - Google Chrome")
    out = screen_tools.send_check("hello there", "hello there", wait=0)
    assert "still-in-box" not in out and "sheet or document" in out
    monkeypatch.setattr(uia, "foreground_title", lambda: "WhatsApp - Google Chrome")
    assert "still-in-box" in screen_tools.send_check("hello there", "hello there", wait=0)


# ------------------------------------------------------------------ phone on the same Wi-Fi

def _ps(answer: dict, code: int = 0):
    calls = []

    def run(args, timeout=20.0):
        calls.append(args)
        return code, json.dumps(answer)

    return run, calls


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(phone_net, "WINDOWS", True)
    from app import mobile

    monkeypatch.setattr(mobile.GATEWAY, "_task", type("T", (), {"done": lambda self: False})())
    monkeypatch.setattr(mobile, "lan_addresses", lambda: [{"ip": "192.168.1.5", "kind": "lan", "iface": "Wi-Fi"}])


def _item(res, key):
    return next(i for i in res["items"] if i["key"] == key)


def test_a_block_rule_is_found_and_named(monkeypatch, windows):
    run, _ = _ps({"profiles": {"alias": "Wi-Fi", "name": "Home", "category": "Public"},
                  "firewall": [{"name": "Public", "on": True}], "block": ["python.exe"], "ours": []})
    monkeypatch.setattr(phone_net, "RUN", run)
    res = phone_net.check()
    fw = _item(res, "firewall")
    assert not res["ready"] and not fw["ok"] and "BLOCKING" in fw["fix"] and fw["auto"]
    assert "Public" in _item(res, "public")["label"]
    assert any("guest" in t for t in res["tips"])


def test_our_rule_and_no_block_is_ready(monkeypatch, windows):
    from app import mobile

    monkeypatch.setattr(mobile.GATEWAY, "_tls_task", type("T", (), {"done": lambda self: False})())
    monkeypatch.setattr(mobile.GATEWAY, "tls_port", 8788)
    run, _ = _ps({"profiles": [{"alias": "Wi-Fi", "name": "Home", "category": "Private"}],
                  "firewall": [{"name": "Private", "on": True}], "block": [], "ours": ["Zuvo phone link"]})
    monkeypatch.setattr(phone_net, "RUN", run)
    res = phone_net.check()
    assert _item(res, "firewall")["ok"] and res["ready"]


def test_the_fix_asks_windows_once_and_rechecks(monkeypatch, windows):
    answers = [{"profiles": [], "firewall": [{"on": True}], "block": [], "ours": ["Zuvo phone link"]}]
    calls = []

    def run(args, timeout=20.0):
        calls.append(" ".join(args))
        return 0, json.dumps(answers[0])

    monkeypatch.setattr(phone_net, "RUN", run)
    out = phone_net.fix()
    assert out["done"] and not out["failed"]
    assert "-Verb RunAs" in calls[0]
    script = phone_net._fix_script()
    assert "Remove-NetFirewallRule" in script and "LocalSubnet,100.64.0.0/10" in script and "-Action Allow" in script
    assert "8787" in script and "8788" in script



def test_ai_accounts_card_shows_its_accounts_and_the_backup_brain():
    by = {s["id"]: s for s in automations.systems({"ais": {}})}
    card = by["ai_accounts"]
    assert card["group"] == "Your AIs" and card["state"] == "off" and card["setup_say"] == "@open:ai-accounts"
    assert "experimental" not in card["title"].lower() and [x["say"] for x in card["starts"]][1] == "@open:ai-council"
    card = {s["id"]: s for s in automations.systems({"ais": {"count": 3, "services": 2, "fallback": False}})}["ai_accounts"]
    assert card["state"] == "on" and card["status"] == "3 accounts on 2 services · backup brain off" and not card["setup"]
