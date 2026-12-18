"""
Khata: the udhaar book a shop keeps, by voice. "Ali ke 5,000 likh do", "Ali ne 2,000 de diye", "kis kis ka udhaar
baqi hai?", "sab ko yaad dila do".

Every entry is one line in DATA_DIR/khata/khata.json: who, gave (udhaar given, they owe more) or got (they paid),
the amount as an exact decimal string, a note and the time. Balances are always computed from the entries, never
stored, so an entry can be taken back (undo_last) without anything drifting. Reminders are written per person, in
Urdu or English, with the amount and the date in them; they go out through whatsapp_send, which asks the user and
refuses to send the same text twice. Nothing here sends anything by itself.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from decimal import Decimal
from pathlib import Path

from . import config

_lock = threading.Lock()
MAX_ENTRIES = 20000


def _path() -> Path:
    d = config.DATA_DIR / "khata"
    d.mkdir(parents=True, exist_ok=True)
    return d / "khata.json"


def _load() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("people"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"people": {}}


def _save(data: dict) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def key(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


_WORDS = {"k": 1000, "hazar": 1000, "hazaar": 1000, "hajar": 1000, "thousand": 1000, "lakh": 100000, "lac": 100000,
          "lakhs": 100000, "crore": 10000000, "sau": 100, "hundred": 100}


def amount(value) -> Decimal:
    """5000, '5,000', 'Rs 5,000', '5k', '2.5 lakh', '5 hazar', '۵۰۰۰' -> Decimal. Raises ValueError."""
    if isinstance(value, int | float | Decimal):
        d = Decimal(str(value))
    else:
        t = str(value or "").strip().lower()
        t = t.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        t = re.sub(r"\b(rs\.?|pkr|rupees?|rupay|rupaye|روپے)\b", " ", t).replace(",", "").strip()
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([a-z]+)?", t)
        if not m:
            raise ValueError(f"'{value}' isn't an amount.")
        d = Decimal(m.group(1))
        if m.group(2):
            if m.group(2) not in _WORDS:
                raise ValueError(f"'{value}' isn't an amount.")
            d *= _WORDS[m.group(2)]
    if d <= 0 or d > Decimal("1e12"):
        raise ValueError("The amount has to be more than zero.")
    return d.quantize(Decimal("0.01")) if d != d.to_integral() else d.to_integral()


def money(d: Decimal) -> str:
    try:
        from .office import business

        sym = business.profile().get("currency_symbol") or "Rs"
    except Exception:
        sym = "Rs"
    q = d.quantize(Decimal("0.01"))
    txt = f"{q:,.2f}".rstrip("0").rstrip(".") if q != q.to_integral() else f"{int(q):,}"
    return f"{sym} {txt}"


def _person(data: dict, name: str, phone: str = "") -> dict:
    k = key(name)
    if not k:
        raise ValueError("Whose account? Give a name.")
    p = data["people"].setdefault(k, {"name": name.strip()[:60], "phone": "", "entries": []})
    if phone:
        p["phone"] = re.sub(r"[^\d+]", "", phone)[:20]
    return p


def _match(data: dict, name: str) -> dict | None:
    """The person by exact name, else the only one whose name starts with / contains it ('Ali' -> 'Ali Traders')."""
    k = key(name)
    if not k:
        return None
    if k in data["people"]:
        return data["people"][k]
    hits = [p for kk, p in data["people"].items() if kk.startswith(k)] or [p for kk, p in data["people"].items() if k in kk]
    return hits[0] if len(hits) == 1 else None


def find(name: str) -> dict | None:
    return _match(_load(), name)


def add(name: str, value, kind: str = "gave", note: str = "", phone: str = "", now: float | None = None) -> dict:
    """kind 'gave' = udhaar given (they owe more); 'got' = they paid. Returns {name, entry, balance}."""
    if kind not in ("gave", "got"):
        raise ValueError("kind is 'gave' (udhaar given) or 'got' (payment received).")
    amt = amount(value)
    with _lock:
        data = _load()
        p = _match(data, name) or _person(data, name, phone)
        if phone:
            p["phone"] = re.sub(r"[^\d+]", "", phone)[:20]
        e = {"id": uuid.uuid4().hex[:10], "at": now or time.time(), "kind": kind, "amount": str(amt), "note": note.strip()[:120]}
        p["entries"].append(e)
        if sum(len(x["entries"]) for x in data["people"].values()) > MAX_ENTRIES:
            raise ValueError("The khata is full; export and clear old entries first.")
        _save(data)
    return {"name": p["name"], "entry": e, "balance": balance(p)}


def balance(p: dict) -> Decimal:
    total = Decimal(0)
    for e in p.get("entries", []):
        a = Decimal(e["amount"])
        total += a if e["kind"] == "gave" else -a
    return total


def undo_last(name: str = "") -> str:
    with _lock:
        data = _load()
        if name:
            one = _match(data, name)
            if one is None:
                return f"No khata for '{name}'."
            people = [one]
        else:
            people = list(data["people"].values())
        latest = max(((p, e) for p in people for e in p["entries"]), key=lambda pe: pe[1]["at"], default=None)
        if latest is None:
            return "There's nothing in the khata to take back."
        p, e = latest
        p["entries"].remove(e)
        _save(data)
    word = "udhaar" if e["kind"] == "gave" else "payment"
    return f"Took back {p['name']}'s {word} of {money(Decimal(e['amount']))}. Balance now {money(balance(p))}."


def owed() -> list[dict]:
    """Everyone who still owes, biggest first: {name, phone, owed, since, last_paid}."""
    out = []
    for p in _load()["people"].values():
        b = balance(p)
        if b <= 0:
            continue
        gave = [e["at"] for e in p["entries"] if e["kind"] == "gave"]
        got = [e["at"] for e in p["entries"] if e["kind"] == "got"]
        out.append({"name": p["name"], "phone": p.get("phone", ""), "owed": b, "since": min(gave) if gave else 0,
                    "last_paid": max(got) if got else 0})
    return sorted(out, key=lambda r: -r["owed"])


def total_owed() -> Decimal:
    return sum((r["owed"] for r in owed()), Decimal(0))


def statement(name: str, n: int = 10) -> str:
    p = find(name)
    if p is None:
        return f"No khata for '{name}'."
    lines = []
    for e in p["entries"][-n:]:
        when = time.strftime("%d %b", time.localtime(e["at"]))
        sign = "+" if e["kind"] == "gave" else "-"
        lines.append(f"{when}  {sign}{money(Decimal(e['amount']))}" + (f"  ({e['note']})" if e["note"] else ""))
    return f"{p['name']}: {money(balance(p))} baqi.\n" + "\n".join(lines)


def reminder(row: dict, urdu: bool, today: float | None = None) -> str:
    """A short, polite reminder with the amount and today's date (so a weekly one is never the same text twice)."""
    when = time.strftime("%d %b", time.localtime(today or time.time()))
    shop = ""
    try:
        from .office import business

        shop = (business.profile().get("company") or "").strip()
    except Exception:
        shop = ""
    amt = money(row["owed"])
    if urdu:
        return (f"السلام علیکم {row['name']}، {when} تک آپ کا {amt} کا حساب باقی ہے۔ "
                f"جب سہولت ہو ادا کر دیں۔ شکریہ" + (f" — {shop}" if shop else ""))
    return (f"Assalam o Alaikum {row['name']}, as of {when} your balance with us is {amt}. "
            "Please clear it when convenient. Thank you" + (f" - {shop}" if shop else "") + ".")


def summary_text(limit: int = 12) -> str:
    rows = owed()
    if not rows:
        return "Nobody owes anything right now."
    lines = [f"{r['name']}: {money(r['owed'])}" + (f" (since {time.strftime('%d %b', time.localtime(r['since']))})"
             if r["since"] else "") for r in rows[:limit]]
    more = f"\n...and {len(rows) - limit} more." if len(rows) > limit else ""
    return f"{len(rows)} people owe {money(total_owed())} in total:\n" + "\n".join(lines) + more
