"""The palimpsest re-lab link: folder checks, the integrations.json merge, routing and the Office card."""

import json
import re

import pytest

from app import automations, integrations, relab, toolsets
from app.tools import REGISTRY, Tool, ToolResult, load_all


@pytest.fixture(autouse=True)
def _tools():
    load_all()


def _lab(tmp_path):
    lab = tmp_path / "palimpsest"
    (lab / ".venv" / "bin").mkdir(parents=True)
    (lab / ".venv" / "Scripts").mkdir(parents=True)
    (lab / "mcp_server.py").write_text("# re-lab", encoding="utf-8")
    (lab / ".venv" / "bin" / "python").write_text("", encoding="utf-8")
    (lab / ".venv" / "Scripts" / "python.exe").write_text("", encoding="utf-8")
    return lab


def test_check_names_what_is_wrong(tmp_path):
    with pytest.raises(relab.LinkError, match="no folder"):
        relab.check(str(tmp_path / "nope"))
    with pytest.raises(relab.LinkError, match="mcp_server.py"):
        relab.check(str(tmp_path))
    (tmp_path / "mcp_server.py").write_text("", encoding="utf-8")
    with pytest.raises(relab.LinkError, match="install.cmd"):
        relab.check(str(tmp_path))
    assert relab.check(f'"{_lab(tmp_path)}"') == tmp_path / "palimpsest"


def test_link_merges_into_integrations_and_keeps_other_servers(tmp_path, monkeypatch):
    lab = _lab(tmp_path)
    cfg_file = tmp_path / "data" / "integrations.json"
    cfg_file.parent.mkdir()
    cfg_file.write_text(json.dumps({"mcp_servers": {"github": {"command": "gh-mcp"}}, "http_actions": [{"name": "x"}]}),
                        encoding="utf-8")
    monkeypatch.setattr(integrations, "INTEGRATIONS_FILE", cfg_file)
    monkeypatch.setattr(integrations, "load", lambda: [{"name": "re-lab", "status": "connected", "tools": 35}])
    r = relab.link(str(lab))
    assert r == {"folder": str(lab), "status": "connected", "tools": 35, "error": ""}
    saved = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert saved["mcp_servers"]["github"] == {"command": "gh-mcp"} and saved["http_actions"] == [{"name": "x"}]
    b = saved["mcp_servers"]["re-lab"]
    assert b["args"] == [str(lab / "mcp_server.py")] and b["cwd"] == str(lab) and b["confirm"] == "auto"
    assert b["command"].endswith("python.exe") or b["command"].endswith("python")
    assert not cfg_file.with_suffix(".tmp").exists()


def test_link_tool_reports_a_failed_start_and_a_bad_folder(tmp_path, monkeypatch):
    lab = _lab(tmp_path)
    monkeypatch.setattr(integrations, "INTEGRATIONS_FILE", tmp_path / "integrations.json")
    monkeypatch.setattr(integrations, "load", lambda: [{"name": "re-lab", "status": "error", "tools": 0,
                                                        "error": "ModuleNotFoundError: capstone"}])
    r = REGISTRY["link_re_lab"].func(folder=str(lab))
    assert isinstance(r, ToolResult) and not r.ok and "capstone" in r.text
    r = REGISTRY["link_re_lab"].func(folder=str(tmp_path / "missing"))
    assert not r.ok and "no folder" in r.text


def test_reverse_engineering_requests_route_to_the_lab():
    known = {"mcp:re-lab", "reverse", "office", "data_entry"}
    for text in ("decompile this function", "reverse engineer C:\\apps\\busy.exe", "is this dll packed?",
                 "emulate the function at 0x401000", "what changed between versions of the installer",
                 "find hardcoded passwords in it", "use palimpsest", "ask re lab"):
        assert "mcp:re-lab" in toolsets.keyword_groups(text, known), text
    for text in ("export my sales to excel", "make an invoice for Ali", "send the signature page"):
        assert "mcp:re-lab" not in toolsets.keyword_groups(text, known), text
    assert "mcp:re-lab" in toolsets.GROUP_HELP and "decompil" in toolsets.GROUP_HELP["mcp:re-lab"]


def test_card_states_and_its_starts_load_the_lab(monkeypatch):
    by = {s["id"]: s for s in automations.systems({"relab": {}})}
    card = by["re_lab"]
    assert card["group"] == "Reverse engineering" and card["state"] == "setup" and "link_re_lab" in card["setup_say"]
    card = {s["id"]: s for s in automations.systems({"relab": {"linked": True, "tools": 0, "error": "boom"}})}["re_lab"]
    assert card["state"] == "setup" and "boom" in card["status"]
    card = {s["id"]: s for s in automations.systems({"relab": {"linked": True, "tools": 35}})}["re_lab"]
    assert card["state"] == "on" and "35 tools" in card["status"]
    # With the lab's tools loaded (as its server names them), every start names a real tool and loads its group.
    for st in card["starts"]:
        for name in re.findall(r"\bre_lab_[a-z_]+", st["say"]):
            monkeypatch.setitem(REGISTRY, name, Tool(name=name, description="[re-lab] x", parameters={"type": "object",
                                "properties": {}}, func=lambda **k: ToolResult("ok"), category=relab.GROUP,
                                source=relab.GROUP))
    for st in card["starts"]:
        names = re.findall(r"\bre_lab_[a-z_]+", st["say"])
        assert names, st
        assert toolsets.named_tool_groups(st["say"], REGISTRY) == {relab.GROUP}
    assert relab.status()["tools"] == len({n for st in card["starts"] for n in re.findall(r"\bre_lab_[a-z_]+", st["say"])})
