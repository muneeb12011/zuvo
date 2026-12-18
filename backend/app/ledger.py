"""
"Aaj ka hisaab": one Today screen instead of five pages.

  done     what Zuvo finished today (from the receipts), checked or not, undoable or not
  waiting  what needs the person: WhatsApp reply drafts, outreach comment drafts, leads in review, sales follow-ups
           due, overdue invoices
  money    sales today, owed on invoices, owed in the khata
  saved    time saved today, an ESTIMATE from what each finished step takes by hand (receipts.manual_seconds), in
           minutes, and in rupees when the person set an hourly rate (JARVIS_HOURLY_RATE)
  learned  skills learned and how much faster they run now

Every reader is independent: one that fails (no sales book yet, WhatsApp never set up) leaves its part empty and
the rest still shows. Nothing here changes anything.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from decimal import Decimal

from . import config

logger = logging.getLogger("jarvis.ledger")


def _safe(fn: Callable, default):
    try:
        return fn()
    except Exception:
        logger.debug("ledger reader failed: %s", getattr(fn, "__name__", fn), exc_info=True)
        return default


def _midnight(now: float) -> float:
    lt = time.localtime(now)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


def _manual(r: dict) -> int:
    if r.get("manual_s") is not None:
        return int(r["manual_s"])
    from . import receipts  # receipts from before patch 14: estimate from the step counts

    return int(min(receipts.MANUAL_CAP, r.get("changed", 0) * receipts.MANUAL_DEFAULT + len(r.get("steps", [])) * 5))


def _receipts_today(now: float) -> list[dict]:
    from . import receipts

    start = _midnight(now)
    return [r for r in receipts.recent(200) if r.get("ts", 0) >= start]


def _waiting() -> list[dict]:
    out: list[dict] = []

    def add(kind: str, n: int, text: str, say: str) -> None:
        if n:
            out.append({"kind": kind, "count": n, "text": text, "say": say})

    def wa() -> int:
        from .smallbiz import autopilot

        return sum(1 for d in autopilot.drafts().values() if isinstance(d, dict) and d.get("text"))

    def comments() -> int:
        from . import outreach

        return len(outreach.drafts())

    def review() -> int:
        from . import leads

        return len(leads.list_leads(limit=500, status="approved"))

    def followups() -> int:
        from .sales import book

        return len(book.due_followups())

    def overdue() -> int:
        from .sales import book

        return len(book.overdue())

    n = _safe(wa, 0)
    add("whatsapp", n, f"{n} WhatsApp repl{'y' if n == 1 else 'ies'} drafted", "Show my drafted WhatsApp replies with whatsapp_drafts.")
    n = _safe(comments, 0)
    add("comments", n, f"{n} comment{'' if n == 1 else 's'} to approve", "Show my comment drafts with show_comment_drafts.")
    n = _safe(review, 0)
    add("leads", n, f"{n} lead{'' if n == 1 else 's'} in review", "Show my leads in review with lead_tracker.")
    n = _safe(followups, 0)
    add("followups", n, f"{n} sales follow-up{'' if n == 1 else 's'} due", "Show sales follow-ups due today with sales_book.")
    n = _safe(overdue, 0)
    add("overdue", n, f"{n} overdue invoice{'' if n == 1 else 's'}", "Who owes me? List overdue invoices with sales_book.")
    return out


def _money() -> dict:
    from . import khata

    out = {"symbol": "Rs", "sales_today": "0", "sales_count": 0, "owed_invoices": "0", "owed_khata": "0", "khata_people": 0}

    def sym() -> str:
        from .office import business

        return business.profile().get("currency_symbol") or "Rs"

    def book() -> dict:
        from .sales import book as b

        return b.summary("today")

    out["symbol"] = _safe(sym, "Rs")
    s = _safe(book, {})
    if s:
        out["sales_today"], out["sales_count"], out["owed_invoices"] = s.get("total", "0"), s.get("sales", 0), s.get("owed_all", "0")
    rows = _safe(khata.owed, [])
    out["owed_khata"] = str(sum((r["owed"] for r in rows), Decimal(0)))
    out["khata_people"] = len(rows)
    return out


def _learned(now: float) -> dict:
    from . import skills

    all_ = _safe(skills.all_skills, [])
    start = _midnight(now)
    fast = [s for s in all_ if skills.speed_line(s)]
    best = max(fast, key=lambda s: s.first_s / max(1.0, s.seconds), default=None)
    return {"skills": len(all_), "new_today": sum(1 for s in all_ if (s.created or 0) >= start),
            "best": {"name": best.name, "speed": skills.speed_line(best)} if best else None}


def _rate_file():
    return config.DATA_DIR / "ledger.json"


def hourly_rate() -> Decimal:
    """What an hour of the person's work is worth (Today screen, voice "my hourly rate is 1500"), else
    JARVIS_HOURLY_RATE, else 0 (time saved shown in minutes only)."""
    import json

    try:
        v = json.loads(_rate_file().read_text(encoding="utf-8")).get("hourly_rate", "")
    except (OSError, ValueError, AttributeError):
        v = ""
    try:
        return max(Decimal(0), Decimal(str(v or config._get("JARVIS_HOURLY_RATE", "0") or "0").replace(",", "")))
    except Exception:
        return Decimal(0)


def set_hourly_rate(value) -> Decimal:
    import json

    from . import khata

    rate = khata.amount(value)
    _rate_file().parent.mkdir(parents=True, exist_ok=True)
    _rate_file().write_text(json.dumps({"hourly_rate": str(rate)}), encoding="utf-8")
    return rate


def today(now: float | None = None) -> dict:
    now = now or time.time()
    rs = _safe(lambda: _receipts_today(now), [])
    saved_s = sum(_manual(r) for r in rs if r.get("status") not in ("failed", "cancelled") and not r.get("undone"))
    rate = hourly_rate()
    worth = (rate * Decimal(saved_s) / Decimal(3600)).quantize(Decimal("1")) if rate else None
    done = [{"id": r["id"], "goal": r.get("goal", ""), "when": time.strftime("%H:%M", time.localtime(r.get("ts", now))),
             "check": (r.get("check") or {}).get("state", "not_checked"), "can_undo": bool(r.get("can_undo")),
             "failed": r.get("status") in ("failed", "cancelled")} for r in rs[:30]]
    return {
        "date": time.strftime("%A %d %B", time.localtime(now)),
        "done": done,
        "done_count": len(rs),
        "waiting": _waiting(),
        "money": _money(),
        "saved_minutes": round(saved_s / 60),
        "saved_worth": str(worth) if worth is not None else "",
        "hourly_rate": str(rate) if rate else "",
        "learned": _learned(now),
    }


def text(d: dict | None = None) -> str:
    """The same in a few spoken-friendly lines."""
    d = d or today()
    m = d["money"]
    sym = m["symbol"]
    parts = [f"Today ({d['date']}): I finished {d['done_count']} job{'' if d['done_count'] == 1 else 's'}"
             + (f", about {d['saved_minutes']} minutes of work" if d["saved_minutes"] else "")
             + (f" (worth {sym} {int(Decimal(d['saved_worth'])):,} at your rate)" if d["saved_worth"] else "") + "."]
    if d["waiting"]:
        parts.append("Waiting for you: " + "; ".join(w["text"] for w in d["waiting"]) + ".")
    else:
        parts.append("Nothing is waiting for you.")
    money = []
    if Decimal(m["sales_today"] or 0):
        money.append(f"sales today {sym} {Decimal(m['sales_today']):,.0f} ({m['sales_count']})")
    if Decimal(m["owed_invoices"] or 0):
        money.append(f"owed on invoices {sym} {Decimal(m['owed_invoices']):,.0f}")
    if Decimal(m["owed_khata"] or 0):
        money.append(f"udhaar in the khata {sym} {Decimal(m['owed_khata']):,.0f} from {m['khata_people']} people")
    if money:
        parts.append("Money: " + "; ".join(money) + ".")
    if d["learned"].get("best"):
        parts.append(f"Fastest learned task: {d['learned']['best']['name']} ({d['learned']['best']['speed']}).")
    if not d["hourly_rate"]:
        parts.append("Tell me your hourly rate and I'll show time saved in rupees too.")
    return "\n".join(parts)
