"""Night shift: 'do it tonight' schedules a background job at night; the morning briefing reports how it went."""

from __future__ import annotations

import datetime as dt
import time

import pytest

from app import briefing, config, direction, jobstore, knowstore
from app.tools.automation import start_background_job


@pytest.fixture(autouse=True)
def stores(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    knowstore.use_path(tmp_path / "knowledge.db")
    direction.use_path(tmp_path / "direction.json")
    monkeypatch.delenv("JARVIS_NIGHT_HOUR", raising=False)
    yield
    knowstore.use_path(None)
    direction.use_path(None)


def test_next_night_is_tonight_at_one_am(monkeypatch):
    evening = dt.datetime(2026, 12, 18, 22, 0).timestamp()
    assert dt.datetime.fromtimestamp(jobstore.next_night(evening)) == dt.datetime(2026, 12, 19, 1, 0)
    early = dt.datetime(2026, 12, 19, 0, 30).timestamp()
    assert dt.datetime.fromtimestamp(jobstore.next_night(early)) == dt.datetime(2026, 12, 19, 1, 0)
    monkeypatch.setenv("JARVIS_NIGHT_HOUR", "3")
    assert dt.datetime.fromtimestamp(jobstore.next_night(evening)).hour == 3


def test_tonight_schedules_a_night_job():
    r = start_background_job("Compare 5 suppliers' prices and write a report", "Supplier prices", tonight=True)
    assert r.ok and "morning briefing" in r.text
    assert r.ui["title"] == "Night shift: Supplier prices" and r.ui["run_at"] > time.time() and r.ui["priority"] == 2


def test_morning_briefing_has_the_night_shift():
    since = time.time() - 10
    jobstore.put("j1", "task", "Night shift: Supplier prices")
    jobstore.set_status("j1", "done", "Report saved to Documents/Zuvo/suppliers.docx")
    jobstore.put("j2", "task", "Night shift: Clean the leads sheet")
    jobstore.set_status("j2", "failed", "The sheet was open in Excel")
    jobstore.put("j3", "task", "Daytime job")
    jobstore.set_status("j3", "done", "x")
    res = jobstore.night_results(since)
    assert [n["title"] for n in res] == ["Supplier prices", "Clean the leads sheet"]
    b = briefing.build(weather=False)
    night = b["sections"][0]
    assert night["title"] == "Night shift"
    assert night["lines"][0].startswith("Done: Supplier prices (Report saved") and night["lines"][1].startswith("Failed:")
    assert "Overnight I finished 1 of 2 jobs" in b["speech"]
