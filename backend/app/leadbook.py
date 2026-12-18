"""
Lead hunts, end to end: find -> keep in Zuvo's own leads file -> polished PDF / Excel / Google Sheet -> track.

"Find leads" used to stop at a list in the chat. A hunt here does the whole job:

  1. WHO   what you offer and what you want come from your lead profile (Settings), and the gaps from your
           personal profile (stack, city). With neither, it says exactly what to fill in instead of guessing.
  2. HOW MANY  the number you asked for; otherwise HUNT_DEFAULT (15, in the 10-20 range), at most HUNT_MAX.
  3. FIND  leads.find (public job boards and "who is hiring" threads, scored by fit.py), freshest good ones first.
  4. KEEP  a .zuvoleads file (format "zuvo.leads", version 1, plain JSON): the hunt, the profile it used, and a
           snapshot of every lead with its stage history. It opens anywhere and is the source for every export.
  5. SHARE a designed PDF (stat tiles, colour-coded fit, clickable links), an Excel workbook (frozen header,
           filters, a Stage drop-down, a Summary sheet with live counts) or a formatted Google Sheet.
  6. TRACK every lead moves found -> drafted -> in review -> sent / applied -> replied -> won (or skipped).
           Replies are found by checking Gmail or desktop Outlook for mail FROM the lead's address since it was
           contacted; nothing is ever sent from here.

Stages map onto leads.db statuses one to one (STAGE_OF), so the leads tools, outreach and the CV kit keep working.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path

from . import config, leads

logger = logging.getLogger("jarvis.leadbook")

FORMAT = "zuvo.leads"
VERSION = 1
SUFFIX = ".zuvoleads"
HUNT_DEFAULT = 15
HUNT_MAX = 50

# user-facing stage -> leads.db status, in pipeline order
STAGES = ("found", "drafted", "in_review", "sent", "applied", "replied", "won", "skipped")
STATUS_OF = {"found": "new", "drafted": "drafted", "in_review": "approved", "sent": "contacted",
             "applied": "applied", "replied": "replied", "won": "won", "skipped": "skip"}
STAGE_OF = {v: k for k, v in STATUS_OF.items()} | {"interesting": "found"}
LABEL = {"found": "Found", "drafted": "Drafted", "in_review": "In review", "sent": "Sent", "applied": "Applied",
         "replied": "Replied", "won": "Won", "skipped": "Skipped"}
CONTACTED = ("sent", "applied")  # stages where a reply is worth looking for


def _dir() -> Path:
    d = config.DATA_DIR / "leads" / "hunts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def stage(status: str) -> str:
    return STAGE_OF.get((status or "new").strip().lower(), "found")


def parse_stage(text: str) -> str:
    """'in review', 'In-Review', 'review', 'applied' -> a stage, or '' when it isn't one."""
    t = re.sub(r"[\s\-]+", "_", (text or "").strip().lower())
    t = {"review": "in_review", "reviewing": "in_review", "contacted": "sent", "skip": "skipped",
         "new": "found", "reply": "replied", "apply": "applied"}.get(t, t)
    return t if t in STAGES else ""


# ------------------------------------------------------------------ who the leads are for

def want_summary() -> dict:
    """What a hunt searches for, filled in from the personal profile where the lead profile is empty."""
    from . import fit

    w = fit.load_want()
    p = leads.load_profile()
    offer = p.offer
    if not offer:
        try:
            from . import user_profile

            up = user_profile.get()
            offer = (up.get("role") or up.get("work") or "").strip()
        except Exception:
            offer = ""
    return {"offer": offer, "keywords": list(w.keywords), "goal": w.goal or "both", "work_mode": w.work_mode or "any",
            "location": w.location, "from_profile": bool(getattr(w, "from_profile", False))}


def ensure_profile() -> tuple[bool, str]:
    """The lead profile is ready, or filled from the personal profile once. (ready, what's missing in words)"""
    if leads.load_profile().ready:
        return True, ""
    w = want_summary()
    if w["offer"] and w["keywords"]:
        leads.save_profile(w["offer"], w["keywords"])
        return True, ""
    missing = [n for n, v in (("what you offer (e.g. 'React websites for shops')", w["offer"]),
                              ("a few words that mark a good lead (e.g. react, shopify, landing page)", w["keywords"])) if not v]
    return False, "To find leads I need " + " and ".join(missing) + ". Tell me, or fill them in Settings > Leads."


def how_many(count: int | None) -> int:
    try:
        n = int(count or 0)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        try:
            n = int(config._get("JARVIS_LEADS_PER_HUNT", str(HUNT_DEFAULT)) or HUNT_DEFAULT)
        except (TypeError, ValueError):
            n = HUNT_DEFAULT
    return max(1, min(HUNT_MAX, n))


# ------------------------------------------------------------------ the .zuvoleads file

def _snapshot(row: dict) -> dict:
    keys = ("id", "title", "company", "source", "url", "location", "posted", "score", "why", "email")
    out = {k: row.get(k, "") for k in keys}
    out["stage"] = stage(row.get("status", "new"))
    return out


def new_file(lead_rows: list[dict], asked: int, want: dict, notes: list[str], search: str = "") -> dict:
    now = time.time()
    hid = "hunt-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    book = {
        "format": FORMAT, "version": VERSION, "id": hid, "made": now, "updated": now, "asked": asked,
        "search": search, "want": want, "notes": notes[:12], "exports": {},
        "leads": [_snapshot(r) | {"history": [{"at": now, "stage": stage(r.get("status", "new"))}]} for r in lead_rows],
    }
    save(book)
    return book


def path_of(hid: str) -> Path:
    if not re.fullmatch(r"hunt-\d{8}-\d{6}", hid or ""):
        raise ValueError("Not a hunt id.")
    return _dir() / f"{hid}{SUFFIX}"


def save(book: dict) -> Path:
    book["updated"] = time.time()
    p = path_of(book["id"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    return p


def load(ref: str | Path) -> dict:
    """A hunt by id, or any .zuvoleads file by path. Refuses files that aren't Zuvo leads files."""
    p = Path(ref) if str(ref).endswith(SUFFIX) else path_of(str(ref))
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("leads"), list):
        raise ValueError(f"{p.name} isn't a Zuvo leads file.")
    if int(data.get("version", 0)) > VERSION:
        raise ValueError(f"{p.name} was made by a newer Zuvo (format version {data.get('version')}).")
    return data


def hunts(n: int = 10) -> list[dict]:
    out = []
    for p in sorted(_dir().glob(f"hunt-*{SUFFIX}"), reverse=True)[: max(1, n)]:
        try:
            out.append(load(p))
        except Exception:
            logger.debug("unreadable hunt file %s", p, exc_info=True)
    return out


def latest() -> dict | None:
    got = hunts(1)
    return got[0] if got else None


def refresh(book: dict) -> dict:
    """Bring each lead's stage up to date from leads.db (the leads tools, outreach and you change it there)."""
    changed = False
    now = time.time()
    for item in book["leads"]:
        row = leads.get_lead(int(item["id"])) if item.get("id") else None
        if not row:
            continue
        st = stage(row.get("status", "new"))
        if st != item.get("stage"):
            item["stage"] = st
            item.setdefault("history", []).append({"at": now, "stage": st})
            changed = True
        if row.get("email") and not item.get("email"):
            item["email"] = row["email"]
            changed = True
    if changed:
        save(book)
    return book


def counts(book: dict) -> dict:
    c = {s: 0 for s in STAGES}
    for item in book.get("leads", []):
        c[item.get("stage", "found") if item.get("stage") in c else "found"] += 1
    c["total"] = len(book.get("leads", []))
    c["contacted"] = sum(c[s] for s in ("sent", "applied", "replied", "won"))
    c["reply_rate"] = round(100 * (c["replied"] + c["won"]) / c["contacted"]) if c["contacted"] else 0
    return c


def set_stage(lead_id: int, new: str, note: str = "") -> str:
    st = parse_stage(new)
    if not st:
        return f"'{new}' isn't a stage. Use one of: {', '.join(LABEL[s].lower() for s in STAGES)}."
    if not leads.set_status(int(lead_id), STATUS_OF[st], note):
        return f"No lead with id {lead_id}."
    for book in hunts(20):
        if any(int(i.get("id") or 0) == int(lead_id) for i in book["leads"]):
            refresh(book)
    return f"Lead {lead_id} is now {LABEL[st].lower()}."


# ------------------------------------------------------------------ replies

MailCheck = Callable[[str, int], bool]  # (address, days) -> a message from that address arrived


def gmail_check(address: str, days: int) -> bool:
    from . import connectors

    conn = getattr(connectors, "CONNECTORS", {}).get("google")
    if conn is None or not conn.connected():
        raise LookupError("gmail")
    return bool(conn._ids(f"from:{address} newer_than:{max(1, days)}d", 1))


def outlook_check(address: str, days: int) -> bool:
    from .office import com

    if not com.has("Outlook.Application"):
        raise LookupError("outlook")
    return bool(com.outlook_messages(f"from:{address}", days=days, limit=1))


def check_replies(book: dict, checks: list[MailCheck] | None = None, now: float | None = None) -> dict:
    """Mark a contacted lead 'replied' when mail from its address arrived since it was contacted. Read-only on
    the mailbox. {checked, replied: [ids], where: 'gmail'|'outlook'|'', note}"""
    checks = checks if checks is not None else [gmail_check, outlook_check]
    now = now or time.time()
    out = {"checked": 0, "replied": [], "where": "", "note": ""}
    todo = [i for i in book["leads"] if i.get("stage") in CONTACTED and i.get("email")]
    if not todo:
        out["note"] = "No contacted lead with an email address to check yet."
        return out
    usable: list[MailCheck] = []
    for fn in checks:
        try:
            fn(todo[0]["email"], 1)
            usable.append(fn)
        except LookupError:
            continue
        except Exception:
            logger.debug("mail check failed", exc_info=True)
            usable.append(fn)
    if not usable:
        out["note"] = "Connect Gmail (Settings > Connections) or open desktop Outlook so I can see replies."
        return out
    out["where"] = getattr(usable[0], "__name__", "").split("_")[0]
    for item in todo:
        since = max((h["at"] for h in item.get("history", []) if h.get("stage") in CONTACTED), default=book["made"])
        days = max(1, int((now - since) / 86400) + 1)
        out["checked"] += 1
        for fn in usable:
            try:
                if fn(item["email"], days):
                    leads.set_status(int(item["id"]), "replied", "reply found in the mailbox")
                    out["replied"].append(int(item["id"]))
                    break
            except Exception:
                logger.debug("reply check failed for one lead", exc_info=True)
    if out["replied"]:
        refresh(book)
    return out


# ------------------------------------------------------------------ the hunt

def hunt(count: int | None = None, search: str = "", finder=None) -> dict:
    """Find `count` fresh leads for the person and keep them in a new .zuvoleads file."""
    ok, why = ensure_profile()
    if not ok:
        return {"ok": False, "need_profile": True, "message": why}
    n = how_many(count)
    queries = [q.strip() for q in re.split(r"[,;]", search or "") if q.strip()] or None
    find = finder or leads.find
    res = find(queries=queries, limit=n)
    if not res.get("ok"):
        return {"ok": False, "need_profile": bool(res.get("need_profile")), "message": ensure_profile()[1] or
                "I couldn't search for leads just now."}
    rows = list(res.get("leads") or [])
    if len(rows) < n:  # top up with still-new leads from earlier searches, freshest first
        seen = {r["id"] for r in rows}
        rows += [r for r in leads.list_leads(limit=n * 2, min_score=30, status="new", max_age_days=30, latest=True)
                 if r["id"] not in seen][: n - len(rows)]
    rows = rows[:n]
    notes = list(res.get("notes") or [])
    if res.get("suggest"):
        notes.append("Other searches to try: " + ", ".join(res["suggest"][:4]))
    book = new_file(rows, n, want_summary(), notes, search)
    return {"ok": True, "book": book, "asked": n, "found": len(rows), "notes": notes}


def summary_text(book: dict) -> str:
    c = counts(book)
    parts = [f"{c[s]} {LABEL[s].lower()}" for s in STAGES if c[s]]
    head = f"{c['total']} lead{'s' if c['total'] != 1 else ''}"
    rate = f" Reply rate {c['reply_rate']}%." if c["contacted"] else ""
    return f"{head}: " + (", ".join(parts) or "none yet") + "." + rate


def public(book: dict) -> dict:
    """What the HUD shows: no lead text beyond titles, companies and links."""
    return {"id": book["id"], "made": book["made"], "asked": book.get("asked", 0), "search": book.get("search", ""),
            "counts": counts(book), "exports": book.get("exports", {}),
            "leads": [{k: i.get(k, "") for k in ("id", "title", "company", "url", "score", "stage", "location")}
                      for i in book["leads"][:50]]}


# ------------------------------------------------------------------ exports

_INK, _MUTED, _ACCENT = "#111827", "#6B7280", "#4F46E5"
_STAGE_COLOR = {"found": "#E5E7EB", "drafted": "#DBEAFE", "in_review": "#FEF3C7", "sent": "#E0E7FF",
                "applied": "#EDE9FE", "replied": "#D1FAE5", "won": "#A7F3D0", "skipped": "#F3F4F6"}


def _fit_color(score) -> str:
    s = int(score or 0)
    return "#059669" if s >= 70 else "#D97706" if s >= 50 else "#6B7280"


def _out(book: dict, ext: str, path: str = "") -> Path:
    if path:
        p = Path(path).expanduser()
        return p if p.suffix else p.with_suffix(ext)
    from . import save_places

    d = save_places.get("exports")
    d.mkdir(parents=True, exist_ok=True)
    return d / f"Zuvo leads {time.strftime('%Y-%m-%d %H%M', time.localtime(book['made']))}{ext}"


def _subtitle(book: dict) -> str:
    w = book.get("want") or {}
    bits = [w.get("offer", "")]
    if w.get("location"):
        bits.append(w["location"])
    if w.get("work_mode") and w["work_mode"] != "any":
        bits.append(w["work_mode"])
    when = time.strftime("%d %b %Y, %H:%M", time.localtime(book["made"]))
    return " · ".join(b for b in bits if b) + f" · found {when}"


def export_pdf(book: dict, path: str = "") -> Path:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    out = _out(book, ".pdf", path)
    out.parent.mkdir(parents=True, exist_ok=True)
    c = counts(book)
    page = landscape(A4)
    doc = SimpleDocTemplate(str(out), pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title="Zuvo leads", author=config.ASSISTANT_NAME)
    width = page[0] - 28 * mm

    def st(name, **kw):
        base = {"fontName": "Helvetica", "fontSize": 8.5, "leading": 10.5, "textColor": colors.HexColor(_INK)}
        return ParagraphStyle(name, **(base | kw))

    title, sub = st("t", fontName="Helvetica-Bold", fontSize=20, leading=24), st("s", textColor=colors.HexColor(_MUTED), fontSize=9.5)
    num = st("n", fontName="Helvetica-Bold", fontSize=18, leading=21, alignment=TA_CENTER)
    lab = st("l", fontSize=7.5, textColor=colors.HexColor(_MUTED), alignment=TA_CENTER)
    cell, head = st("c"), st("h", fontName="Helvetica-Bold", textColor=colors.white)
    esc = lambda s: str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731

    story = [Paragraph("Leads", title), Paragraph(esc(_subtitle(book)), sub), Spacer(1, 6 * mm)]
    tiles = [("Leads", c["total"]), ("Sent", c["sent"]), ("Applied", c["applied"]), ("In review", c["in_review"]),
             ("Replied", c["replied"] + c["won"]), ("Reply rate", f"{c['reply_rate']}%")]
    tile_tbl = Table([[Paragraph(str(v), num) for _, v in tiles], [Paragraph(k.upper(), lab) for k, _ in tiles]],
                     colWidths=[width / len(tiles)] * len(tiles))
    tile_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F9FAFB")),
        ("LINEBELOW", (0, -1), (-1, -1), 1.2, colors.HexColor(_ACCENT)),
        ("TOPPADDING", (0, 0), (-1, 0), 8), ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
        ("LINEAFTER", (0, 0), (-2, -1), 0.5, colors.white),
    ]))
    story += [tile_tbl, Spacer(1, 6 * mm)]
    cols = ["#", "Fit", "Role / post", "Company", "Where", "Posted", "Stage", "Contact"]
    widths = [0.04, 0.06, 0.30, 0.16, 0.13, 0.08, 0.09, 0.14]
    rows = [[Paragraph(h, head) for h in cols]]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_INK)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#E5E7EB")),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for n, item in enumerate(book["leads"], 1):
        link = esc(item.get("url"))
        role = f'<link href="{link}" color="{_ACCENT}">{esc(item.get("title"))[:140]}</link>' if link.startswith("http") else esc(item.get("title"))
        fit = f'<font color="{_fit_color(item.get("score"))}"><b>{int(item.get("score") or 0)}</b></font>'
        stg = item.get("stage", "found")
        rows.append([Paragraph(str(n), cell), Paragraph(fit, cell), Paragraph(role, cell),
                     Paragraph(esc(item.get("company"))[:60], cell), Paragraph(esc(item.get("location"))[:50], cell),
                     Paragraph(esc(str(item.get("posted") or ""))[:10], cell), Paragraph(LABEL.get(stg, stg), cell),
                     Paragraph(esc(item.get("email") or item.get("source")), cell)])
        style.append(("BACKGROUND", (6, n), (6, n), colors.HexColor(_STAGE_COLOR.get(stg, "#FFFFFF"))))
        if n % 2 == 0:
            style.append(("BACKGROUND", (0, n), (5, n), colors.HexColor("#FAFAFA")))
            style.append(("BACKGROUND", (7, n), (7, n), colors.HexColor("#FAFAFA")))
    tbl = Table(rows, colWidths=[width * w for w in widths], repeatRows=1)
    tbl.setStyle(TableStyle(style))
    story.append(tbl)

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor(_MUTED))
        canvas.drawString(14 * mm, 8 * mm, f"Made by {config.ASSISTANT_NAME} · {book['id']}{SUFFIX}")
        canvas.drawRightString(page[0] - 14 * mm, 8 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out


def export_excel(book: dict, path: str = "") -> Path:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    out = _out(book, ".xlsx", path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    cols = ["Fit", "Role / post", "Company", "Where", "Posted", "Stage", "Email", "Source", "Link", "Why it fits", "Lead id"]
    ws.append(["Leads"])
    ws.append([_subtitle(book)])
    ws.append([])
    ws.append(cols)
    ws["A1"].font = Font(size=18, bold=True, color=_INK[1:])
    ws["A2"].font = Font(size=10, color=_MUTED[1:])
    hdr = PatternFill("solid", fgColor=_INK[1:])
    for cell in ws[4]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), hdr
        cell.alignment = Alignment(vertical="center")
    for item in book["leads"]:
        ws.append([int(item.get("score") or 0), item.get("title", ""), item.get("company", ""), item.get("location", ""),
                   str(item.get("posted") or "")[:10], LABEL.get(item.get("stage", "found"), "Found"), item.get("email", ""),
                   item.get("source", ""), item.get("url", ""), item.get("why", ""), item.get("id", "")])
        r = ws.max_row
        if str(item.get("url", "")).startswith("http"):
            ws.cell(r, 9).hyperlink = item["url"]
            ws.cell(r, 9).font = Font(color=_ACCENT[1:], underline="single")
        ws.cell(r, 6).fill = PatternFill("solid", fgColor=_STAGE_COLOR.get(item.get("stage", "found"), "#FFFFFF")[1:])
    last = max(5, ws.max_row)
    for col, w in zip("ABCDEFGHIJK", (6, 46, 24, 18, 11, 12, 28, 14, 40, 50, 8), strict=True):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B5"
    ws.auto_filter.ref = f"A4:K{last}"
    dv = DataValidation(type="list", formula1='"' + ",".join(LABEL[s] for s in STAGES) + '"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(f"F5:F{last + 200}")
    for op, val, color in (("greaterThanOrEqual", "70", "059669"), ("between", ("50", "69"), "D97706")):
        args = list(val) if isinstance(val, tuple) else [val]
        ws.conditional_formatting.add(f"A5:A{last + 200}", CellIsRule(operator=op, formula=args, font=Font(bold=True, color=color)))
    sm = wb.create_sheet("Summary")
    sm.append(["Stage", "Leads"])
    for cell in sm[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), hdr
    for s in STAGES:  # live counts: change a Stage on the Leads sheet and these follow
        sm.append([LABEL[s], f'=COUNTIF(Leads!F5:F{last + 200},"{LABEL[s]}")'])
    sm.append(["Total", f"=SUM(B2:B{1 + len(STAGES)})"])
    sm[sm.max_row][0].font = sm[sm.max_row][1].font = Font(bold=True)
    sm.column_dimensions["A"].width, sm.column_dimensions["B"].width = 14, 10
    wb.properties.creator = config.ASSISTANT_NAME
    wb.save(out)
    return out


def export_google_sheet(book: dict, conn=None) -> str:
    """A new, formatted Google Sheet (Sheets API through the Google connection). Returns its link."""
    if conn is None:
        from . import connectors

        conn = getattr(connectors, "CONNECTORS", {}).get("google")
    if conn is None or not conn.connected():
        raise LookupError("Google isn't connected (Settings > Connections).")
    from .connectors.google import SHEETS

    header = ["Fit", "Role / post", "Company", "Where", "Posted", "Stage", "Email", "Link", "Why it fits", "Lead id"]
    values = [header] + [[int(i.get("score") or 0), i.get("title", ""), i.get("company", ""), i.get("location", ""),
                          str(i.get("posted") or "")[:10], LABEL.get(i.get("stage", "found"), "Found"), i.get("email", ""),
                          i.get("url", ""), i.get("why", ""), i.get("id", "")] for i in book["leads"]]
    title = f"Zuvo leads {time.strftime('%Y-%m-%d %H:%M', time.localtime(book['made']))}"
    sheet = conn.api.post(SHEETS, {"properties": {"title": title}, "sheets": [{"properties": {"title": "Leads"}}]})
    sid = sheet["spreadsheetId"]
    gid = sheet["sheets"][0]["properties"]["sheetId"]
    conn.api.put(f"{SHEETS}/{sid}/values/Leads!A1", {"values": values}, params={"valueInputOption": "RAW"})

    def rgb(h):
        return {"red": int(h[1:3], 16) / 255, "green": int(h[3:5], 16) / 255, "blue": int(h[5:7], 16) / 255}

    n = len(values)
    reqs = [
        {"repeatCell": {"range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1},
                        "cell": {"userEnteredFormat": {"backgroundColor": rgb(_INK), "textFormat": {
                            "bold": True, "foregroundColor": rgb("#FFFFFF")}}},
                        "fields": "userEnteredFormat(backgroundColor,textFormat)"}},
        {"updateSheetProperties": {"properties": {"sheetId": gid, "gridProperties": {"frozenRowCount": 1}},
                                   "fields": "gridProperties.frozenRowCount"}},
        {"setBasicFilter": {"filter": {"range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": n,
                                                 "startColumnIndex": 0, "endColumnIndex": len(header)}}}},
        {"setDataValidation": {"range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": max(n, 2) + 200,
                                         "startColumnIndex": 5, "endColumnIndex": 6},
                               "rule": {"condition": {"type": "ONE_OF_LIST", "values": [
                                   {"userEnteredValue": LABEL[s]} for s in STAGES]}, "showCustomUi": True}}},
        {"addConditionalFormatRule": {"index": 0, "rule": {
            "ranges": [{"sheetId": gid, "startRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": 1}],
            "booleanRule": {"condition": {"type": "NUMBER_GREATER_THAN_EQ", "values": [{"userEnteredValue": "70"}]},
                            "format": {"textFormat": {"bold": True, "foregroundColor": rgb("#059669")}}}}}},
        {"addBanding": {"bandedRange": {"range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": n,
                                                  "startColumnIndex": 0, "endColumnIndex": len(header)},
                                        "rowProperties": {"firstBandColor": rgb("#FFFFFF"), "secondBandColor": rgb("#F9FAFB")}}}},
        {"autoResizeDimensions": {"dimensions": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": 0,
                                                 "endIndex": len(header)}}},
    ]
    for s in STAGES:
        reqs.append({"addConditionalFormatRule": {"index": 0, "rule": {
            "ranges": [{"sheetId": gid, "startRowIndex": 1, "startColumnIndex": 5, "endColumnIndex": 6}],
            "booleanRule": {"condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": LABEL[s]}]},
                            "format": {"backgroundColor": rgb(_STAGE_COLOR[s])}}}}})
    try:
        conn.api.post(f"{SHEETS}/{sid}:batchUpdate", {"requests": reqs})
    except Exception:
        logger.warning("sheet formatting failed; the data is in", exc_info=True)
    return sheet.get("spreadsheetUrl") or f"https://docs.google.com/spreadsheets/d/{sid}"


def export(book: dict, kind: str, path: str = "") -> dict:
    """kind: pdf | excel | sheet. {ok, kind, path|url, message}"""
    k = (kind or "pdf").strip().lower()
    k = {"xlsx": "excel", "xls": "excel", "google": "sheet", "google sheet": "sheet", "sheets": "sheet",
         "google sheets": "sheet", "gsheet": "sheet"}.get(k, k)
    try:
        if k == "pdf":
            where = str(export_pdf(book, path))
        elif k == "excel":
            where = str(export_excel(book, path))
        elif k == "sheet":
            where = export_google_sheet(book)
        else:
            return {"ok": False, "message": "Export as pdf, excel or sheet."}
    except LookupError as e:
        return {"ok": False, "kind": k, "message": str(e).strip("'")}
    book.setdefault("exports", {})[k] = where
    save(book)
    return {"ok": True, "kind": k, "where": where}
