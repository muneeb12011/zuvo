"""The palimpsest re-lab link: folder checks, the integrations.json merge, routing and the Office card."""

import hashlib
import json
import os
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
    assert card["starts"][0]["say"] == "@open:re-lab"  # the lab's own screen (relab_ui.py)
    for st in card["starts"][1:]:
        names = re.findall(r"\bre_lab_[a-z_]+", st["say"])
        assert names, st
        assert toolsets.named_tool_groups(st["say"], REGISTRY) == {relab.GROUP}
    assert relab.status()["tools"] == len({n for st in card["starts"] for n in re.findall(r"\bre_lab_[a-z_]+", st["say"])})


# ------------------------------------------------------------------ the signed download (relab_pack.py)

import base64  # noqa: E402
import importlib.util  # noqa: E402
import io  # noqa: E402
import zipfile  # noqa: E402
from pathlib import Path  # noqa: E402

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from app import config, hotpatch, relab_pack  # noqa: E402

_spec = importlib.util.spec_from_file_location("make_relab_pack", Path(__file__).resolve().parents[2] / "tools" / "make_relab_pack.py")
packer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(packer)


def _src(tmp_path, version="1.0.0"):
    src = tmp_path / f"src-{version}"
    (src / "palimpsest" / "relab" / "__pycache__").mkdir(parents=True)
    (src / "mcp_server.py").write_text("print('re-lab')", encoding="utf-8")
    (src / "requirements-mcp.txt").write_text("# sdk\nmcp[cli]>=1.27,<2\npytest>=8\n", encoding="utf-8")
    (src / "palimpsest" / "__init__.py").write_text("", encoding="utf-8")
    (src / "palimpsest" / "relab" / "__init__.py").write_text(f'VERSION = "{version}"\n', encoding="utf-8")
    (src / "palimpsest" / "relab" / "__pycache__" / "x.pyc").write_bytes(b"junk")
    (src / ".venv").mkdir()
    (src / ".venv" / "big.bin").write_bytes(b"x")
    return src


class _Server:
    """A fake release folder: relab.json/.sig/.zip signed with a throwaway key that Zuvo is made to trust."""

    def __init__(self, monkeypatch):
        self.key = Ed25519PrivateKey.generate()
        pub = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        monkeypatch.setattr(hotpatch, "public_key", lambda: pub)
        monkeypatch.setattr(relab_pack, "_get", self.get)
        self.files, self.gets = {}, []

    def publish(self, data: bytes, man: dict, key=None):
        raw = json.dumps(man).encode()
        self.files = {"relab.json": raw, "relab.zip": data,
                      "relab.json.sig": base64.b64encode((key or self.key).sign(raw))}

    def get(self, url, limit):
        name = url.rsplit("/", 1)[1]
        self.gets.append(name)
        if name not in self.files:
            raise FileNotFoundError(url)
        return self.files[name]


@pytest.fixture
def lab_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(integrations, "INTEGRATIONS_FILE", tmp_path / "data" / "integrations.json")
    monkeypatch.setattr(integrations, "load", lambda: [{"name": "re-lab", "status": "connected", "tools": 35}])
    fake_py = tmp_path / "venv-python"
    fake_py.write_text("", encoding="utf-8")
    envs, runs = [], []
    monkeypatch.setattr(relab_pack, "ensure_env", lambda deps: envs.append(deps) or fake_py)
    monkeypatch.setattr(relab_pack, "_run", lambda cmd, timeout: runs.append(cmd))
    return {"py": fake_py, "envs": envs, "runs": runs, "server": _Server(monkeypatch)}


def test_packer_zips_only_the_server_code(tmp_path):
    data, man = packer.build(_src(tmp_path))
    names = sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())
    assert names == ["mcp_server.py", "palimpsest/__init__.py", "palimpsest/relab/__init__.py", "requirements-mcp.txt"]
    assert man["kind"] == "re-lab" and man["version"] == "1.0.0" and man["deps"] == ["mcp[cli]>=1.27,<2"]
    assert packer.build(_src(tmp_path / "again"))[1]["zip_sha256"] == man["zip_sha256"]  # same code, same zip
    assert relab_pack.problems(man) == []


def test_install_verifies_unpacks_checks_and_links_then_skips_a_same_version(tmp_path, lab_env):
    srv = lab_env["server"]
    srv.publish(*packer.build(_src(tmp_path)))
    r = relab_pack.install()
    code = config.DATA_DIR / "re-lab" / "1.0.0"
    assert r["status"] == "connected" and r["version"] == "1.0.0" and r["updated"] and r["tools"] == 35
    assert (code / "mcp_server.py").is_file() and lab_env["envs"] == [["mcp[cli]>=1.27,<2"]]
    assert lab_env["runs"] == [[str(lab_env["py"]), str(code / "mcp_server.py"), "--check"]]
    b = json.loads(integrations.INTEGRATIONS_FILE.read_text(encoding="utf-8"))["mcp_servers"]["re-lab"]
    assert b["command"] == str(lab_env["py"]) and b["cwd"] == str(code)
    assert b["env"]["RE_LAB_OUTPUT"] == str(config.DATA_DIR / "re-lab" / "output")
    assert relab_pack.state()["source"] == "download" and relab_pack.update_available() == ""
    srv.gets.clear()
    again = relab_pack.install()
    assert not again["updated"] and "relab.zip" not in srv.gets


def test_a_newer_version_replaces_the_old_folder(tmp_path, lab_env):
    srv = lab_env["server"]
    srv.publish(*packer.build(_src(tmp_path, "1.0.0")))
    relab_pack.install()
    srv.publish(*packer.build(_src(tmp_path, "1.2.0")))
    assert relab_pack.update_available() == "1.2.0"
    r = relab_pack.install()
    assert r["version"] == "1.2.0" and r["updated"]
    assert not (config.DATA_DIR / "re-lab" / "1.0.0").exists() and (config.DATA_DIR / "re-lab" / "1.2.0").is_dir()


def test_refuses_wrong_key_damaged_zip_and_unsafe_paths(tmp_path, lab_env):
    srv = lab_env["server"]
    data, man = packer.build(_src(tmp_path))
    srv.publish(data, man, key=Ed25519PrivateKey.generate())
    with pytest.raises(relab_pack.PackError, match="signed"):
        relab_pack.install()
    srv.publish(data + b"x", man)
    with pytest.raises(relab_pack.PackError, match="damaged"):
        relab_pack.install()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mcp_server.py", "x")
        z.writestr("palimpsest/a.py", "x")
        z.writestr("../evil.py", "x")
    evil = buf.getvalue()
    srv.publish(evil, dict(man, zip_sha256=hashlib.sha256(evil).hexdigest()))
    with pytest.raises(relab_pack.PackError, match="unsafe"):
        relab_pack.install()
    srv.publish(data, dict(man, deps=["mcp; rm -rf /"]))
    with pytest.raises(relab_pack.PackError, match="package list"):
        relab_pack.install()
    assert not (tmp_path / "evil.py").exists() and not integrations.INTEGRATIONS_FILE.exists()
    assert lab_env["runs"] == []


def test_environment_is_built_with_zuvos_uv_once(tmp_path, monkeypatch):
    rt = tmp_path / "Jarvis"
    (rt / "uv").mkdir(parents=True)
    (rt / "uv" / ("uv.exe" if os.name == "nt" else "uv")).write_text("", encoding="utf-8")
    monkeypatch.setattr(relab_pack, "_runtime", lambda: rt)
    calls = []

    def run(cmd, timeout):
        calls.append(cmd[1:3])
        if cmd[1] == "venv":
            py = relab_pack.venv_python(rt / "re-lab-venv")
            py.parent.mkdir(parents=True)
            py.write_text("", encoding="utf-8")

    monkeypatch.setattr(relab_pack, "_run", run)
    py = relab_pack.ensure_env(["mcp>=1.27,<2"])
    assert py == relab_pack.venv_python(rt / "re-lab-venv") and calls == [["venv", "--python"], ["pip", "install"]]
    assert relab_pack.ensure_env(["mcp>=1.27,<2"]) == py and len(calls) == 2  # same packages: nothing to do
    relab_pack.ensure_env(["mcp>=1.30,<2"])
    assert calls[-1] == ["pip", "install"] and len(calls) == 3


def test_link_tool_prefers_the_users_own_folder_and_explains_no_release(tmp_path, monkeypatch, lab_env):
    lab = _lab(tmp_path)
    monkeypatch.setattr(relab, "find", lambda: str(lab))
    r = REGISTRY["link_re_lab"].func()
    assert r.ok and "your folder" in r.text and relab_pack.state()["source"] == "local"
    assert relab_pack.update_available() == ""  # a folder of the user's own is never auto-updated
    monkeypatch.setattr(relab, "find", lambda: "")
    r = REGISTRY["link_re_lab"].func(action="update")
    assert not r.ok and "isn't published" in r.text


def test_the_prompt_sends_program_analysis_to_the_lab_only_when_linked(monkeypatch):
    from app import prompts

    assert prompts._relab_rule() == ""
    monkeypatch.setitem(REGISTRY, "re_lab_triage_binary", Tool(
        name="re_lab_triage_binary", description="[re-lab] triage", parameters={"type": "object", "properties": {}},
        func=lambda **k: ToolResult("ok"), category=relab.GROUP, source=relab.GROUP))
    rule = prompts._relab_rule()
    assert "re_lab_triage_binary first" in rule and "not re_inspect" in rule
    assert rule in prompts.system_prompt(voice=False, request="triage C:\\Windows\\notepad.exe")
    assert {"mcp:re-lab", "reverse"} <= toolsets.keyword_groups("triage C:\\Windows\\notepad.exe.", {"mcp:re-lab", "reverse"})


# ------------------------------------------------------------------ the lab's own screen (relab_ui.py)

_FAKE_SERVE = '''
import json, sys, http.server, urllib.parse
port = int(sys.argv[sys.argv.index("--port") + 1])
assert sys.argv[1] == "serve" and "--no-open" in sys.argv
sessions = []
class H(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/api/sessions":
            return self._send(200, json.dumps(sessions).encode())
        self._send(200, b"<html>palimpsest</html>", "text/html")
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        name = urllib.parse.parse_qs(u.query)["name"][0]
        data = self.rfile.read(int(self.headers["Content-Length"]))
        if not data.startswith(b"MZ"):
            return self._send(415, json.dumps({"error": "not a PE file"}).encode())
        sessions.append({"id": str(len(sessions)), "name": name, "format": "PE", "functions": 3})
        self._send(200, json.dumps(sessions[-1]).encode())
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def _fake_lab(tmp_path, monkeypatch):
    import sys

    code = tmp_path / "lab"
    (code / "palimpsest").mkdir(parents=True)
    (code / "palimpsest" / "__init__.py").write_text("", encoding="utf-8")
    (code / "palimpsest" / "__main__.py").write_text(_FAKE_SERVE, encoding="utf-8")
    cfg = tmp_path / "integrations.json"
    cfg.write_text(json.dumps({"mcp_servers": {"re-lab": {"command": sys.executable, "args": [], "cwd": str(code),
                                                          "env": {"RE_LAB_OUTPUT": str(tmp_path / "out")}}}}), encoding="utf-8")
    monkeypatch.setattr(integrations, "INTEGRATIONS_FILE", cfg)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")


def test_the_lab_screen_starts_once_on_localhost_and_stops(tmp_path, monkeypatch):
    from app import relab_ui

    _fake_lab(tmp_path, monkeypatch)
    try:
        url = relab_ui.start()
        assert re.fullmatch(r"http://127\.0\.0\.1:\d+/", url) and relab_ui.running() == url
        assert relab_ui.start() == url  # already running: the same one
        r = REGISTRY["open_re_lab"].func()
        assert r.ok and r.ui["type"] == "relab_ui" and r.ui["url"] == url and r.ui["count"] == 0 and "empty" in r.text
    finally:
        relab_ui.stop()
    assert relab_ui.running() == ""


def test_zuvo_loads_programs_into_the_lab_and_reopens_them_after_a_restart(tmp_path, monkeypatch):
    from app import relab_ui

    _fake_lab(tmp_path, monkeypatch)
    app_exe = tmp_path / "My App.exe"
    app_exe.write_bytes(b"MZ" + b"\0" * 64)
    bad = tmp_path / "notes.txt"
    bad.write_text("hello", encoding="utf-8")
    try:
        r = REGISTRY["open_re_lab"].func(path=str(app_exe))
        assert r.ok and "My App.exe" in r.text and r.ui["count"] == 1 and r.ui["reload"]
        got = relab_ui.load([str(app_exe), str(bad), str(tmp_path / "gone.exe")])
        assert got["loaded"] == ["My App.exe"] and len(relab_ui.sessions()) == 1  # not loaded twice
        assert any("not a PE file" in e for e in got["errors"]) and any("gone.exe" in e for e in got["errors"])
        assert not REGISTRY["open_re_lab"].func(path=str(bad)).ok
        assert relab_ui.recent() == [str(app_exe)]
    finally:
        relab_ui.stop()
    try:  # Zuvo restarted: the lab's own server is fresh and empty, opening it puts the program back
        got = relab_ui.open_ui()
        assert got["loaded"] == ["My App.exe"] and got["count"] == 1
    finally:
        relab_ui.stop()


def test_the_lab_screen_needs_the_lab_set_up(tmp_path, monkeypatch):
    from app import relab_ui

    monkeypatch.setattr(integrations, "INTEGRATIONS_FILE", tmp_path / "none.json")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    with pytest.raises(relab.LinkError, match="isn't set up"):
        relab_ui.start()
    r = REGISTRY["open_re_lab"].func()
    assert not r.ok and "isn't set up" in r.text
