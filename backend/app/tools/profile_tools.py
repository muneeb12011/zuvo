"""
The user's own profile (user_profile.py): who they are, what they work on, their stack, how to talk to them.
Zuvo reads it on every call; this tool lets him change it when the user says so ("I've moved to Go",
"call me boss", "I'm working on a Shopify store now").
"""

from __future__ import annotations

from .. import config, settings, user_profile
from . import ToolResult, tool


@tool(
    "update_profile",
    "Read or change what you know about the USER THEMSELVES: their name, what to call them, who they are "
    "(role), what they're working on, their stack and everyday apps, what they want help with, the tone they "
    "like, and anything else to always keep in mind. Call with no arguments to read it. Use it when the user "
    "tells you something about themselves that belongs here (not for other people: use remember_about). "
    "stack/focus are ADDED to by default; set replace_lists=true to replace them, or use remove_stack/remove_focus.",
    {
        "name": {"type": "string"},
        "call_me": {"type": "string", "description": "How to address them, e.g. 'sir', 'boss', their first name"},
        "city": {"type": "string"},
        "role": {"type": "string", "description": "Who they are, e.g. 'Founder of a web agency'"},
        "work": {"type": "string", "description": "What they're working on right now"},
        "stack": {"type": "array", "items": {"type": "string"}},
        "focus": {"type": "array", "items": {"type": "string"}, "description": "What they want help with"},
        "tone": {"type": "string", "enum": list(user_profile.TONES)},
        "about": {"type": "string", "description": "Anything else to always keep in mind"},
        "remove_stack": {"type": "array", "items": {"type": "string"}},
        "remove_focus": {"type": "array", "items": {"type": "string"}},
        "replace_lists": {"type": "boolean"},
        "field": {"type": "string", "enum": [f["id"] for f in user_profile.FIELDS],
                  "description": "The kind of work they do, when they tell you (e.g. 'I run a shop' -> business)"},
        "level": {"type": "string", "enum": list(user_profile.LEVELS),
                  "description": "How comfortable they are with computers, when they tell you"},
        "experience": {"type": "string", "enum": list(user_profile.EXPERIENCE),
                       "description": "How experienced they are in their own field, when they tell you"},
        "purpose": {"type": "array", "items": {"type": "string"},
                    "description": "Why they use Zuvo, e.g. 'Learn something new', 'Grow my business'"},
    },
    category="assistant",
)
def update_profile(
    name: str | None = None,
    call_me: str | None = None,
    city: str | None = None,
    role: str | None = None,
    work: str | None = None,
    stack: list[str] | None = None,
    focus: list[str] | None = None,
    tone: str | None = None,
    about: str | None = None,
    remove_stack: list[str] | None = None,
    remove_focus: list[str] | None = None,
    replace_lists: bool = False,
    field: str | None = None,
    level: str | None = None,
    experience: str | None = None,
    purpose: list[str] | None = None,
) -> ToolResult:
    ident: dict[str, str] = {}
    if name is not None and name.strip():
        ident["user_name"] = name.strip()[:40]
    if call_me is not None:
        ident["user_title"] = call_me.strip()[:30]
    if city is not None and city.strip():
        ident["city"] = city.strip()[:60]
    if ident:
        settings.update(ident)

    values = {"role": role, "work": work, "stack": stack, "focus": focus, "tone": tone, "about": about,
              "field": field, "level": level, "experience": experience, "purpose": purpose}
    values = {k: v for k, v in values.items() if v is not None}
    changed = bool(ident or values or remove_stack or remove_focus)
    if values:
        user_profile.update(values, merge_lists=not replace_lists)
    if remove_stack:
        user_profile.remove_from("stack", remove_stack)
    if remove_focus:
        user_profile.remove_from("focus", remove_focus)

    p = user_profile.get()
    lines = [
        f"name: {config.USER_NAME or '(unknown)'}",
        f"call them: {config.USER_TITLE or '(their name, rarely)'}",
        f"city: {config.HOME_CITY or '(unknown)'}",
        f"field: {p['field'] or '(unknown)'}",
        f"with computers: {p['level'] or '(unknown)'}",
        f"experience in their field: {p['experience'] or '(unknown)'}",
        f"here for: {', '.join(p['purpose']) or '(unknown)'}",
        f"role: {p['role'] or '(unknown)'}",
        f"working on: {p['work'] or '(unknown)'}",
        f"stack: {', '.join(p['stack']) or '(unknown)'}",
        f"help with: {', '.join(p['focus']) or '(not said)'}",
        f"tone: {p['tone']}",
        f"also: {p['about'] or '-'}",
    ]
    head = "Profile updated." if changed else "Profile:"
    return ToolResult(head + "\n" + "\n".join(lines), ui={"type": "profile", "profile": user_profile.public()})
