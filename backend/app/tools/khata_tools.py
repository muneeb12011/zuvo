"""Khata / udhaar by voice (khata.py), and the Today screen as a tool (ledger.py).

khata          write udhaar given or a payment received, show balances, take the last entry back
khata_remind   polite reminders (Urdu or English) for everyone who owes, ready for whatsapp_send
todays_ledger  "aaj ka hisaab": what Zuvo did today, what waits for you, money due, time saved
"""

from __future__ import annotations

from .. import khata, languages
from . import ToolResult, tool


@tool(
    "khata",
    "The shop's udhaar book (khata). action=gave: write udhaar given to someone ('Ali ke 5000 likh do' -> gave, "
    "Ali, 5000). action=got: they paid ('Ali ne 2000 diye'). action=balance: one person's balance and last entries, "
    "or with no name everyone who owes ('kis kis ka udhaar baqi hai'). action=undo: take back the last entry (of that "
    "person, if named). Amounts like 5000, '5k', '2 lakh', '5 hazar' all work.",
    {
        "action": {"type": "string", "enum": ["gave", "got", "balance", "undo"]},
        "name": {"type": "string"},
        "amount": {"type": "string"},
        "note": {"type": "string"},
        "phone": {"type": "string", "description": "WhatsApp number, if the user gives one"},
    },
    ["action"],
    category="smallbiz",
    mutates=True,
)
def khata_tool(action: str, name: str = "", amount: str = "", note: str = "", phone: str = "") -> ToolResult:
    a = (action or "").strip().lower()
    try:
        if a in ("gave", "got"):
            if not name or not amount:
                return ToolResult("Say who and how much, e.g. 'Ali ke 5000 likh do'.", ok=False)
            res = khata.add(name, amount, a, note, phone)
            what = "udhaar" if a == "gave" else "payment"
            return ToolResult(f"Wrote {res['name']}'s {what} of {khata.money(khata.amount(amount))}. "
                              f"{res['name']} now owes {khata.money(res['balance'])}.", ui={"type": "khata_changed"})
        if a == "balance":
            return ToolResult(khata.statement(name) if name else khata.summary_text())
        if a == "undo":
            return ToolResult(khata.undo_last(name), ui={"type": "khata_changed"})
    except ValueError as e:
        return ToolResult(str(e), ok=False)
    return ToolResult("action is gave, got, balance or undo.", ok=False)



@tool(
    "khata_remind",
    "Write a polite payment reminder for everyone who owes (or one name), with the amount and today's date, in "
    "Urdu or English. Show them to the user as one list; send the ones they approve with whatsapp_send (chat = the "
    "person's WhatsApp name). Never sends by itself.",
    {"name": {"type": "string"}, "language": {"type": "string", "enum": ["auto", "ur", "en"]},
     "min_amount": {"type": "string", "description": "Skip balances below this"}},
    [],
    category="smallbiz",
)
def khata_remind(name: str = "", language: str = "auto", min_amount: str = "") -> ToolResult:
    rows = khata.owed()
    if name:
        p = khata.find(name)
        rows = [r for r in rows if p and khata.key(r["name"]) == khata.key(p["name"])]
    if min_amount:
        try:
            floor = khata.amount(min_amount)
            rows = [r for r in rows if r["owed"] >= floor]
        except ValueError:
            pass
    if not rows:
        return ToolResult("Nobody to remind: no one owes anything" + (f" ({name})" if name else "") + ".")
    urdu = language == "ur" or (language in ("", "auto") and languages.reply_language() == "ur")
    lines = [f"{i}. To {r['name']}{' (' + r['phone'] + ')' if r['phone'] else ''}:\n   {khata.reminder(r, urdu)}"
             for i, r in enumerate(rows[:25], 1)]
    return ToolResult(f"{len(rows)} reminder(s), {khata.money(khata.total_owed())} owed in total. Show these to the "
                      "user; send only the ones they approve, each with whatsapp_send:\n" + "\n".join(lines))


@tool(
    "todays_ledger",
    "'Aaj ka hisaab' / 'what did you do today': jobs Zuvo finished today, what waits for the user (drafts to "
    "approve, leads in review, follow-ups, overdue invoices), money (sales today, owed on invoices and in the khata), "
    "and time saved (an estimate). hourly_rate saves what an hour of the user's work is worth, to show it in rupees.",
    {"hourly_rate": {"type": "string", "description": "Only when the user tells you their rate"}},
    [],
    category="smallbiz",
)
def todays_ledger(hourly_rate: str = "") -> ToolResult:
    from .. import ledger

    note = ""
    if hourly_rate:
        try:
            note = f"Saved your rate: {khata.money(ledger.set_hourly_rate(hourly_rate))} an hour.\n"
        except ValueError as e:
            return ToolResult(str(e), ok=False)
    d = ledger.today()
    return ToolResult(note + ledger.text(d), ui={"type": "ledger", "ledger": d, "open": True})


@tool(
    "whatsapp_remote",
    "WhatsApp remote control: the user sends 'Zuvo ...' in their OWN WhatsApp chat ('Message yourself', the chat "
    "whose name ends with '(You)') from anywhere, and Zuvo does it on this PC and answers in that chat. action=on "
    "needs chat = that chat's exact name as WhatsApp shows it (ask the user if you don't know it). action=off stops "
    "it. action=status says if it's on. Approvals still happen on the PC or the paired phone.",
    {
        "action": {"type": "string", "enum": ["on", "off", "status"]},
        "chat": {"type": "string", "description": "the user's own chat name, e.g. 'Muneeb (You)'"},
    },
    ["action"],
    category="smallbiz",
    mutates=True,
)
def whatsapp_remote(action: str, chat: str = "") -> ToolResult:
    from .. import wa_remote

    a = (action or "").strip().lower()
    try:
        if a == "on":
            changes: dict = {"on": True}
            if chat.strip():
                changes["chat"] = chat.strip()
            d = wa_remote.configure(changes)
            return ToolResult(f"WhatsApp remote is on. In your own chat '{d['chat']}', send a message that starts with "
                              f"'Zuvo', like 'Zuvo aaj ka hisaab'. I check every {d['seconds']} seconds while the PC is "
                              "on and answer in the same chat. Messages already there won't run.")
        if a == "off":
            wa_remote.configure({"on": False})
            return ToolResult("WhatsApp remote is off.")
        d = wa_remote.public()
        if not d["on"]:
            return ToolResult("WhatsApp remote is off." + (f" Your chat is set to '{d['chat']}'." if d["chat"] else ""))
        return ToolResult(f"WhatsApp remote is on for '{d['chat']}', checked every {d['seconds']} seconds.")
    except ValueError as e:
        return ToolResult(str(e), ok=False)
