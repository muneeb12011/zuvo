"""MCP servers screen (mcp_hub.py): catalog and custom specs, keys in the vault, one-server starts, tool switches,
self-healing calls, and keys never reaching the HUD or an error message."""

import json
import sys
import time
from pathlib import Path

import pytest

from app import automations, config, integrations, mcp_hub, toolsets
from app.connectors import vault
from app.tools import REGISTRY

FAKE = str(Path(__file__).with_name("fake_mcp_server.py"))
SECRET = "sk-test-0123456789abcdef"


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIRM_LEVEL", "normal")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(integrations, "INTEGRATIONS_FILE", tmp_path / "integrations.json")
    monkeypatch.setattr(integrations, "PLUGINS_DIR", tmp_path / "plugins")
    vault.reset_cache()
    yield tmp_path
    integrations.shutdown()
    integrations._status.clear()
    integrations._stats.clear()
    for key in [k for k, t in REGISTRY.items() if t.source != "builtin"]:
        REGISTRY.pop(key)
    vault.reset_cache()


def _custom(name="fake", secret=SECRET, **extra):
    return {"name": name, "new": True, "custom": {
        "transport": "stdio", "command": sys.executable, "args": [FAKE],
        "env": [{"key": "FAKE_TOKEN", "value": secret, "secret": True}, {"key": "MODE", "value": "plain"}]}, **extra}


def _cfg(tmp):
    return json.loads((tmp / "integrations.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ building specs


def test_catalog_secret_becomes_a_vault_reference(hub):
    name, spec, secrets = mcp_hub.build({"name": "github", "catalog": "github", "values": {"token": SECRET}})
    assert name == "github" and secrets == {"token": SECRET}
    assert spec["headers"]["Authorization"] == "Bearer ${vault:mcp.github/token}"
    assert SECRET not in json.dumps(spec)
    assert spec["_catalog"] == "github" and spec["enabled"] is True


def test_catalog_required_fields_and_folders_are_checked(hub):
    with pytest.raises(mcp_hub.HubError, match="needed"):
        mcp_hub.build({"name": "notion", "catalog": "notion", "values": {}})
    with pytest.raises(mcp_hub.HubError, match="doesn't exist"):
        mcp_hub.build({"name": "files", "catalog": "files", "values": {"folder": str(hub / "nope")}})
    _, spec, _ = mcp_hub.build({"name": "files", "catalog": "files", "values": {"folder": str(hub)}})
    assert spec["args"][-1] == str(hub) and spec["_values"] == {"folder": str(hub)}


def test_optional_key_left_empty_drops_its_header(hub):
    _, spec, secrets = mcp_hub.build({"name": "context7", "catalog": "context7", "values": {}})
    assert "headers" not in spec and secrets == {}


def test_names_urls_and_the_lab_are_guarded(hub):
    for bad in ("", "Has Space", "1abc", "x" * 40):
        with pytest.raises(mcp_hub.HubError):
            mcp_hub.build(_custom(name=bad))
    with pytest.raises(mcp_hub.HubError, match="lab"):
        mcp_hub.build(_custom(name="re-lab"))
    with pytest.raises(mcp_hub.HubError, match="https"):
        mcp_hub.build({"name": "web", "custom": {"transport": "http", "url": "ftp://x"}})
    with pytest.raises(mcp_hub.HubError, match="valid"):
        mcp_hub.build({"name": "web", "custom": {"transport": "stdio", "command": "x",
                                                  "env": [{"key": "BAD KEY", "value": "1"}]}})


# ------------------------------------------------------------------ test, save, change, remove


def test_test_lists_tools_with_risk_and_saves_nothing(hub):
    res = mcp_hub.test(_custom())
    assert res["ok"], res
    risks = {t["name"]: t["risk"] for t in res["tools"]}
    assert risks == {"echo": "read", "delete_item": "changes"}
    assert res["server"] == "fake" and res["ms"] >= 0
    saved = _cfg(hub)["mcp_servers"] if (hub / "integrations.json").exists() else {}
    assert "fake" not in saved and vault.get("mcp.fake") == {}


def test_failing_server_is_reported_fast_and_scrubbed(hub):
    leak = {"name": "leaky", "custom": {
        "transport": "stdio", "command": sys.executable,
        "args": ["-c", "import os,sys; sys.stderr.write('token=' + os.environ['TOK'] + chr(10)); sys.exit(3)"],
        "env": [{"key": "TOK", "value": SECRET, "secret": True}]}}
    t0 = time.monotonic()
    res = mcp_hub.test(leak)
    assert not res["ok"] and time.monotonic() - t0 < 10  # the exit wakes the request; no 90 s timeout
    assert "exited" in res["error"] and SECRET not in res["error"] and "••••" in res["error"]
    assert res["hint"]


def test_missing_program_gets_a_plain_hint(hub):
    res = mcp_hub.test({"name": "n", "custom": {"transport": "stdio", "command": "definitely-not-a-program-xyz"}})
    assert not res["ok"] and "not found" in res["error"]
    assert "PATH" in res["hint"]
    assert "Node.js" in mcp_hub.hint_for("x: 'npx' was not found on this PC", {"command": "npx"})
    assert "refused the key" in mcp_hub.hint_for("HTTP 401 bad creds")


def test_save_starts_only_that_server_and_keeps_keys_in_the_vault(hub):
    other = mcp_hub.save(_custom(name="other", secret="other-secret-value"))
    assert other["entry"]["status"] == "connected"
    other_client = integrations._clients["other"]

    res = mcp_hub.save(_custom())
    assert res["entry"]["status"] == "connected" and res["entry"]["tools"] == 2
    assert integrations._clients["other"] is other_client  # untouched: no full reload
    assert {"fake_echo", "fake_delete_item", "other_echo"} <= set(REGISTRY)

    spec = _cfg(hub)["mcp_servers"]["fake"]
    assert spec["env"]["FAKE_TOKEN"] == "${vault:mcp.fake/FAKE_TOKEN}" and spec["env"]["MODE"] == "plain"
    assert SECRET not in (hub / "integrations.json").read_text(encoding="utf-8")
    assert vault.get("mcp.fake") == {"FAKE_TOKEN": SECRET}
    assert REGISTRY["fake_echo"].func(text="hi").text == "echo: hi"

    with pytest.raises(mcp_hub.HubError, match="already"):
        mcp_hub.save(_custom())


def test_editing_with_an_empty_secret_keeps_the_saved_one(hub):
    mcp_hub.save(_custom())
    mcp_hub.set_tool("fake", "delete_item", False)
    edit = _custom(secret="")
    edit.pop("new")
    mcp_hub.save(edit)
    assert vault.get("mcp.fake") == {"FAKE_TOKEN": SECRET}
    assert _cfg(hub)["mcp_servers"]["fake"]["disabled_tools"] == ["delete_item"]  # survives the edit
    bad = _custom(name="fresh", secret="")
    with pytest.raises(mcp_hub.HubError, match="needs a value"):
        mcp_hub.save(bad)


def test_tool_switch_and_confirm_mode_apply_without_a_restart(hub):
    mcp_hub.save(_custom())
    client = integrations._clients["fake"]
    assert REGISTRY["fake_delete_item"].confirm is not None and REGISTRY["fake_echo"].confirm is None

    assert mcp_hub.set_tool("fake", "delete_item", False) == 1
    assert "fake_delete_item" not in REGISTRY
    mcp_hub.set_confirm("fake", "always")
    assert REGISTRY["fake_echo"].confirm is not None
    mcp_hub.set_confirm("fake", "never")
    assert REGISTRY["fake_echo"].confirm is None
    mcp_hub.set_tool("fake", "delete_item", True)
    assert "fake_delete_item" in REGISTRY and "disabled_tools" not in _cfg(hub)["mcp_servers"]["fake"]
    assert integrations._clients["fake"] is client


def test_switch_off_on_and_remove(hub):
    mcp_hub.save(_custom())
    mcp_hub.set_enabled("fake", False)
    assert "fake_echo" not in REGISTRY and "fake" not in integrations._clients
    assert next(s for s in integrations.current_status() if s["name"] == "fake")["status"] == "disabled"
    mcp_hub.set_enabled("fake", True)
    assert "fake_echo" in REGISTRY
    mcp_hub.remove("fake")
    assert "fake" not in _cfg(hub)["mcp_servers"] and vault.get("mcp.fake") == {}
    assert "fake_echo" not in REGISTRY and not [s for s in integrations.current_status() if s["name"] == "fake"]
    with pytest.raises(mcp_hub.HubError):
        mcp_hub.remove("re-lab")


def test_a_crashed_server_is_restarted_on_its_next_call(hub):
    mcp_hub.save(_custom())
    integrations._clients["fake"].proc.kill()
    integrations._clients["fake"].proc.wait(5)
    out = REGISTRY["fake_echo"].func(text="again")
    assert out.ok and out.text == "echo: again"
    st = integrations.stats("fake")
    assert st["restarts"] == 1 and st["calls"] == 1 and st["errors"] == 0


def test_view_shows_hints_never_keys(hub):
    mcp_hub.save(_custom())
    mcp_hub.set_tool("fake", "delete_item", False)
    v = mcp_hub.view()
    assert SECRET not in json.dumps(v)
    row = next(r for r in v["servers"] if r["name"] == "fake")
    assert row["status"] == "connected" and row["secrets"] == [{"key": "FAKE_TOKEN", "hint": "••••cdef"}]
    assert {t["name"]: t["on"] for t in row["tools_list"]} == {"echo": True, "delete_item": False}
    assert row["custom"]["env"][0] == {"key": "FAKE_TOKEN", "value": "", "secret": True}
    assert [c["id"] for c in v["catalog"]][:1] == ["github"] and set(v["runtimes"]) == {"node", "uv", "docker"}


def test_lab_row_is_managed_and_hand_written_entries_match_the_catalog(hub):
    (hub / "integrations.json").write_text(json.dumps({"mcp_servers": {
        "re-lab": {"command": sys.executable, "args": [FAKE], "enabled": False},
        "github": {"enabled": False, "url": "https://api.githubcopilot.com/mcp/",
                   "headers": {"Authorization": "Bearer ${GITHUB_TOKEN}"}}}}), encoding="utf-8")
    v = mcp_hub.view()
    lab = next(r for r in v["servers"] if r["name"] == "re-lab")
    assert lab["managed"] and v["servers"][0]["name"] == "re-lab"
    assert next(c for c in v["catalog"] if c["id"] == "github")["installed"] == "github"
    gh = next(r for r in v["servers"] if r["name"] == "github")
    assert "$GITHUB_TOKEN" in gh["custom"]["headers"][0]["value"] or gh["custom"]["headers"][0]["value"]


def test_about_line_reaches_enable_tools_and_the_office_card(hub):
    mcp_hub.save({"name": "fake", "new": True, "custom": {"transport": "stdio", "command": sys.executable,
                                                           "args": [FAKE], "about": "echo things back"}})
    groups = toolsets.available_groups(REGISTRY)
    meta = toolsets.meta_spec(groups, set())
    assert "- mcp:fake: 2 tools: echo things back" in meta.description
    card = next(s for s in automations.systems({"mcp": {"servers": 1, "up": 1, "tools": 2, "failing": 0}})
                if s["id"] == "mcp")
    assert card["state"] == "on" and "2 tools" in card["status"]
    empty = next(s for s in automations.systems({}) if s["id"] == "mcp")
    assert empty["state"] == "off" and empty["setup_say"] == "@open:mcp-catalog"


def test_http_server_gets_the_key_from_the_vault(hub):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.headers.get("Authorization"))
            msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            result = {"tools": [{"name": "ping", "annotations": {"readOnlyHint": True}}]} \
                if msg.get("method") == "tools/list" else {"serverInfo": {"name": "web", "version": "1.2"}}
            body = json.dumps({"jsonrpc": "2.0", "id": msg.get("id"), "result": result}).encode()
            self.send_response(200 if "id" in msg else 202)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body if "id" in msg else b"")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        res = mcp_hub.save({"name": "web", "new": True, "custom": {
            "transport": "http", "url": f"http://127.0.0.1:{srv.server_port}/mcp",
            "headers": [{"key": "Authorization", "value": f"Bearer {SECRET}", "secret": True}]}})
        assert res["entry"]["status"] == "connected" and res["entry"]["version"] == "1.2"
        assert seen and all(a == f"Bearer {SECRET}" for a in seen)
        assert _cfg(hub)["mcp_servers"]["web"]["headers"]["Authorization"] == "${vault:mcp.web/Authorization}"
        row = next(r for r in mcp_hub.view()["servers"] if r["name"] == "web")
        assert row["target"] == f"http://127.0.0.1:{srv.server_port}/mcp"
    finally:
        srv.shutdown()


def test_hud_actions_are_allowed_and_wired(hub, monkeypatch):
    import asyncio

    from app import main, schemas

    for name in main.MCP_ACTIONS:
        assert schemas.parse_client_message({"type": "action", "name": name, "args": {}}).name == name
    out = []

    async def send(ws, msg):
        out.append(msg)

    async def broadcast(msg):
        out.append(msg)

    monkeypatch.setattr(main.hub, "send", send)
    monkeypatch.setattr(main.hub, "broadcast", broadcast)
    ws = object()
    asyncio.run(main._mcp_action(ws, "mcp_save", _custom()))
    saved = next(m for m in out if m["type"] == "mcp_saved")
    assert saved["ok"] and saved["tools"] == 2 and out[-1]["type"] == "mcp"
    asyncio.run(main._mcp_action(ws, "mcp_remove", {"name": "re-lab"}))
    assert any(m["type"] == "mcp_error" and "lab" in m["error"] for m in out)

    class Phone:
        device_id = "p1"

    with pytest.raises(PermissionError):
        asyncio.run(main._mcp_action(Phone(), "mcp_save", _custom()))
    out.clear()
    asyncio.run(main._mcp_action(Phone(), "mcp_view", {}))
    assert out[-1]["type"] == "mcp"


def test_the_dispatch_list_matches_mcp_actions():
    import inspect

    from app import main

    src = inspect.getsource(main)
    assert all(f'"{n}"' in src.split("MCP_ACTIONS, spelled out")[0][-400:] for n in main.MCP_ACTIONS)
