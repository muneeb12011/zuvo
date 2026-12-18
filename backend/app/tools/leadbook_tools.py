"""Lead hunts end to end (leadbook.py): find N leads, keep them in a .zuvoleads file, export, track replies.

hunt_leads      find leads for the person (asked number, else 15), save the hunt file, export PDF / Excel / Sheet
lead_tracker    how a hunt is going: found, drafted, in review, sent, applied, replied, won; checks the mailbox
set_lead_stage  move one lead along (sent, applied, replied, won, skipped ...)
export_lead_hunt  the same hunt again as PDF, Excel or a formatted Google Sheet

Nothing here sends a message. Mail is only read, to see who replied.
"""

from __future__ import annotations

from .. import leadbook
from . import ToolResult, tool


def _card(book: dict) -> dict:
    return {"type": "leads_hunt", "hunt": leadbook.public(book)}


def _lines(book: dict, n: int = 20) -> str:
    out = []
    for i in book["leads"][:n]:
        who = i.get("company") or "?"
        mail = f" | {i['email']}" if i.get("email") else ""
        out.append(f"[{i['id']}] {int(i.get('score') or 0):>3} {leadbook.LABEL.get(i.get('stage'), '')}: {who}: "
                   f"{str(i.get('title', ''))[:80]}{mail}")
    return "\n".join(out)


@tool(
    "hunt_leads",
    "Find fresh leads for the user end to end: uses their lead profile and personal profile (what they offer, "
    "skills, city, remote/on-site), finds `count` of the freshest good-fit posts (default 15 when they didn't say "
    "a number; don't ask unless they want to choose), saves them in a Zuvo leads file and exports it as a designed "
    "PDF (default), an Excel workbook, or a formatted Google Sheet. Use for 'find leads', 'find me 20 clients', "
    "'get leads and put them in a sheet'. Never contacts anyone.",
    {
        "count": {"type": "integer", "description": "How many leads (1-50). Leave out for the default."},
        "search": {"type": "string", "description": "Optional skills/topics, comma separated; default: the profile's"},
        "export": {"type": "string", "enum": ["pdf", "excel", "sheet", "none"], "description": "Default pdf"},
    },
    [],
    category="leads",
    mutates=True,
)
def hunt_leads(count: int = 0, search: str = "", export: str = "pdf") -> ToolResult:
    res = leadbook.hunt(count, search)
    if not res.get("ok"):
        return ToolResult(res.get("message") or "I couldn't search for leads.", ok=False)
    book = res["book"]
    if not book["leads"]:
        tips = "\n".join(res["notes"])
        return ToolResult(f"No good-fit leads right now for {book['want'].get('offer') or 'your profile'}.\n{tips}",
                          ui=_card(book))
    head = f"Found {res['found']} of the {res['asked']} leads asked for." if res["found"] < res["asked"] else \
        f"Found {res['found']} leads."
    where = ""
    if (export or "pdf") != "none":
        ex = leadbook.export(book, export or "pdf")
        where = f"\nSaved as {ex['kind']}: {ex['where']}" if ex.get("ok") else f"\nNot exported: {ex.get('message')}"
    notes = ("\n" + "\n".join(res["notes"][:4])) if res["notes"] else ""
    return ToolResult(f"{head} Hunt {book['id']}.{where}\n{_lines(book)}{notes}\nDraft messages with draft_outreach; "
                      "track progress with lead_tracker.", ui=_card(book))


@tool(
    "lead_tracker",
    "How the user's leads are going: counts found / drafted / in review / sent / applied / replied / won for the "
    "latest hunt (or a hunt id), and checks Gmail or Outlook for replies from contacted leads (read-only). Use for "
    "'how many leads replied', 'lead status', 'how many applied'.",
    {"hunt": {"type": "string", "description": "Hunt id; default the latest"},
     "check_replies": {"type": "boolean", "description": "Look in the mailbox for replies (default true)"}},
    [],
    category="leads",
)
def lead_tracker(hunt: str = "", check_replies: bool = True) -> ToolResult:
    try:
        book = leadbook.load(hunt) if hunt else leadbook.latest()
    except (ValueError, OSError) as e:
        return ToolResult(f"Couldn't open that hunt: {e}", ok=False)
    if not book:
        return ToolResult("No lead hunt yet. Say 'find leads' to start one.", ok=False)
    book = leadbook.refresh(book)
    note = ""
    if check_replies:
        r = leadbook.check_replies(book)
        note = (f"\nChecked {r['checked']} contacted lead(s) in {r['where']}: {len(r['replied'])} new repl"
                f"{'y' if len(r['replied']) == 1 else 'ies'}." if r["checked"] else f"\n{r['note']}")
    return ToolResult(f"{book['id']}: {leadbook.summary_text(book)}{note}\n{_lines(book)}", ui=_card(book))


@tool(
    "set_lead_stage",
    "Move a lead to a stage: found, drafted, in review, sent, applied, replied, won, skipped. Mark sent/applied "
    "only when the user says they sent or applied.",
    {"id": {"type": "integer"}, "stage": {"type": "string"}, "note": {"type": "string"}},
    ["id", "stage"],
    category="leads",
    mutates=True,
)
def set_lead_stage(id: int, stage: str, note: str = "") -> ToolResult:  # noqa: A002
    msg = leadbook.set_stage(id, stage, note)
    return ToolResult(msg, ok=msg.startswith("Lead "))


@tool(
    "export_lead_hunt",
    "Export a lead hunt (default the latest) as a designed PDF, an Excel workbook with a Stage drop-down and live "
    "summary, or a formatted Google Sheet.",
    {"format": {"type": "string", "enum": ["pdf", "excel", "sheet"]}, "hunt": {"type": "string"},
     "path": {"type": "string", "description": "Optional file path for pdf/excel"}},
    ["format"],
    category="leads",
    mutates=True,
)
def export_lead_hunt(format: str, hunt: str = "", path: str = "") -> ToolResult:  # noqa: A002
    try:
        book = leadbook.load(hunt) if hunt else leadbook.latest()
    except (ValueError, OSError) as e:
        return ToolResult(f"Couldn't open that hunt: {e}", ok=False)
    if not book:
        return ToolResult("No lead hunt yet. Say 'find leads' to start one.", ok=False)
    ex = leadbook.export(leadbook.refresh(book), format, path)
    if not ex.get("ok"):
        return ToolResult(f"Not exported: {ex.get('message')}", ok=False)
    return ToolResult(f"Saved {len(book['leads'])} leads as {ex['kind']}: {ex['where']}", ui=_card(book))
