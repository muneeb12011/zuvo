"""Lead hunts end to end: profile, count, the .zuvoleads file, exports, stages and reply tracking."""

from __future__ import annotations

import json
import typing
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import leadbook, leads, save_places


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(leads, "DB_PATH", tmp_path / "leads.db")
    monkeypatch.setattr(leads.config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(save_places, "get", lambda kind: tmp_path / "exports")
    monkeypatch.delenv("JARVIS_LEADS_PER_HUNT", raising=False)
    return tmp_path


def _ready():
    leads.save_profile("React websites for shops", "react, shopify, landing page")


def _finder(n_leads):
    def find(queries=None, limit=15):
        ids = [leads.add_manual(f"Need a React dev #{i}", f"Shop {i}", f"https://example.com/{i}",
                                email=f"owner{i}@shop{i}.com") for i in range(n_leads)]
        return {"ok": True, "added": n_leads, "leads": [leads.get_lead(i) for i in ids][:limit], "notes": ["searched"]}
    return find


def test_count_defaults_to_15_and_is_capped(monkeypatch):
    assert leadbook.how_many(None) == 15 and leadbook.how_many(0) == 15
    assert leadbook.how_many(7) == 7 and leadbook.how_many(500) == leadbook.HUNT_MAX
    monkeypatch.setenv("JARVIS_LEADS_PER_HUNT", "12")
    assert leadbook.how_many(None) == 12


def test_no_profile_says_what_is_missing(monkeypatch):
    from app import fit

    monkeypatch.setattr(fit, "load_want", lambda: fit.Want(goal="", work_mode="", location="", offer="", keywords=[],
                                                            avoid=[], countries=[]))
    monkeypatch.setattr(leadbook, "want_summary", lambda: {"offer": "", "keywords": []})
    res = leadbook.hunt(10, finder=_finder(3))
    assert not res["ok"] and res["need_profile"] and "what you offer" in res["message"]


def test_profile_is_filled_from_the_personal_profile_once(monkeypatch):
    monkeypatch.setattr(leadbook, "want_summary", lambda: {"offer": "Python automation", "keywords": ["python", "scraping"]})
    ok, _ = leadbook.ensure_profile()
    assert ok and leads.load_profile().offer == "Python automation"


def test_hunt_writes_a_zuvo_leads_file_with_the_asked_number(isolated):
    _ready()
    res = leadbook.hunt(5, finder=_finder(8))
    assert res["ok"] and res["found"] == 5 and res["asked"] == 5
    book = res["book"]
    raw = json.loads(leadbook.path_of(book["id"]).read_text(encoding="utf-8"))
    assert raw["format"] == "zuvo.leads" and raw["version"] == 1 and len(raw["leads"]) == 5
    assert all(i["stage"] == "found" and i["history"] for i in raw["leads"])
    assert leadbook.load(book["id"])["id"] == book["id"]
    assert leadbook.latest()["id"] == book["id"]


def test_foreign_or_newer_files_are_refused(isolated):
    bad = isolated / "x.zuvoleads"
    bad.write_text(json.dumps({"format": "other", "leads": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="isn't a Zuvo leads file"):
        leadbook.load(bad)
    bad.write_text(json.dumps({"format": "zuvo.leads", "version": 99, "leads": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="newer Zuvo"):
        leadbook.load(bad)
    with pytest.raises(ValueError):
        leadbook.path_of("../../etc/passwd")


def test_stages_flow_into_counts_and_the_file():
    _ready()
    book = leadbook.hunt(4, finder=_finder(4))["book"]
    ids = [i["id"] for i in book["leads"]]
    assert leadbook.set_stage(ids[0], "sent").endswith("sent.")
    assert leadbook.set_stage(ids[1], "Applied").endswith("applied.")
    assert leadbook.set_stage(ids[2], "in review").endswith("in review.")
    assert "isn't a stage" in leadbook.set_stage(ids[3], "maybe")
    c = leadbook.counts(leadbook.load(book["id"]))
    assert (c["sent"], c["applied"], c["in_review"], c["found"], c["contacted"]) == (1, 1, 1, 1, 2)
    assert "1 sent" in leadbook.summary_text(leadbook.load(book["id"]))


def test_replies_are_found_from_the_lead_address_only():
    _ready()
    book = leadbook.hunt(3, finder=_finder(3))["book"]
    a, b, _ = (i["id"] for i in book["leads"])
    leadbook.set_stage(a, "sent")
    leadbook.set_stage(b, "applied")
    book = leadbook.refresh(leadbook.load(book["id"]))
    asked = []

    def mailbox(addr, days):
        asked.append(addr)
        return addr == "owner0@shop0.com"

    r = leadbook.check_replies(book, checks=[mailbox])
    assert r["replied"] == [a] and r["checked"] == 2
    assert "owner2@shop2.com" not in asked  # never contacted: not looked up
    assert leadbook.load(book["id"])["leads"][0]["stage"] == "replied"
    assert leads.get_lead(a)["status"] == "replied"


def test_no_mailbox_says_how_to_connect_one():
    _ready()
    book = leadbook.hunt(1, finder=_finder(1))["book"]
    leadbook.set_stage(book["leads"][0]["id"], "sent")

    def none(addr, days):
        raise LookupError("gmail")

    r = leadbook.check_replies(leadbook.refresh(leadbook.load(book["id"])), checks=[none])
    assert not r["replied"] and "Connect Gmail" in r["note"]


def test_pdf_and_excel_exports(isolated):
    pytest.importorskip("reportlab")
    openpyxl = pytest.importorskip("openpyxl")
    _ready()
    book = leadbook.hunt(6, finder=_finder(6))["book"]
    leadbook.set_stage(book["leads"][0]["id"], "replied")
    book = leadbook.refresh(leadbook.load(book["id"]))
    pdf = leadbook.export(book, "pdf")
    assert pdf["ok"] and Path(pdf["where"]).read_bytes()[:4] == b"%PDF"
    xl = leadbook.export(book, "xlsx")
    assert xl["ok"] and xl["kind"] == "excel"
    wb = openpyxl.load_workbook(xl["where"])
    ws = wb["Leads"]
    assert ws["A4"].value == "Fit" and ws.max_row == 4 + 6 and ws.freeze_panes == "B5"
    assert ws["F5"].value == "Replied" and ws.data_validations.dataValidation
    assert wb["Summary"]["B2"].value.startswith("=COUNTIF(")
    assert leadbook.load(book["id"])["exports"].keys() >= {"pdf", "excel"}


def test_google_sheet_export_is_formatted():
    _ready()
    book = leadbook.hunt(2, finder=_finder(2))["book"]
    calls = []
    api = SimpleNamespace(
        post=lambda url, body: calls.append(("post", url, body)) or {
            "spreadsheetId": "abc", "spreadsheetUrl": "https://docs.google.com/spreadsheets/d/abc",
            "sheets": [{"properties": {"sheetId": 0}}]},
        put=lambda url, body, params=None: calls.append(("put", url, body)))
    conn = SimpleNamespace(connected=lambda: True, api=api)
    url = leadbook.export_google_sheet(book, conn)
    assert url.endswith("/abc")
    put = next(c for c in calls if c[0] == "put")
    assert put[2]["values"][0][0] == "Fit" and len(put[2]["values"]) == 3
    fmt = next(c for c in calls if c[1].endswith(":batchUpdate"))[2]["requests"]
    kinds = {next(iter(r)) for r in fmt}
    assert {"setDataValidation", "addConditionalFormatRule", "updateSheetProperties", "addBanding"} <= kinds
    with pytest.raises(LookupError):
        leadbook.export_google_sheet(book, SimpleNamespace(connected=lambda: False))


def test_tools_end_to_end(monkeypatch):
    pytest.importorskip("reportlab")
    from app.tools import leadbook_tools

    _ready()
    monkeypatch.setattr(leadbook.leads, "find", _finder(3))
    res = leadbook_tools.hunt_leads(count=3)
    assert res.ok and "Found 3 leads" in res.text and "Saved as pdf" in res.text
    assert res.ui["type"] == "leads_hunt" and res.ui["hunt"]["counts"]["total"] == 3
    lid = res.ui["hunt"]["leads"][0]["id"]
    assert leadbook_tools.set_lead_stage(lid, "sent").ok
    tr = leadbook_tools.lead_tracker(check_replies=False)
    assert tr.ok and "1 sent" in tr.text


def test_office_page_leads_card_shows_the_last_hunt():
    from app import automations, schemas

    systems = automations.systems(snap={"hunt": {"total": 15, "contacted": 4, "replied": 1, "won": 1}})
    card = next(s for s in systems if s["id"] == "leads")
    assert card["status"] == "Last hunt: 15 leads · 4 contacted · 2 replied"
    assert any("hunt_leads" in st["say"] for st in card["starts"]) and any("lead_tracker" in st["say"] for st in card["starts"])
    assert "leads_export" in typing.get_args(schemas.HUD_ACTIONS)
