"""Put a table into a new Google Sheet in one step (data_entry group).

PC, 2026-12-04: "open it in google sheet in good format" took 18 clicks through File > Import, got stuck behind a
pop-up, and the follow-up ("write the messages in the sheet") typed long notes cell by cell. A new sheet takes a paste
of tab-separated rows straight into A1, so this tool reads the rows (a file, pasted text or rows Zuvo made), opens
sheets.new in the user's Chrome, waits for it, pastes everything at once and bolds the header row. No dialogs."""

from __future__ import annotations

import time

from .. import dataentry
from ..platform_utils import resolve_path
from . import ToolResult, tool

MAX_ROWS = 5000
LOAD_TIMEOUT = 20.0


def _sleep(s: float) -> None:
    time.sleep(s)


def _title() -> str:
    from .. import uia

    return uia.foreground_title() or ""


def _copy(text: str) -> None:
    import pyperclip

    pyperclip.copy(text)


def _keys(keys: list[str]) -> None:
    from .. import actuator

    actuator.hotkey(keys)


def _open(url: str) -> str:
    from .web import _browse

    return _browse(url)


# seams for tests
SLEEP, TITLE, COPY, KEYS, OPEN = _sleep, _title, _copy, _keys, _open


def _cell(v) -> str:
    s = "" if v is None else str(v)
    return " ".join(s.replace("\t", " ").split()) if ("\n" in s or "\t" in s or "\r" in s) else s


def to_tsv(headers: list[str], rows: list[list]) -> str:
    out = ["\t".join(_cell(h) for h in headers)] if headers else []
    out += ["\t".join(_cell(c) for c in r) for r in rows]
    return "\n".join(out)


def _table(source: str, sheet: str, rows: list | None, columns: list | None) -> tuple[list[str], list[list]]:
    if rows:
        if all(isinstance(r, dict) for r in rows):
            headers = list(columns or [])
            for r in rows:
                headers += [k for k in r if k not in headers]
            return headers, [[r.get(h, "") for h in headers] for r in rows]
        body = [list(r) if isinstance(r, list | tuple) else [r] for r in rows]
        return [str(c) for c in (columns or [])], body
    t = dataentry.load(source, sheet, resolve=resolve_path)
    return t.headers, t.rows


@tool(
    "open_in_google_sheets",
    "Put a table into a NEW Google Sheet in one step: a CSV/Excel file path, pasted text, or rows you made "
    "(e.g. leads with their drafted messages). Opens sheets.new in the user's Chrome, pastes every row at once and "
    "bolds the header. Use this for any 'open/put/write it in Google Sheets'; never click through File > Import "
    "and never type rows cell by cell.",
    {
        "source": {"type": "string", "description": "File path or the pasted table text (leave empty when you give rows)"},
        "sheet": {"type": "string", "description": "Excel sheet name (optional)"},
        "rows": {"type": "array", "items": {}, "description": "Rows you made: a list of {column: value} or a list of lists"},
        "columns": {"type": "array", "items": {"type": "string"}, "description": "Column order / header for rows"},
    },
    [],
    category="data_entry",
    ui_thread=True,
    mutates=True,
)
def open_in_google_sheets(source: str = "", sheet: str = "", rows: list | None = None,
                          columns: list | None = None) -> ToolResult:
    if not (source or "").strip() and not rows:
        return ToolResult("Give me a file, the pasted table, or the rows to put in the sheet.", ok=False)
    try:
        headers, body = _table(source, sheet, rows, columns)
    except Exception as e:  # noqa: BLE001
        return ToolResult(f"I couldn't read that table: {e}", ok=False)
    if not body and not headers:
        return ToolResult("That table is empty, so there's nothing to put in a sheet.", ok=False)
    cut = len(body) > MAX_ROWS
    body = body[:MAX_ROWS]
    opened = OPEN("https://sheets.new")
    waited = 0.0
    while "google sheets" not in TITLE().lower():
        if waited >= LOAD_TIMEOUT:
            return ToolResult(f"{opened}\nThe new sheet didn't finish opening in {int(LOAD_TIMEOUT)} seconds (signed "
                              "in to Google in Chrome?). Take a screenshot before trying again.", ok=False)
        SLEEP(0.5)
        waited += 0.5
    SLEEP(1.5)  # the grid takes a moment after the title appears
    COPY(to_tsv(headers, body))
    KEYS(["ctrl", "v"])
    SLEEP(1.0)
    if headers:
        for k in (["ctrl", "home"], ["shift", "space"], ["ctrl", "b"], ["ctrl", "home"]):
            KEYS(k)
            SLEEP(0.15)
    n = len(body)
    msg = (f"Pasted {n} row{'s' if n != 1 else ''}" + (f" and the header ({', '.join(headers[:8])}"
           f"{'…' if len(headers) > 8 else ''})" if headers else "") + " into a new Google Sheet; the header is bold.")
    if cut:
        msg += f" Only the first {MAX_ROWS} rows fit in one paste."
    return ToolResult(msg + " Take one screenshot to confirm before saying it's done.")
