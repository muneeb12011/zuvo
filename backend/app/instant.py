"""
Instant answers: simple messages answered in code, in milliseconds, with no AI model and no internet.

"hi", "thanks", "what time is it", "what's today's date", "15% of 2300", "(120*3)/4", "convert 5 km to miles",
"how much battery", "what can you do": none of these needs a model. Sending them through the full agent cost a
4,000-token system prompt, 7,000 tokens of tool definitions and a free-tier model that sometimes "thinks" for
seconds or waits on a rate limit. Here they come back at once, the same way online or offline.

Only whole messages that match a pattern exactly are answered here; anything with more in it ("what time is my
meeting", "hi, email Ali") goes to the agent as before. Replies follow the language lock (languages.py): Urdu mode
answers in Urdu. JARVIS_INSTANT=off turns it off.

offline_reply() is what Zuvo says when no AI provider can be reached at all: what still works without internet,
and anything it already knows about the question from your saved memories, instead of an error.
"""

from __future__ import annotations

import ast
import datetime as dt
import operator
import os
import re

from . import config, languages

# Brackets and a leading minus are part of a sum ("(120*3)/4", "-5 c to f"), not noise to strip.
_CLEAN = re.compile(r"^[^\w(\-]*(?:(?:hey|hi|hello|ok|okay|please|pls|zuvo|jarvis|bro|yaar)\W+)*|[^\w)]+$", re.I)


def enabled() -> bool:
    return os.environ.get("JARVIS_INSTANT", "on").strip().lower() not in ("off", "0", "false", "no")


def _ur() -> bool:
    return languages.reply_language() == "ur"


def _say(en: str, ur: str) -> str:
    return ur if _ur() else en


# ------------------------------------------------------------------ small talk

_GREET = re.compile(r"^(hi+|hello+|hey+|salam|salaam|assalam ?o? ?alaikum|aoa|good (morning|afternoon|evening)|yo)$", re.I)
_THANKS = re.compile(r"^(thanks?( you)?( so much| a lot)?|thank u|thx|ty|shukriya|shukria|jazakallah|great,? thanks?)$", re.I)
_HOW = re.compile(r"^(how are you( doing)?|how r u|how's it going|kya haal hai|kaise ho|kese ho|aap kaise hain)$", re.I)
_WHO = re.compile(r"^(who are you|what are you|what is your name|what's your name|tum kaun ho|aap kaun hain|apna naam batao)$", re.I)
_CAN = re.compile(r"^(what can you do|what do you do|help|how can you help( me)?|tum kya kar sakte ho|kya kar sakte ho)$", re.I)
_BYE = re.compile(r"^(bye|goodbye|good night|see you|khuda hafiz|allah hafiz)$", re.I)


def _small_talk(t: str) -> str | None:
    you = config.address()
    name = config.ASSISTANT_NAME
    if _GREET.match(t):
        hour = dt.datetime.now().astimezone().hour  # the PC's own clock and time zone
        if 5 <= hour < 22:
            part = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
            en = f"Good {part}, {you}. What can I do for you?"
        else:  # 10 pm to 5 am: not "good morning" at 2 am
            en = f"Hi {you}, up late? What can I do for you?"
        return _say(en, f"السلام علیکم {you}۔ بتائیں، میں کیا کروں؟")
    if _THANKS.match(t):
        return _say(f"Any time, {you}.", "کوئی بات نہیں۔")
    if _HOW.match(t):
        return _say(f"All good and ready to work, {you}. What's next?", "میں ٹھیک ہوں اور کام کے لیے تیار ہوں۔ بتائیں؟")
    if _WHO.match(t):
        return _say(f"I'm {name}, your assistant on this PC. I can use your apps, files, browser and email for you.",
                    f"میں {name} ہوں، اس کمپیوٹر پر آپ کا اسسٹنٹ۔ میں آپ کی ایپس، فائلیں، براؤزر اور ای میل استعمال کر سکتا ہوں۔")
    if _CAN.match(t):
        return _say(
            "I do the work on your PC: use your apps, make and fix Excel and Word files, invoices, payroll and bank "
            "matching, find leads, answer WhatsApp customers, keep your khata, and learn any task you show me once. I can "
            "work at night or while you're away, and you can message me from WhatsApp or the phone app. Say "
            "'aaj ka hisaab' to see what I did today.",
            "میں آپ کے کمپیوٹر پر کام کرتا ہوں: ایپس چلانا، ایکسل اور ورڈ فائلیں بنانا اور ٹھیک کرنا، انوائس، تنخواہ، بینک ملانا، "
            "لیڈز ڈھونڈنا، واٹس ایپ کے گاہکوں کو جواب، آپ کا کھاتہ، اور جو کام آپ ایک بار دکھائیں وہ سیکھنا۔ میں رات کو یا آپ کی "
            "غیر موجودگی میں بھی کام کر سکتا ہوں۔ \"آج کا حساب\" کہیں تو بتاؤں گا آج کیا کیا۔")
    if _BYE.match(t):
        return _say(f"Bye, {you}. I'm here when you need me.", "خدا حافظ۔ جب ضرورت ہو، میں یہیں ہوں۔")
    return None


# ------------------------------------------------------------------ time and date

_TIME = re.compile(r"^(what('s| is)( the)? time( now)?|what time is it( now)?|time( please| now)?|current time|"
                   r"tell me the time|time kya hai|kya time hai|kitne baje hain|waqt kya hai)$", re.I)
_DATE = re.compile(r"^(what('s| is)( the)? date( today)?|what('s| is) today'?s date|today'?s date|date( today)?|"
                   r"what day is (it|today)|which day is today|aaj kya date hai|aaj kon sa din hai|aaj kaunsa din hai)$", re.I)


def _clock(t: str) -> str | None:
    now = dt.datetime.now()
    if _TIME.match(t):
        return _say(f"It's {now.strftime('%I:%M %p').lstrip('0')}.", f"ابھی {now.strftime('%I:%M').lstrip('0')} بجے ہیں۔")
    if _DATE.match(t):
        return _say(f"Today is {now.strftime('%A, %d %B %Y')}.", f"آج {now.strftime('%d-%m-%Y')} ہے۔")
    return None


# ------------------------------------------------------------------ arithmetic and conversions

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Mod: operator.mod, ast.Pow: operator.pow, ast.FloorDiv: operator.floordiv}


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        v = _eval(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 12 or abs(left) > 1e6):
            raise ValueError("too big")
        return _OPS[type(node.op)](left, right)
    raise ValueError("not arithmetic")


def _num(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}"
    return f"{v:,.4f}".rstrip("0").rstrip(".")


_MATH_ASK = re.compile(r"^(?:what(?:'s| is)|calculate|compute|solve|kitna hai|kitne hain)?\s*(?P<e>[\d\s.,+\-*/x×÷%^()]+?)"
                       r"\s*(?:=|\?|equals?|kitna hai|kitne hain)?$", re.I)
_PERCENT = re.compile(r"^(?:what(?:'s| is)\s+)?(?P<p>\d+(?:\.\d+)?)\s*(?:%|percent)\s+of\s+(?P<n>[\d,]+(?:\.\d+)?)\??$", re.I)


def _math(t: str) -> str | None:
    m = _PERCENT.match(t)
    if m:
        p, n = float(m["p"]), float(m["n"].replace(",", ""))
        return _say(f"{_num(p)}% of {_num(n)} is {_num(p * n / 100)}.", f"{_num(n)} کا {_num(p)} فیصد {_num(p * n / 100)} ہے۔")
    m = _MATH_ASK.match(t)
    if not m or not re.search(r"\d\s*[+\-*/x×÷%^]\s*[\d(]", m["e"]):
        return None
    expr = m["e"].replace(",", "").replace("×", "*").replace("x", "*").replace("÷", "/").replace("^", "**")
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expr)
    try:
        value = _eval(ast.parse(expr.strip(), mode="eval").body)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError):
        return None
    return _say(f"{m['e'].strip()} = {_num(value)}", f"{m['e'].strip()} = {_num(value)}")


_UNITS: dict[str, tuple[str, float]] = {  # unit -> (kind, factor to the base unit)
    "km": ("len", 1000), "kilometer": ("len", 1000), "kilometers": ("len", 1000), "m": ("len", 1), "meter": ("len", 1),
    "meters": ("len", 1), "cm": ("len", 0.01), "mm": ("len", 0.001), "mile": ("len", 1609.344), "miles": ("len", 1609.344),
    "ft": ("len", 0.3048), "foot": ("len", 0.3048), "feet": ("len", 0.3048), "inch": ("len", 0.0254),
    "inches": ("len", 0.0254), "in": ("len", 0.0254), "yard": ("len", 0.9144), "yards": ("len", 0.9144),
    "kg": ("mass", 1), "kgs": ("mass", 1), "kilogram": ("mass", 1), "kilograms": ("mass", 1), "g": ("mass", 0.001),
    "gram": ("mass", 0.001), "grams": ("mass", 0.001), "lb": ("mass", 0.45359237), "lbs": ("mass", 0.45359237),
    "pound": ("mass", 0.45359237), "pounds": ("mass", 0.45359237), "oz": ("mass", 0.028349523125),
    "ounce": ("mass", 0.028349523125), "ounces": ("mass", 0.028349523125),
    "l": ("vol", 1), "liter": ("vol", 1), "liters": ("vol", 1), "litre": ("vol", 1), "litres": ("vol", 1),
    "ml": ("vol", 0.001), "gallon": ("vol", 3.785411784), "gallons": ("vol", 3.785411784),
    "gb": ("data", 1024), "mb": ("data", 1), "tb": ("data", 1024 * 1024), "kb": ("data", 1 / 1024),
}
_CONVERT = re.compile(r"^(?:convert\s+|how many\s+(?P<to1>[a-z]+)\s+(?:is|are|in)\s+)?(?P<n>-?\d+(?:\.\d+)?)\s*"
                      r"(?P<from>[a-z°]+)(?:\s+(?:to|in|into)\s+(?P<to>[a-z°]+))?\??$", re.I)
_TEMP = {"c": "c", "celsius": "c", "°c": "c", "f": "f", "fahrenheit": "f", "°f": "f"}


def _convert(t: str) -> str | None:
    m = _CONVERT.match(t)
    if not m:
        return None
    to = (m["to"] or m["to1"] or "").lower()
    src = m["from"].lower()
    if not to:
        return None
    n = float(m["n"])
    if src in _TEMP and to in _TEMP:
        a, b = _TEMP[src], _TEMP[to]
        if a == b:
            return None
        v = n * 9 / 5 + 32 if a == "c" else (n - 32) * 5 / 9
        return f"{_num(n)} °{a.upper()} = {_num(round(v, 2))} °{b.upper()}"
    if src not in _UNITS or to not in _UNITS or _UNITS[src][0] != _UNITS[to][0]:
        return None
    v = n * _UNITS[src][1] / _UNITS[to][1]
    return f"{_num(n)} {src} = {_num(round(v, 4))} {to}"


# ------------------------------------------------------------------ this PC

_BATTERY = re.compile(r"^(how much battery( is left| do i have)?|battery( level| status| left)?|battery kitni hai|"
                      r"what('s| is) (my|the) battery( level)?)$", re.I)
_DISK = re.compile(r"^(how much (free )?(disk |storage )?space( is left| do i have)?( on (my )?(pc|c|c drive))?|"
                   r"(free )?disk space|storage left)$", re.I)


def _pc(t: str) -> str | None:
    try:
        import psutil
    except Exception:
        return None
    if _BATTERY.match(t):
        b = psutil.sensors_battery()
        if b is None:
            return _say("This PC has no battery (it's on mains power).", "اس کمپیوٹر میں بیٹری نہیں ہے۔")
        plug = _say(", charging" if b.power_plugged else "", "، چارج ہو رہی ہے" if b.power_plugged else "")
        return _say(f"Battery is at {round(b.percent)}%{plug}.", f"بیٹری {round(b.percent)}% ہے{plug}۔")
    if _DISK.match(t):
        root = os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"
        u = psutil.disk_usage(root)
        free = u.free / 1024**3
        return _say(f"{free:.0f} GB free of {u.total / 1024**3:.0f} GB on {root.rstrip(chr(92))}.",
                    f"{root.rstrip(chr(92))} پر {u.total / 1024**3:.0f} GB میں سے {free:.0f} GB خالی ہے۔")
    return None


def answer(text: str) -> str | None:
    """The reply for a simple message, or None to let the agent handle it."""
    if not enabled():
        return None
    raw = (text or "").strip()
    if not raw or len(raw) > 80 or "\n" in raw:
        return None
    t = _CLEAN.sub("", raw).strip()
    if not t:
        t = (re.split(r"\W+", raw.strip(" !.?,")) or [""])[0]  # "hi", "Hi Zuvo!": the greeting itself
    t = " ".join(t.split())
    for fn in (_small_talk, _clock, _math, _convert, _pc):
        try:
            out = fn(t)
        except Exception:
            out = None
        if out:
            return out
    return None


def offline_reply(text: str) -> str:
    """No AI provider can be reached: what still works, and what Zuvo already knows about the question."""
    known = ""
    try:
        from . import memories

        block = memories.prompt_block(text) or ""
        facts = [ln.strip("- ").strip() for ln in block.splitlines() if ln.strip().startswith("-")][:3]
        if facts:
            known = _say("\nWhat I already know about that: " + "; ".join(facts) + ".",
                         "\nاس بارے میں مجھے یہ معلوم ہے: " + "؛ ".join(facts) + "۔")
    except Exception:
        known = ""
    return _say(
        "I can't reach my AI right now (no internet, or every AI key is out of quota), so I can't think this one "
        "through. Without it I can still open apps and folders, set the volume, make folders, run your saved skills "
        "and shortcuts, and tell you the time, the date, sums and conversions." + known,
        "ابھی میں اپنی AI تک نہیں پہنچ پا رہا (انٹرنیٹ نہیں یا ہر AI key کا کوٹا ختم ہے)، اس لیے یہ سوال حل نہیں کر سکتا۔ "
        "اس کے بغیر بھی میں ایپس اور فولڈر کھول سکتا ہوں، آواز کم زیادہ، فولڈر بنانا، محفوظ skills اور shortcuts چلانا، "
        "اور وقت، تاریخ، حساب اور تبدیلیاں بتا سکتا ہوں۔" + known)
