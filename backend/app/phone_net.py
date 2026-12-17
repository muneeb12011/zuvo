"""Why the phone can't open Zuvo on the same Wi-Fi, and the one-click fix (Settings > Phone).

PC, 2026-12-16: the phone link was listening (log: "Phone app on 0.0.0.0:8787") but scanning the QR code or opening
the link on the phone just spun. On Windows that is almost always the firewall: the first time Zuvo's Python
listens, Windows asks "allow access?"; when that prompt is missed, cancelled or hidden behind the HUD, Windows adds
an inbound BLOCK rule for Zuvo's python.exe, and a block rule beats every allow rule. A "Public" network (how
Windows marks most new Wi-Fi) blocks it too.

check() reads the firewall (no admin needed). fix() asks Windows once (the normal UAC prompt) to remove the block
rules for Zuvo's own python.exe and add one allow rule for the phone ports, limited to the local network and
Tailscale (100.64.0.0/10): nothing on the internet can use it, and the phone API keeps its own pairing tokens.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config

RULE = "Zuvo phone link"


def _run(args: list[str], timeout: float = 20.0) -> tuple[int, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


RUN = _run  # seam for tests
WINDOWS = sys.platform == "win32"


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _ports() -> list[int]:
    return sorted({int(config.MOBILE_PORT), int(getattr(config, "MOBILE_TLS_PORT", 8788))})


def _read_script() -> str:
    exe = _ps_quote(sys.executable)
    return (
        "$ErrorActionPreference='SilentlyContinue';"
        f"$exe={exe};"
        "$prof=@(Get-NetConnectionProfile | ForEach-Object { @{alias=$_.InterfaceAlias; name=[string]$_.Name; category=[string]$_.NetworkCategory} });"
        "$fw=@(Get-NetFirewallProfile | ForEach-Object { @{name=[string]$_.Name; on=[bool]($_.Enabled -eq 'True' -or $_.Enabled -eq 1)} });"
        "$block=@(Get-NetFirewallApplicationFilter -Program $exe | Get-NetFirewallRule | Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' -and $_.Enabled -eq 'True' } | ForEach-Object { [string]$_.DisplayName });"
        f"$ours=@(Get-NetFirewallRule -DisplayName {_ps_quote(RULE)} | Where-Object {{ $_.Enabled -eq 'True' -and $_.Action -eq 'Allow' }} | ForEach-Object {{ [string]$_.DisplayName }});"
        "@{profiles=$prof; firewall=$fw; block=$block; ours=$ours} | ConvertTo-Json -Compress -Depth 4"
    )


def _fix_script() -> str:
    exe = _ps_quote(sys.executable)
    ports = ",".join(str(p) for p in _ports())
    return (
        "$ErrorActionPreference='SilentlyContinue'\n"
        f"$exe={exe}\n"
        "Get-NetFirewallApplicationFilter -Program $exe | Get-NetFirewallRule | "
        "Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' } | Remove-NetFirewallRule\n"
        f"Remove-NetFirewallRule -DisplayName {_ps_quote(RULE)}\n"
        f"New-NetFirewallRule -DisplayName {_ps_quote(RULE)} -Direction Inbound -Action Allow -Protocol TCP "
        f"-LocalPort {ports} -RemoteAddress LocalSubnet,100.64.0.0/10 -Profile Any | Out-Null\n"
    )


def _as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def check() -> dict:
    """Items in the same shape as the away check: {key, ok, label, fix, auto}."""
    items: list[dict] = []
    try:
        from . import mobile

        on, tls = mobile.GATEWAY.running, mobile.GATEWAY.tls_running
        lan = [a for a in mobile.lan_addresses() if a["kind"] == "lan"]
    except Exception:
        on, tls, lan = False, False, []
    items.append({"key": "listening", "ok": bool(on), "label": "Phone link switched on and listening",
                  "fix": "Switch it on above.", "auto": False})
    items.append({"key": "wifi", "ok": bool(lan), "label": "This PC is on a Wi-Fi or wired network",
                  "fix": "Connect the PC to the same Wi-Fi as your phone.", "auto": False})
    info: dict = {}
    if WINDOWS:
        code, out = RUN(["powershell", "-NoProfile", "-NonInteractive", "-Command", _read_script()])
        try:
            info = json.loads(out.strip().splitlines()[-1]) if code == 0 and out.strip() else {}
        except (ValueError, IndexError):
            info = {}
        profiles = _as_list(info.get("profiles"))
        public = [p for p in profiles if str(p.get("category", "")).lower() == "public"]
        fw_on = any(f.get("on") for f in _as_list(info.get("firewall"))) if info else True
        blocked = [str(b) for b in _as_list(info.get("block")) if b]
        ours = bool(_as_list(info.get("ours")))
        ok = bool(info) and (not fw_on or (ours and not blocked))
        label = "Windows Firewall lets your phone in"
        if blocked:
            fix = ("Windows Firewall is BLOCKING Zuvo (a block rule from a missed 'allow access?' prompt). Tap Fix and "
                   "say Yes to the Windows prompt.")
        elif not info:
            fix = "Couldn't read the firewall. Tap Fix and say Yes to the Windows prompt to add Zuvo's rule anyway."
        else:
            fix = "Zuvo has no firewall rule for the phone yet. Tap Fix and say Yes to the Windows prompt."
        items.append({"key": "firewall", "ok": ok, "label": label, "fix": fix, "auto": True})
        if public:
            names = ", ".join(str(p.get("name") or p.get("alias")) for p in public)
            items.append({"key": "public", "ok": ours and not blocked, "label": f"Network '{names}' is marked Public",
                          "fix": "Public networks block incoming connections. Zuvo's rule (Fix) allows only your local "
                                 "network, so it works anyway; or set this Wi-Fi to Private in Windows settings.",
                          "auto": True})
    items.append({"key": "https", "ok": bool(tls), "label": "Secure link (https) on the Wi-Fi",
                  "fix": "Turn the phone link off and on again; if it stays off, see the error above.", "auto": False})
    ready = all(i["ok"] for i in items)
    return {"ready": ready, "items": items,
            "tips": ["Your phone must be on the same Wi-Fi as this PC, not mobile data or a guest network (guest Wi-Fi "
                     "keeps devices apart).",
                     "The first time, the phone warns that the connection isn't private: that's this PC's own "
                     "certificate. Use the 'trust this PC' code, or tap Advanced > Continue.",
                     "Away from home, use Tailscale (below)."]}


def fix() -> dict:
    """Ask Windows (UAC) to remove Zuvo's block rules and add the phone rule. Returns {done, failed, check}."""
    if not WINDOWS:
        return {"done": [], "failed": ["The firewall fix is for Windows."], "check": check()}
    path = Path(tempfile.gettempdir()) / "zuvo-phone-firewall.ps1"
    path.write_text(_fix_script(), encoding="utf-8")
    inner = ("Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList "
             f"'-NoProfile','-ExecutionPolicy','Bypass','-File',{_ps_quote(str(path))}")
    code, out = RUN(["powershell", "-NoProfile", "-Command", inner], timeout=120)
    try:
        os.remove(path)
    except OSError:
        pass
    result = check()
    fw = next((i for i in result["items"] if i["key"] == "firewall"), {"ok": False})
    if fw.get("ok"):
        return {"done": ["Windows Firewall now lets your phone reach Zuvo on this network."], "failed": [], "check": result}
    if code != 0 and ("canceled" in out.lower() or "cancelled" in out.lower()):
        return {"done": [], "failed": ["You said No to the Windows prompt, so nothing changed."], "check": result}
    return {"done": [], "failed": ["The firewall rule didn't stick: " + (out.strip().splitlines()[-1][:160] if out.strip() else "Windows didn't say why.")],
            "check": result}
