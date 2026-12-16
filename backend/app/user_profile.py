"""
Who the user is: the profile the setup wizard asks for and every prompt uses.

Name, city and how to address them stay where they always were (config, .env, settings) so nothing that already
reads them changes. Everything else lives here, as one JSON value in memory.db (it survives updates and is
editable from Settings > About you, or by just telling Zuvo):

  field    which kind of work they do, picked from FIELDS (software, business, student, teacher ...). Nothing in
           Zuvo assumes a software developer: feeds, suggestions and examples follow this (2026-12-16)
  level    how comfortable they are with computers, from LEVELS (new ... expert): how much Zuvo explains
  role     who they are in their own words ("Founder of a small agency", "Final-year CS student")
  work     what they are working on right now
  stack    tools, languages and apps they use every day
  focus    what they want Zuvo to help with most (chips from FOCUS, or their own words)
  tone     how Zuvo should talk to them (one of TONES)
  about    anything else Zuvo should always keep in mind

The agent gets prompt_block() on every call. Talk reads the config mirror (sync_config).
"""

from __future__ import annotations

import json
import re
import time

from . import config, memory

_KV = "profile"

# Field -> max length. Lists are capped per item and in count.
_TEXT = {"role": 120, "work": 400, "about": 600}
_LIST_ITEM = 40
_LIST_MAX = 20

TONES = {
    "friendly": "Warm and relaxed, like a colleague who knows them well.",
    "professional": "Polite and businesslike. No jokes, no slang.",
    "brief": "As few words as possible. Results first, no small talk.",
    "playful": "Light, dry humour and a bit of banter, but never at the cost of getting the job done.",
}
DEFAULT_TONE = "friendly"

# The kinds of work people pick at setup. Each one brings its own suggestions (goals = "what should I help with",
# tools = everyday apps) and the topics Feeds looks for. Only "tech" fields get the developer feeds (discover.py).
FIELDS: list[dict] = [
    {"id": "software", "label": "Software & IT", "hint": "Developer, IT support, data, DevOps", "tech": True,
     "goals": ["Coding help", "Fixing errors", "Git and GitHub", "Deploys and servers", "Finding clients or jobs",
               "Learning new tech"],
     "tools": ["Python", "JavaScript", "TypeScript", "React", "Node.js", "Java", "C#", "SQL", "VS Code",
               "Git and GitHub", "Docker"],
     "topics": ["software engineering", "programming", "AI tools for developers"]},
    {"id": "business", "label": "Business owner / shop", "hint": "Shop, trading, a small company",
     "goals": ["Invoices and quotes", "Stock and orders", "Replying to customers on WhatsApp", "Bank and expenses",
               "Staff and payroll", "Daily sales summary"],
     "tools": ["Excel", "WhatsApp", "Gmail", "Google Sheets", "Facebook", "Canva"],
     "topics": ["small business", "entrepreneurship", "retail business"]},
    {"id": "sales", "label": "Sales & marketing", "hint": "Leads, ads, social media, CRM",
     "goals": ["Finding leads", "Outreach and follow-ups", "Social media posts", "Email campaigns", "Sales reports",
               "Updating the CRM"],
     "tools": ["LinkedIn", "Facebook", "Instagram", "HubSpot", "Gmail", "Canva", "Excel"],
     "topics": ["digital marketing", "sales strategy", "social media marketing"]},
    {"id": "freelance", "label": "Freelancer / agency", "hint": "Client work of any kind",
     "goals": ["Finding clients", "Proposals", "Client emails", "Invoices", "Tracking projects", "Portfolio"],
     "tools": ["Gmail", "LinkedIn", "Fiverr", "Upwork", "Notion", "Google Drive", "Canva"],
     "topics": ["freelancing", "remote work", "getting clients"]},
    {"id": "creator", "label": "Content creator", "hint": "YouTube, TikTok, Instagram, writing",
     "goals": ["Video ideas", "Scripts", "Captions and hashtags", "Thumbnails", "Upload schedule",
               "Replying to comments"],
     "tools": ["YouTube", "TikTok", "Instagram", "CapCut", "Canva", "Premiere Pro"],
     "topics": ["content creation", "YouTube growth", "social media trends"]},
    {"id": "student", "label": "Student", "hint": "School, college or university",
     "goals": ["Study plans", "Explaining topics", "Notes and summaries", "Assignments", "Exam prep",
               "Finding my direction"],
     "tools": ["Google Docs", "Word", "PowerPoint", "YouTube", "Notion", "Google Classroom"],
     "topics": ["study tips", "online courses", "scholarships"]},
    {"id": "teacher", "label": "Teacher / education", "hint": "Teaching, tutoring, training",
     "goals": ["Lesson plans", "Quizzes and tests", "Marking", "Messages to parents", "Slides", "Student records"],
     "tools": ["Word", "PowerPoint", "Excel", "Google Classroom", "Google Forms", "Zoom"],
     "topics": ["teaching ideas", "education technology", "classroom activities"]},
    {"id": "office", "label": "Office & admin", "hint": "Emails, documents, spreadsheets",
     "goals": ["Emails", "Documents and letters", "Spreadsheets", "Meetings and notes", "Organising files",
               "Data entry"],
     "tools": ["Outlook", "Word", "Excel", "Teams", "Gmail", "Google Drive"],
     "topics": ["productivity tips", "Microsoft Office tips", "workplace skills"]},
    {"id": "finance", "label": "Finance & accounting", "hint": "Books, tax, payroll, reports",
     "goals": ["Bank reconciliation", "Invoices", "Expense reports", "Tax preparation", "Payroll",
               "Financial reports"],
     "tools": ["Excel", "QuickBooks", "Tally", "Google Sheets", "Outlook"],
     "topics": ["accounting", "personal finance", "tax news"]},
    {"id": "health", "label": "Healthcare", "hint": "Clinic, pharmacy, care work",
     "goals": ["Appointments", "Letters and forms", "Research summaries", "Notes", "Schedules", "Emails"],
     "tools": ["Word", "Excel", "Gmail", "WhatsApp", "Zoom"],
     "topics": ["healthcare news", "medical research"]},
    {"id": "design", "label": "Design & creative", "hint": "Graphics, UI, video, photography",
     "goals": ["Mood boards", "Client feedback", "Exporting files", "Portfolio", "Social posts", "Finding clients"],
     "tools": ["Figma", "Photoshop", "Illustrator", "Canva", "Behance", "Dribbble"],
     "topics": ["graphic design", "UI design", "design trends"]},
    {"id": "other", "label": "Something else", "hint": "Tell me in your own words below",
     "goals": [], "tools": [], "topics": []},
]
_FIELD = {f["id"]: f for f in FIELDS}

# How comfortable they are with computers: how much Zuvo explains.
LEVELS = {
    "new": ("New to computers", "Explain every step in plain everyday words, one step at a time, and say exactly where "
            "to click. No jargon (folder path, browser tab, file extension...) without a short explanation. Check "
            "they're happy before moving on."),
    "basic": ("I know the basics", "Use plain words and explain anything technical in a short sentence."),
    "comfortable": ("Comfortable", "Normal explanations; skip the very basics."),
    "expert": ("Power user", "Be brief and precise. Skip basics and explanations they didn't ask for."),
}

# With no field chosen yet: a broad mix for anyone, coding only one choice among many.
FOCUS = [
    "Emails",
    "Documents and letters",
    "Spreadsheets",
    "Organising files",
    "Research",
    "Writing",
    "Meetings and notes",
    "Social media",
    "Studying",
    "Customers and sales",
    "Design",
    "Coding",
]
STACK_SUGGESTIONS = [
    "Chrome",
    "WhatsApp",
    "Gmail",
    "Outlook",
    "Word",
    "Excel",
    "Google Drive",
    "YouTube",
    "Facebook",
    "Instagram",
    "LinkedIn",
    "Canva",
    "Zoom",
    "VS Code",
]

_ROLE_SUGGESTIONS = [
    "Shop owner",
    "Student",
    "Teacher",
    "Freelancer",
    "Software developer",
    "Accountant",
    "Marketer",
    "Content creator",
    "Designer",
    "Office manager",
    "Founder",
]

# Words that mean a technical person when no field has been picked (installs from before the question existed).
_TECH_WORDS = re.compile(
    r"\b(python|javascript|typescript|react|node(\.js)?|next\.js|java|c#|c\+\+|golang|go|rust|sql|vs ?code|git(hub)?|"
    r"docker|kubernetes|aws|django|fastapi|flask|developer|engineer(ing)?|programmer|devops|coding|software|mern)\b",
    re.I)


def _clean_text(value, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit].rstrip()


def _clean_list(value) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[,\n;]+", value)
    out: list[str] = []
    seen: set[str] = set()
    for item in value or []:
        t = _clean_text(item, _LIST_ITEM)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
        if len(out) >= _LIST_MAX:
            break
    return out


def _empty() -> dict:
    return {"field": "", "level": "", "role": "", "work": "", "stack": [], "focus": [], "tone": DEFAULT_TONE,
            "about": "", "updated": 0}


def get() -> dict:
    """The stored profile, always with every field present."""
    out = _empty()
    try:
        raw = json.loads(memory.kv_get(_KV, "{}") or "{}")
    except (json.JSONDecodeError, TypeError):
        raw = {}
    if isinstance(raw, dict):
        for k in _TEXT:
            out[k] = _clean_text(raw.get(k, ""), _TEXT[k])
        out["stack"] = _clean_list(raw.get("stack"))
        out["focus"] = _clean_list(raw.get("focus"))
        tone = str(raw.get("tone") or "").strip().lower()
        out["tone"] = tone if tone in TONES else DEFAULT_TONE
        field = str(raw.get("field") or "").strip().lower()
        out["field"] = field if field in _FIELD else ""
        level = str(raw.get("level") or "").strip().lower()
        out["level"] = level if level in LEVELS else ""
        out["updated"] = raw.get("updated") or 0
    return out


def update(values: dict, merge_lists: bool = False) -> dict:
    """Change some fields. Unknown keys are ignored. With merge_lists, stack and focus are added to, not replaced.
    An explicit empty string or empty list clears a field. Returns the new profile."""
    cur = get()
    changed = False
    for k, limit in _TEXT.items():
        if k in values and values[k] is not None:
            cur[k] = _clean_text(values[k], limit)
            changed = True
    for k in ("stack", "focus"):
        if k in values and values[k] is not None:
            new = _clean_list(values[k])
            cur[k] = _clean_list(cur[k] + new) if merge_lists else new
            changed = True
    if values.get("tone"):
        tone = str(values["tone"]).strip().lower()
        if tone in TONES:
            cur["tone"] = tone
            changed = True
    for k, allowed in (("field", _FIELD), ("level", LEVELS)):
        if k in values and values[k] is not None:
            v = str(values[k]).strip().lower()
            if v == "" or v in allowed:
                cur[k] = v
                changed = True
    if changed:
        cur["updated"] = int(time.time())
        memory.kv_set(_KV, json.dumps(cur, ensure_ascii=False))
        sync_config(cur)
    return cur


def sync_config(p: dict | None = None) -> None:
    """Mirror the profile onto config (USER_ROLE, USER_STACK, USER_WORK, USER_ABOUT) for code that reads it there,
    such as Talk's persona."""
    try:
        p = p or get()
    except Exception:  # no database yet (first start, tests): leave config as it is
        return
    config.USER_ROLE = p["role"]
    config.USER_STACK = ", ".join(p["stack"])
    config.USER_WORK = p["work"]
    about = p["about"]
    if p["focus"]:
        about = (about + " " if about else "") + "Wants help most with " + _join(p["focus"]).lower() + "."
    config.USER_ABOUT = about


def remove_from(field: str, items) -> dict:
    """Take items out of stack or focus (case-insensitive)."""
    if field not in ("stack", "focus"):
        return get()
    drop = {i.lower() for i in _clean_list(items)}
    cur = get()
    return update({field: [i for i in cur[field] if i.lower() not in drop]})


def suggestions(field: str = "") -> tuple[list[str], list[str]]:
    """(help-with suggestions, everyday-app suggestions) for a field; the general lists when none is picked."""
    f = _FIELD.get(field or "")
    if not f or not f["goals"]:
        return FOCUS, STACK_SUGGESTIONS
    tools = f["tools"] + [t for t in ("Chrome", "WhatsApp", "Gmail", "Excel") if t not in f["tools"]]
    return f["goals"], tools[:14]


def public() -> dict:
    """What the HUD shows and edits: the profile, the identity fields that live in config, and the choices."""
    p = get()
    focus_s, stack_s = suggestions(p["field"])
    return {
        **p,
        "name": config.USER_NAME,
        "call_me": config.USER_TITLE,
        "city": config.HOME_CITY,
        "tones": [{"id": k, "label": k.capitalize(), "hint": v} for k, v in TONES.items()],
        "fields": [{"id": f["id"], "label": f["label"], "hint": f["hint"],
                    "goals": suggestions(f["id"])[0], "tools": suggestions(f["id"])[1]} for f in FIELDS],
        "levels": [{"id": k, "label": v[0]} for k, v in LEVELS.items()],
        "focus_suggestions": focus_s,
        "stack_suggestions": stack_s,
        "role_suggestions": _ROLE_SUGGESTIONS,
    }


def is_tech(p: dict | None = None) -> bool:
    """A technical person: picked Software & IT, or (with no field picked) said so in their role or tools."""
    p = p or get()
    if p.get("field"):
        return bool(_FIELD.get(p["field"], {}).get("tech"))
    return bool(_TECH_WORDS.search(" ".join([p.get("role", ""), " ".join(p.get("stack", []))])))


def feed_topics(p: dict | None = None) -> list[str]:
    """What Feeds searches before it has learned anything from clicks: the field's topics, the developer topics for
    a technical person, else general news. Never "programming" for someone who didn't say they code."""
    p = p or get()
    f = _FIELD.get(p.get("field") or "")
    if f and f["topics"]:
        return list(f["topics"])
    if is_tech(p):
        return list(_FIELD["software"]["topics"]) + ["machine learning"]
    return ["technology news", "productivity tips", "world news"]


def is_empty() -> bool:
    p = get()
    return not (p["field"] or p["level"] or p["role"] or p["work"] or p["stack"] or p["focus"] or p["about"])


def missing() -> list[str]:
    """The things Zuvo still doesn't know, in the order worth asking about."""
    p = get()
    out = []
    if not config.USER_NAME:
        out.append("their name")
    if not p["field"] and not p["role"]:
        out.append("what kind of work they do")
    elif not p["role"] and p["field"] in ("", "other"):
        out.append("what they do")
    if not p["work"]:
        out.append("what they're working on")
    if not p["stack"]:
        out.append("the tools and apps they use")
    return out


def summary_line() -> str:
    """One plain sentence about the user, e.g. for Talk and for drafting messages in their voice."""
    p = get()
    bits = []
    name = config.USER_NAME
    if p["role"]:
        bits.append(f"{name or 'They'} {'is' if name else 'are'} {_article(p['role'])}")
    if p["work"]:
        bits.append(f"currently working on {p['work'].rstrip('.')}")
    if p["stack"]:
        bits.append("using " + _join(p["stack"][:8]))
    if not bits:
        return ""
    s = ", ".join(bits)
    return s[0].upper() + s[1:] + "."


def _article(role: str) -> str:
    low = role.lower()
    if low.startswith(("a ", "an ", "the ", "my ", "i ")) or not role[0].isalpha():
        return role
    if re.match(r"(founder|owner|ceo|cto|head|lead|co-?founder)\b", low) and " of " in low:
        return role
    return ("an " if low[0] in "aeiou" else "a ") + role


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def prompt_block() -> str:
    """The ABOUT THE USER part of the agent's system prompt."""
    p = get()
    lines: list[str] = []
    if config.USER_NAME:
        lines.append(f"- Name: {config.USER_NAME}")
    if config.USER_TITLE:
        lines.append(f'- Wants to be called: "{config.USER_TITLE}"')
    if config.HOME_CITY:
        lines.append(f"- Home city: {config.HOME_CITY}")
    f = _FIELD.get(p["field"] or "")
    if f and f["id"] != "other":
        lines.append(f"- Field: {f['label']} ({f['hint']})")
    if p["role"]:
        lines.append(f"- Who they are: {p['role']}")
    if p["level"]:
        lines.append(f"- With computers: {LEVELS[p['level']][0]}. {LEVELS[p['level']][1]}")
    if p["work"]:
        lines.append(f"- Working on: {p['work']}")
    if p["stack"]:
        lines.append(f"- Their stack and everyday apps: {', '.join(p['stack'])}")
    if p["focus"]:
        lines.append(f"- Wants your help most with: {', '.join(p['focus'])}")
    if p["about"]:
        lines.append(f"- Also keep in mind: {p['about']}")
    lines.append(f"- Tone they prefer: {p['tone']}. {TONES[p['tone']]}")

    use = [
        "Use this quietly, the way a good assistant who knows them would. Don't recite it back.",
        '"My project", "the app", "my site" means what they are working on, unless they say otherwise.',
        "Pick examples and suggestions from THEIR field and everyday apps, and open their apps, not generic ones."
        + (" For code and commands, default to their stack." if is_tech(p) else
           " Never assume they write code or know technical terms; they didn't say they do."),
        "When writing outreach, comments or emails for them, write as them: their role and their work. "
        "Never invent achievements, prices or clients they didn't give you.",
        "If they tell you something that changes this (new job, new project, new tool, a new name to use), "
        "call update_profile.",
    ]
    gaps = missing()
    if gaps:
        use.append(
            "You don't yet know "
            + _join(gaps)
            + ". If it comes up naturally, ask about ONE of these in a few words and save the answer with "
            "update_profile. Never interrupt a task to ask."
        )
    return "ABOUT THE USER\n" + "\n".join(lines) + "\n" + "\n".join(f"- {u}" for u in use)


sync_config()
