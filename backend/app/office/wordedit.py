"""
Edit an EXISTING Word document (.docx) in one call: find and replace everywhere (body, tables, headers, footers)
keeping the formatting, and add text or a table at the end. For {placeholders} in a template use word_fill_template.

    edit(path, replace=[{"find": "2025", "replace": "2026"}], append=[{"heading": "Notes"}, {"text": "..."},
         {"table": [["Item", "Qty"], ["Box", "10"]]}], save_as="")
"""

from __future__ import annotations

import re
from pathlib import Path


class EditError(Exception):
    pass


def _paragraphs(doc):
    def walk(container):
        yield from container.paragraphs
        for t in getattr(container, "tables", []):
            for row in t.rows:
                for cell in row.cells:
                    yield from walk(cell)

    yield from walk(doc)
    for s in doc.sections:
        for part in (s.header, s.footer):
            if part is not None:
                yield from walk(part)


def _replace_in(p, pat: re.Pattern, rep: str) -> int:
    if not pat.search(p.text):
        return 0
    n = 0
    for r in p.runs:  # inside one run: the formatting stays exactly as it was
        if pat.search(r.text):
            r.text, k = pat.subn(rep, r.text)
            n += k
    if n == 0 and p.runs:  # split across runs: the whole line takes the first run's formatting
        new, k = pat.subn(rep, p.text)
        p.runs[0].text = new
        for r in p.runs[1:]:
            r.text = ""
        n += k
    return n


def edit(path: str | Path, replace: list[dict] | None = None, append: list[dict] | None = None,
         save_as: str | Path = "", match_case: bool = False) -> dict:
    import docx

    p = Path(path)
    if not p.is_file():
        raise EditError(f"There's no file at {p}.")
    if p.suffix.lower() != ".docx":
        raise EditError("I can edit .docx files. Save a .doc as .docx first.")
    doc = docx.Document(str(p))
    done = []
    paras = list(_paragraphs(doc))
    for r in replace or []:
        find = str((r or {}).get("find") or "")
        if not find:
            continue
        rep = str(r.get("replace") or "")
        pat = re.compile(re.escape(find), 0 if match_case else re.I)
        n = sum(_replace_in(par, pat, rep) for par in paras)
        done.append(f"'{find}' -> '{rep}': {n} place{'s' if n != 1 else ''}")
    for a in append or []:
        if not isinstance(a, dict):
            continue
        if a.get("heading"):
            doc.add_heading(str(a["heading"])[:200], level=int(a.get("level") or 2))
            done.append(f"added heading '{str(a['heading'])[:40]}'")
        if a.get("text"):
            for line in str(a["text"]).split("\n"):
                doc.add_paragraph(line)
            done.append("added text")
        rows = a.get("table")
        if isinstance(rows, list) and rows and all(isinstance(x, list) for x in rows):
            width = max(len(x) for x in rows)
            t = doc.add_table(rows=len(rows), cols=width)
            try:
                t.style = "Table Grid"
            except Exception:
                pass
            for i, row in enumerate(rows):
                for j, v in enumerate(row):
                    t.cell(i, j).text = "" if v is None else str(v)
            for c in t.rows[0].cells:
                for run in c.paragraphs[0].runs:
                    run.bold = True
            done.append(f"added a table ({len(rows) - 1} rows)")
    if not done:
        raise EditError("Say what to replace or what to add.")
    out = Path(save_as) if save_as else p
    try:
        doc.save(str(out))
    except PermissionError as e:
        raise EditError(f"{out.name} is open in Word (or read-only). Close it there and say 'try again'.") from e
    return {"path": str(out), "done": done}
