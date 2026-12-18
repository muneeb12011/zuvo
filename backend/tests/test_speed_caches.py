"""The prompt's speed caches: they skip repeated work but never serve stale answers."""

import time

from app import db, learning, memory


def test_memory_store_schema_is_set_up_once_per_file(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "m.db")
    monkeypatch.setattr(memory, "_ready", set())
    calls = []
    real = memory._fts_available
    monkeypatch.setattr(memory, "_fts_available", lambda c: calls.append(1) or real(c))
    for _ in range(3):
        memory.get_conn().close()
    assert len(calls) == 1
    memory.kv_set("k", "v")
    assert memory.kv_get("k") == "v"
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "other.db")  # another store is set up on its own
    memory.get_conn().close()
    assert len(calls) == 2


def test_habit_scan_is_reused_until_a_run_is_added(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "a.db")
    monkeypatch.setattr(learning, "_scan_cache", {})
    db.end_run(db.start_run("make the daily sales report"))
    now = time.time()
    first = learning._goal_days(now)
    assert learning._goal_days(now + 5)[0] is first[0]  # cached
    db.end_run(db.start_run("send the price list to bilal"))
    days, _ = learning._goal_days(now + 6)
    assert "send the price list to bilal" in days  # a new run is seen at once
    assert learning._goal_days(now + 120)[0] is not days  # and nothing is kept past a minute
