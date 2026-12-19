"""The Office & Automation page: every office system Zuvo runs, on one clean screen.

Each system says what it does, whether it's ready (or the one thing it still needs), and has one-click starts that
hand Zuvo an exact instruction naming the right tool, so the job runs the fast native way (files built in one call,
a sheet filled in one paste) instead of being clicked through by hand. The autopilot's switches and its recent work
sit on the same page. HUD actions: automations_get, autopilot_set, autopilot_run_now; the event is "automations".

Everything here only reads what the office modules already keep; a module that fails to load just marks its system
"check it" instead of breaking the page."""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import Callable

logger = logging.getLogger(__name__)

GROUPS = ("Money", "Documents & sheets", "Customers & sales", "Inbox", "Reverse engineering", "Your AIs",
          "Connected apps")


def _safe(fn: Callable, default):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        logger.debug("automations: %s failed", getattr(fn, "__name__", fn), exc_info=True)
        return default


def _business() -> dict:
    from .office import business

    return business.load()


def _autopilot() -> dict:
    from .smallbiz import autopilot

    return autopilot.settings()


def _drafts() -> int:
    from .smallbiz import autopilot

    return sum(1 for d in autopilot.drafts().values() if isinstance(d, dict) and d.get("text"))


def _staff() -> int:
    from .smallbiz import payroll

    return len(payroll.staff())


def _apps() -> list[dict]:
    from .sales import appdrive

    return appdrive.public()


def _playbooks() -> list[dict]:
    from .sales import playbooks

    return playbooks.public()


def _batches() -> list[dict]:
    from .sales import batches

    return batches.recent(5)


def _hunt() -> dict:
    from . import leadbook

    book = leadbook.latest()
    return leadbook.counts(leadbook.refresh(book)) if book else {}


def _places() -> bool:
    from .sales import contacts

    return bool(contacts.places_key())


def _remote() -> dict:
    from . import wa_remote

    return wa_remote.public()


def _relab() -> dict:
    from . import relab

    return relab.status()


def _ais() -> dict:
    from . import ai_accounts

    items = ai_accounts.accounts()
    return {"count": len(items), "services": len({a["service"] for a in items}), "fallback": ai_accounts.fallback_on()}


def _mcp() -> dict:
    """MCP servers other than the lab (it has its own card): how many run and how many tools they give."""
    from . import integrations

    rows = [x for x in integrations.current_status() if x.get("kind") == "mcp" and x.get("name") != "re-lab"]
    up = [x for x in rows if x.get("status") == "connected"]
    return {"servers": len(rows), "up": len(up), "tools": sum(int(x.get("tools") or 0) for x in up),
            "failing": sum(1 for x in rows if x.get("status") == "error")}


def _log(n: int = 14) -> list[dict]:
    from .smallbiz import autopilot

    out = []
    for line in reversed(autopilot.recent_log(n)):
        m = re.match(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}) (.*)$", line)
        when, text = (m.group(1), m.group(2)) if m else ("", line)
        out.append({"when": when, "text": text[:300], "alert": text.startswith("ALERT ")})
    return out


def _start(label: str, say: str) -> dict:
    return {"label": label, "say": say}


def systems(snap: dict | None = None) -> list[dict]:
    """The catalog with live status. `snap` (tests) replaces the readers."""
    s = snap if snap is not None else {
        "business": _safe(_business, {}), "autopilot": _safe(_autopilot, {}), "drafts": _safe(_drafts, 0),
        "staff": _safe(_staff, 0), "apps": _safe(_apps, []), "places": _safe(_places, False),
        "hunt": _safe(_hunt, {}), "remote": _safe(_remote, {}), "relab": _safe(_relab, {}),
        "ais": _safe(_ais, {}), "mcp": _safe(_mcp, {}),
    }
    biz = s.get("business") or {}
    auto = s.get("autopilot") or {}
    company = str(biz.get("company") or "").strip()
    folders = ", ".join(auto.get("folders") or []) or "no folder"
    staff = int(s.get("staff") or 0)
    apps = s.get("apps") or []
    drafts = int(s.get("drafts") or 0)
    hunt = s.get("hunt") or {}
    remote = s.get("remote") or {}
    lab = s.get("relab") or {}
    lab_tools = int(lab.get("tools") or 0)
    ais = s.get("ais") or {}
    n_ais = int(ais.get("count") or 0)
    mcp = s.get("mcp") or {}
    hunt_status = (f"Last hunt: {hunt.get('total', 0)} leads · {hunt.get('contacted', 0)} contacted · "
                   f"{hunt.get('replied', 0) + hunt.get('won', 0)} replied") if hunt.get("total") else ""
    windows = sys.platform == "win32"
    need_company = "" if company else "Add your company name and details first: they go on every document."

    def item(id_, title, group, blurb, starts, *, state="ready", status="Ready", setup="", setup_say=""):
        return {"id": id_, "title": title, "group": group, "blurb": blurb, "state": state, "status": status,
                "setup": setup, "setup_say": setup_say, "starts": starts}

    out = [
        item("invoices", "Invoices & quotations", "Money",
             "Invoices, quotations, receipts and delivery notes with exact totals and tax, as Word and PDF.",
             [_start("New invoice", "Make an invoice with make_sales_document. Ask me only for what's missing: customer, items, quantities and prices."),
              _start("New quotation", "Make a quotation with make_sales_document. Ask me only for the customer, items and prices you don't have.")],
             state="ready" if company else "setup", status=f"For {company}" if company else "Needs your business details",
             setup=need_company, setup_say="Set up my business profile: ask me for the company name, address, phone and tax number one by one."),
        item("bank", "Bank reconciliation", "Money",
             "Matches a bank statement against your invoices, records sure payments and sorts the expenses.",
             [_start("Reconcile a statement", "Reconcile my latest bank statement with bank_reconcile. Find the newest statement file in Downloads; ask me only if there isn't one.")],
             state="on" if auto.get("on") else "ready",
             status=f"Autopilot watches {folders}" if auto.get("on") else "Run it when you have a statement"),
        item("payroll", "Payroll from attendance", "Money",
             "Salary sheet, payslips and the bank transfer list from a biometric or attendance export.",
             [_start("Run payroll", "Run this month's payroll with run_payroll from my latest attendance export. Show me the totals before closing it."),
              _start("Edit staff list", "Show my staff list (staff tool) and ask what to change.")],
             state="ready" if staff else "setup", status=f"{staff} staff" if staff else "No staff list yet",
             setup="" if staff else "Import your staff list (names, salaries) once.",
             setup_say="Import my staff list with the staff tool: ask me for the file."),
        item("sheets", "Excel & Google Sheets", "Documents & sheets",
             "Finished workbooks with formats, totals and charts; any table into a new Google Sheet in one paste; data checks.",
             [_start("Put a file in Google Sheets", "Put a table into a new Google Sheet with open_in_google_sheets. Ask me which file if it isn't clear."),
              _start("Clean up a spreadsheet", "Check a spreadsheet with check_data (missing fields, bad emails, phones, dates, duplicates), then build a cleaned copy with excel_build. Ask me which file."),
              _start("Build a report workbook", "Build an Excel report with excel_build (totals and a summary sheet). Ask me what goes in it.")]),
        item("documents", "Letters, Word & PDF", "Documents & sheets",
             "Letters on your letterhead, Word templates filled, mail merge, PDFs merged, split, read and filled.",
             [_start("Write a letter", "Write a letter on my letterhead with word_build and save it as Word and PDF. Ask me who it's to and what it says."),
              _start("Mail merge", "Do a mail merge with mail_merge: ask me for the template and the list."),
              _start("Work on PDFs", "Help me with PDFs using pdf_tools (merge, split, read or fill a form). Ask me what to do.")],
             state="ready" if company else "setup", status="Ready" if company else "Letterhead needs business details",
             setup=need_company, setup_say="Set up my business profile: ask me for the company name, address, phone and tax number one by one."),
        item("entry", "Data entry into company software", "Customers & sales",
             "Learns your entry program once, then types records into it from a sheet, PDF or email, with read-back.",
             [_start("Enter a sheet", "Enter records into my company software: read the rows with intake, then enter_batch into the saved app. Ask me which file and which app."),
              _start("Learn a new form", "Learn the entry form that's open on my screen with scan_app_form, then save it with save_app_form. Ask me what to call it.")],
             state="ready" if apps else "setup", status=f"{len(apps)} program{'s' if len(apps) != 1 else ''} learned" if apps else "No program learned yet",
             setup="" if apps else "Open your entry program and let Zuvo learn its form once.",
             setup_say="Learn the entry form that's open on my screen with scan_app_form, then save it with save_app_form."),
        item("leads", "Leads & outreach", "Customers & sales",
             "Finds fresh leads that fit your profile, saves them as a designed PDF, Excel or Google Sheet, and tracks "
             "who you sent to, applied to, and who replied.",
             [_start("Find leads (PDF)", "Find fresh leads for my profile with hunt_leads and save them as a PDF."),
              _start("Find leads into Google Sheets", "Find fresh leads for my profile with hunt_leads, export sheet."),
              _start("How are my leads doing?", "Show how my latest lead hunt is going with lead_tracker, and check for replies."),
              _start("Leads + messages in Google Sheets", "Draft a short outreach message for each of my open leads with draft_outreach, then put every lead with its message into a new Google Sheet with open_in_google_sheets (columns: company, role, link, email, message). Don't type them cell by cell."),
              _start("Find business contacts", "Find published emails and phones for businesses with find_business_contacts. Ask me what kind of business and where.")],
             status=hunt_status or ("Ready" if s.get("places") else "Ready (contact finder works better with a Places key)")),
        item("reports", "Sales reports", "Customers & sales",
             "Daily and monthly sales reports from your sales book, with totals per customer and product.",
             [_start("Today's sales report", "Make today's sales report with sales_report."),
              _start("This month's report", "Make this month's sales report with sales_report and save it as Excel.")]),
        item("whatsapp", "WhatsApp customer replies", "Inbox",
             "Reads unread customer chats on WhatsApp Web, drafts replies and sends only the ones you approve.",
             [_start("Check chats now", "Read my unread WhatsApp chats with whatsapp_inbox and draft replies with whatsapp_drafts. Don't send anything until I approve."),
              _start("Show drafted replies", "Show my drafted WhatsApp replies with whatsapp_drafts.")],
             state="on" if auto.get("whatsapp") else "off",
             status=(f"Checked every {auto.get('whatsapp_minutes', 10)} min" + (f" · {drafts} draft{'s' if drafts != 1 else ''} waiting" if drafts else ""))
             if auto.get("whatsapp") else "Autopilot checks are off"),
        item("wa_remote", "WhatsApp remote control", "Inbox",
             "Send 'Zuvo ...' in your own WhatsApp chat (Message yourself) from anywhere; Zuvo does it on this PC and "
             "answers in that chat. Approvals still happen on the PC or the paired phone.",
             [_start("Turn on", "Turn on WhatsApp remote with whatsapp_remote. Ask me for the exact name of my own WhatsApp chat (it ends with '(You)') if you don't know it."),
              _start("Turn off", "Turn off WhatsApp remote with whatsapp_remote.")],
             state="on" if remote.get("on") else "off",
             status=f"On for {remote.get('chat')}" if remote.get("on") else "Off"),
        item("email", "Email (Outlook)", "Inbox",
             "Summarizes unread mail, pulls orders out of emails and writes replies in Outlook for you to send.",
             [_start("Summarize unread mail", "Summarize my unread email with outlook_inbox, most important first."),
              _start("Orders from email", "Read new order emails with intake and show me the batch before entering anything.")],
             state="ready" if windows else "setup", status="Ready" if windows else "Needs Outlook on Windows",
             setup="" if windows else "Outlook automation works on Windows with Outlook installed."),
        item("re_lab", "Reverse engineering lab (palimpsest)", "Reverse engineering",
             "A full lab inside Zuvo: triage any program, decompile and disassemble functions, emulate one, find where an "
             "app keeps its data and secrets, and diff two versions. It only reads programs; reports go to its output folder.",
             [_start("Open the lab", "@open:re-lab"),
              _start("Triage a program", "Triage a program with re_lab_triage_binary. Ask me which .exe or .dll."),
              _start("Where does it keep data?", "Find where a program keeps its data with re_lab_map_data_storage. Ask me which program."),
              _start("Decompile a function", "Decompile a function with re_lab_find_functions then re_lab_decompile_function. Ask me which program and function."),
              _start("What changed between versions", "Compare two versions of a program with re_lab_diff_versions. Ask me for both files.")],
             state="on" if lab_tools else "setup",
             status=(f"Version {lab['version']} · {lab_tools} tools" if lab.get("version") else f"Linked · {lab_tools} tools")
             if lab_tools else (
                 f"Linked, but not running: {lab.get('error')[:120]}" if lab.get("error") else
                 "Linked, starts with Zuvo" if lab.get("linked") else "Not set up yet"),
             setup="" if lab_tools else "One click: Zuvo downloads the signed lab and sets it up (a minute or two).",
             setup_say="Set up my reverse engineering lab with link_re_lab, then tell me what it can do."),
        item("ai_accounts", "AI Accounts: all your AIs in one place", "Your AIs",
             "Your own ChatGPT, Claude, Gemini and other accounts, free or paid, no API keys. Ask one, ask all of them "
             "at once and compare, and let them answer when your AI keys run out.",
             [_start("Open AI Accounts", "@open:ai-accounts"),
              _start("Ask all my AIs", "@open:ai-council")],
             state="on" if n_ais else "off",
             status=(f"{n_ais} account{'s' if n_ais != 1 else ''} on {ais.get('services', 0)} "
                     f"service{'s' if ais.get('services', 0) != 1 else ''} · backup brain "
                     f"{'on' if ais.get('fallback', True) else 'off'}") if n_ais else "No accounts yet",
             setup="" if n_ais else "Connect a ChatGPT, Claude or Gemini account: sign in once in its own window.",
             setup_say="" if n_ais else "@open:ai-accounts"),
        item("mcp", "MCP servers: plug in any app", "Connected apps",
             "Connect GitHub, Notion, your files, Brave Search, Home Assistant or any MCP server by command or URL. "
             "Test it, see every tool it gives Zuvo, switch single tools off. Keys stay encrypted on this PC.",
             [_start("Open MCP servers", "@open:mcp"), _start("Browse the catalog", "@open:mcp-catalog")],
             state="on" if mcp.get("up") else "off",
             status=(f"{mcp['up']} of {mcp['servers']} running · {mcp.get('tools', 0)} tools"
                     + (f" · {mcp['failing']} failing" if mcp.get("failing") else "")) if mcp.get("servers") else "None yet",
             setup="" if mcp.get("servers") else "Pick one from the catalog: one key, one click, tested before it is saved.",
             setup_say="" if mcp.get("servers") else "@open:mcp-catalog"),
    ]
    return out


def autopilot_view() -> dict:
    s = _safe(_autopilot, {})
    return {"settings": s, "log": _safe(_log, []), "drafts": _safe(_drafts, 0)}


def payload() -> dict:
    return {
        "type": "automations",
        "groups": list(GROUPS),
        "systems": systems(),
        "autopilot": autopilot_view(),
        "playbooks": _safe(_playbooks, []),
        "batches": _safe(_batches, []),
    }


_SETTABLE = {"on": bool, "auto_apply": bool, "payroll": bool, "whatsapp": bool, "whatsapp_minutes": int}


def set_autopilot(changes: dict) -> dict:
    """Only the switches the page shows; values are coerced and whatsapp_minutes kept between 3 and 240."""
    from .smallbiz import autopilot

    clean = {}
    for k, v in (changes or {}).items():
        if k not in _SETTABLE:
            raise ValueError(f"Can't change '{k}' from the page.")
        clean[k] = _SETTABLE[k](v)
    if "whatsapp_minutes" in clean:
        clean["whatsapp_minutes"] = max(3, min(240, clean["whatsapp_minutes"]))
    return autopilot.configure(clean)


def run_now() -> list[str]:
    from .smallbiz import autopilot

    return autopilot.tick()
