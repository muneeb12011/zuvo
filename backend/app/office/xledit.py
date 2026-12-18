"""
Edit an EXISTING Excel workbook in one call (no clicking): the everyday office jobs on a sheet someone sent you.

    edit(path, ops, sheet="", header_row=0, save_as="")

ops, applied in order (column names are the header texts, matched without case):
  {"op": "add_column", "name": "Profit", "formula": "[Sale] - [Cost]", "type": "money"}   # live formula per row
  {"op": "add_column", "name": "Status", "value": "Pending"}                                # same value per row
  {"op": "rename_column", "from": "Amt", "to": "Amount"}
  {"op": "delete_columns", "columns": ["Notes"]}
  {"op": "sort", "by": "Amount", "desc": true}            # formulas in the rows move with them
  {"op": "dedupe", "columns": ["Phone"]}                  # keep the first; no columns = whole row
  {"op": "remove_rows", "column": "Status", "equals": "Cancelled"}   # or contains / empty / over / under
  {"op": "replace", "find": "Lhr", "replace": "Lahore", "columns": ["City"]}
  {"op": "fill_blank", "column": "City", "value": "Unknown"}          # or "down": true (copy from above)
  {"op": "format", "column": "Amount", "type": "money"}               # money|number|int|percent|date|text
  {"op": "highlight", "column": "Amount", "over": 100000, "color": "FFC7CE"}
  {"op": "totals", "columns": ["Amount"]}                 # a bold total row under the table (SUBTOTAL formulas)
  {"op": "summary", "by": "Customer", "sum": ["Amount"]}  # a new sheet with live SUMIFS per group

The header row is found by itself (the first of the top 15 rows with 2+ text cells) unless header_row is given.
Only .xlsx / .xlsm. The file is saved in place (undo can restore it) unless save_as names a new file. Every op says
what it did; an op that can't apply (unknown column) is reported and skipped, the rest still run.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import guess_type, to_date, to_number
from .excel import _FORMATS, HEADER_FILL, TOTAL_FILL, _highlight, _letter, _summary

OPS = ("add_column", "rename_column", "delete_columns", "sort", "dedupe", "remove_rows", "replace", "fill_blank",
       "format", "highlight", "totals", "summary")
DESTRUCTIVE = ("delete_columns", "dedupe", "remove_rows")
_REF = re.compile(r"\[([^\[\]]{1,60})\]")


class EditError(Exception):
    pass


class Sheet:
    """The table on one worksheet: header row, column names, first/last data row."""

    def __init__(self, ws, header_row: int = 0):
        self.ws = ws
        self.h = header_row or self._find_header()
        self.refresh()

    def _find_header(self) -> int:
        for r in range(1, min(self.ws.max_row, 15) + 1):
            texts = [c.value for c in self.ws[r] if isinstance(c.value, str) and c.value.strip()]
            if len(texts) >= 2:
                return r
        raise EditError("I couldn't find a header row (column names) in the first 15 rows. Say which row it is.")

    def refresh(self) -> None:
        ws = self.ws
        vals = [c.value for c in ws[self.h]]
        while vals and (vals[-1] is None or str(vals[-1]).strip() == ""):
            vals.pop()
        self.names = [str(v if v is not None else "").strip() for v in vals]
        last = self.h
        for r in range(self.h + 1, ws.max_row + 1):
            if any(ws.cell(r, j + 1).value not in (None, "") for j in range(len(self.names))):
                last = r
        # a total row Zuvo (or someone) wrote under the table isn't data
        if last > self.h and str(ws.cell(last, 1).value or "").strip().lower() in ("total", "totals", "grand total"):
            self.total_row = last
            last -= 1
        else:
            self.total_row = 0
        self.first, self.last = self.h + 1, last

    def col(self, name: str) -> int:
        """1-based column index of a header (case and spaces ignored). Raises EditError."""
        want = re.sub(r"\s+", " ", str(name or "")).strip().lower()
        for j, n in enumerate(self.names, 1):
            if re.sub(r"\s+", " ", n).strip().lower() == want:
                return j
        raise EditError(f"No column '{name}'. Columns: {', '.join(n for n in self.names if n)}.")

    def rows(self):
        return range(self.first, self.last + 1)

    def values(self, j: int) -> list:
        return [self.ws.cell(r, j).value for r in self.rows()]


def _number_format(kind: str) -> str:
    return _FORMATS.get(kind, "General")


def _style_header(cell) -> None:
    from openpyxl.styles import Font, PatternFill

    ref = cell.offset(column=-1) if cell.column > 1 else None
    if ref is not None and ref.has_style:
        cell._style = ref._style  # look like the header next to it
    else:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)


def _add_column(t: Sheet, op: dict) -> str:
    name = str(op.get("name") or "").strip()
    if not name:
        raise EditError("add_column needs a name.")
    if name.lower() in (n.lower() for n in t.names):
        raise EditError(f"There's already a column '{name}'.")
    j = len(t.names) + 1
    head = t.ws.cell(t.h, j, name)
    _style_header(head)
    formula = str(op.get("formula") or "").strip().lstrip("=")
    kind = str(op.get("type") or "")
    if formula:
        def sub(m: re.Match) -> str:
            return _letter(t.col(m.group(1))) + "{r}"

        tmpl = _REF.sub(sub, formula)
        if "{r}" not in tmpl:
            raise EditError("The formula needs at least one [Column] in square brackets, like [Sale] - [Cost].")
        for r in t.rows():
            t.ws.cell(r, j, "=" + tmpl.replace("{r}", str(r)))
        kind = kind or ("money" if any(guess_type(n, []) == "money" for n in _REF.findall(formula)) else "number")
        what = f"formula ={formula}"
    else:
        v = op.get("value", "")
        for r in t.rows():
            t.ws.cell(r, j, v)
        what = f"value '{v}'"
    if kind in _FORMATS:
        for r in t.rows():
            t.ws.cell(r, j).number_format = _number_format(kind)
    t.ws.column_dimensions[_letter(j)].width = max(12, len(name) + 4)
    t.names.append(name)
    return f"Added column '{name}' ({what}) to {t.last - t.h} rows."


def _rename(t: Sheet, op: dict) -> str:
    j = t.col(op.get("from", ""))
    new = str(op.get("to") or "").strip()
    if not new:
        raise EditError("rename_column needs 'to'.")
    old = t.names[j - 1]
    t.ws.cell(t.h, j).value = new
    t.names[j - 1] = new
    return f"Renamed '{old}' to '{new}'."


def _delete_columns(t: Sheet, op: dict) -> str:
    cols = sorted({t.col(c) for c in op.get("columns") or []}, reverse=True)
    if not cols:
        raise EditError("delete_columns needs columns.")
    gone = [t.names[j - 1] for j in sorted(cols)]
    for j in cols:
        t.ws.delete_cols(j)
    t.refresh()
    return f"Deleted column{'s' if len(gone) != 1 else ''} {', '.join(gone)}."


def _row_cells(t: Sheet, r: int) -> list:
    return [t.ws.cell(r, j) for j in range(1, len(t.names) + 1)]


def _sort_key(v):
    if v is None or v == "":
        return (2, 0, "")
    n = to_number(v) if not isinstance(v, str) or not v.startswith("=") else None
    if n is not None and not isinstance(v, bool):
        return (0, n, "")
    d = to_date(v) if not isinstance(v, int | float) else None
    if d is not None:
        return (0, d.toordinal(), "")
    return (1, 0, str(v).lower())


def _sort(t: Sheet, op: dict) -> str:
    from openpyxl.formula.translate import Translator

    j = t.col(op.get("by", ""))
    desc = bool(op.get("desc"))
    rows = []
    for r in t.rows():
        cells = _row_cells(t, r)
        rows.append((r, [(c.value, c._style) for c in cells]))
    filled = [x for x in rows if x[1][j - 1][0] not in (None, "")]
    empty = [x for x in rows if x[1][j - 1][0] in (None, "")]
    filled.sort(key=lambda x: _sort_key(x[1][j - 1][0]), reverse=desc)
    for new_r, (old_r, vals) in zip(t.rows(), filled + empty, strict=True):
        for k, (v, style) in enumerate(vals, 1):
            if isinstance(v, str) and v.startswith("=") and new_r != old_r:
                v = Translator(v, origin=f"{_letter(k)}{old_r}").translate_formula(f"{_letter(k)}{new_r}")
            c = t.ws.cell(new_r, k, v)
            c._style = style
    return f"Sorted {len(rows)} rows by {t.names[j - 1]}, {'biggest' if desc else 'smallest'} first" + (
        " (empty ones last)." if empty else ".")


def _delete_rows(t: Sheet, rows: list[int]) -> None:
    for r in sorted(rows, reverse=True):
        t.ws.delete_rows(r)
    t.refresh()


def _dedupe(t: Sheet, op: dict) -> str:
    cols = [t.col(c) for c in op.get("columns") or []] or list(range(1, len(t.names) + 1))
    seen, drop = set(), []
    for r in t.rows():
        key = tuple(re.sub(r"\s+", " ", str(t.ws.cell(r, j).value or "")).strip().lower() for j in cols)
        if not any(key):
            continue
        if key in seen:
            drop.append(r)
        seen.add(key)
    _delete_rows(t, drop)
    on = ", ".join(t.names[j - 1] for j in cols) if op.get("columns") else "the whole row"
    return f"Removed {len(drop)} duplicate row{'s' if len(drop) != 1 else ''} (same {on}); {t.last - t.h} left."


def _match(v, op: dict) -> bool:
    if "equals" in op:
        return str(v if v is not None else "").strip().lower() == str(op["equals"]).strip().lower()
    if "contains" in op:
        return str(op["contains"]).lower() in str(v or "").lower()
    if op.get("empty"):
        return v is None or str(v).strip() == ""
    n = to_number(v)
    if "over" in op:
        return n is not None and n > (to_number(op["over"]) or 0)
    if "under" in op:
        return n is not None and n < (to_number(op["under"]) or 0)
    raise EditError("Say which rows: equals, contains, empty, over or under.")


def _remove_rows(t: Sheet, op: dict) -> str:
    j = t.col(op.get("column", ""))
    drop = [r for r in t.rows() if _match(t.ws.cell(r, j).value, op)]
    _delete_rows(t, drop)
    return f"Removed {len(drop)} row{'s' if len(drop) != 1 else ''} where {t.names[j - 1]} matched; {t.last - t.h} left."


def _replace(t: Sheet, op: dict) -> str:
    find = str(op.get("find") or "")
    if not find:
        raise EditError("replace needs 'find'.")
    rep = str(op.get("replace") or "")
    cols = [t.col(c) for c in op.get("columns") or []] or list(range(1, len(t.names) + 1))
    pat = re.compile(re.escape(find), re.I)
    n = 0
    for r in t.rows():
        for j in cols:
            v = t.ws.cell(r, j).value
            if isinstance(v, str) and not v.startswith("=") and pat.search(v):
                t.ws.cell(r, j).value = pat.sub(rep, v)
                n += 1
    return f"Replaced '{find}' with '{rep}' in {n} cell{'s' if n != 1 else ''}."


def _fill_blank(t: Sheet, op: dict) -> str:
    j = t.col(op.get("column", ""))
    n, above = 0, None
    for r in t.rows():
        c = t.ws.cell(r, j)
        if c.value in (None, "") or (isinstance(c.value, str) and not c.value.strip()):
            v = above if op.get("down") else op.get("value", "")
            if v not in (None, ""):
                c.value = v
                n += 1
        else:
            above = c.value
    how = "the value above" if op.get("down") else f"'{op.get('value', '')}'"
    return f"Filled {n} empty cell{'s' if n != 1 else ''} in {t.names[j - 1]} with {how}."


def _format(t: Sheet, op: dict) -> str:
    j = t.col(op.get("column", ""))
    kind = str(op.get("type") or "")
    if kind not in _FORMATS and kind != "text":
        raise EditError("format type is money, number, int, percent, date or text.")
    fixed = 0
    for r in t.rows():
        c = t.ws.cell(r, j)
        if kind == "date" and isinstance(c.value, str):
            d = to_date(c.value)
            if d:
                c.value, fixed = d, fixed + 1
        elif kind in ("money", "number", "int", "percent") and isinstance(c.value, str) and not c.value.startswith("="):
            n = to_number(c.value)
            if n is not None:
                c.value, fixed = n, fixed + 1
        c.number_format = "@" if kind == "text" else _number_format(kind)
    return f"Formatted {t.names[j - 1]} as {kind}" + (f" ({fixed} text cells turned into real {kind}s)." if fixed else ".")


def _highlight_op(t: Sheet, op: dict) -> str:
    j = t.col(op.get("column", ""))
    _highlight(t.ws, {**op, "column": t.names[j - 1]}, t.names, t.h, t.last)
    cond = next((f"{k} {op[k]}" for k in ("over", "under", "equals") if k in op), "")
    if not cond:
        raise EditError("highlight needs over, under or equals.")
    return f"Highlighted {t.names[j - 1]} cells {cond}."


def _totals(t: Sheet, op: dict) -> str:
    from openpyxl.styles import Font, PatternFill

    cols = [t.col(c) for c in op.get("columns") or []]
    if not cols:
        cols = [j for j, n in enumerate(t.names, 1) if guess_type(n, t.values(j)) in ("money", "number", "int")]
    if not cols:
        raise EditError("Say which columns to total.")
    tr = t.total_row or t.last + 1
    t.ws.cell(tr, 1, "Total")
    out = []
    for j in cols:
        L = _letter(j)
        c = t.ws.cell(tr, j, f"=SUBTOTAL(9,{L}{t.first}:{L}{t.last})")
        c.number_format = t.ws.cell(t.first, j).number_format or "#,##0.00"
        total = sum(to_number(v) or 0 for v in t.values(j) if not (isinstance(v, str) and v.startswith("=")))
        out.append(f"{t.names[j - 1]} {total:,.2f}")
    for j in range(1, len(t.names) + 1):
        cell = t.ws.cell(tr, j)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor=TOTAL_FILL)
    t.total_row = tr
    return "Total row: " + ", ".join(out) + "."


def _summary_op(t: Sheet, op: dict, wb) -> str:
    by = t.names[t.col(op.get("by", "")) - 1]
    sums = [t.names[t.col(s) - 1] for s in op.get("sum") or []]
    cols = [{"name": n, "type": guess_type(n, t.values(j))} for j, n in enumerate(t.names, 1)]
    rows = [[t.ws.cell(r, j).value for j in range(1, len(t.names) + 1)] for r in t.rows()]
    used = set(wb.sheetnames)
    ws, facts = _summary(wb, used, t.ws, {"by": by, "sum": sums, "sheet": op.get("sheet") or f"By {by}"}, cols, rows,
                         t.h, t.last)
    return f"Added sheet '{ws.title}': {len(facts)} groups by {by}" + (
        f", top {facts[0][by]}" if facts else "") + "."


def edit(path: str | Path, ops: list[dict], sheet: str = "", header_row: int = 0, save_as: str | Path = "") -> dict:
    import openpyxl

    p = Path(path)
    if not p.is_file():
        raise EditError(f"There's no file at {p}.")
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        raise EditError("I can edit .xlsx and .xlsm files. Save an .xls or .csv as .xlsx first (or say 'convert it').")
    ops = [o for o in ops if isinstance(o, dict)]
    if not ops:
        raise EditError("Say what to change.")
    wb = openpyxl.load_workbook(p, keep_vba=p.suffix.lower() == ".xlsm")
    ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active
    if sheet and sheet not in wb.sheetnames:
        raise EditError(f"No sheet '{sheet}'. Sheets: {', '.join(wb.sheetnames)}.")
    t = Sheet(ws, int(header_row or 0))
    done, skipped = [], []
    for op in ops[:40]:
        kind = str(op.get("op") or "")
        try:
            if kind not in OPS:
                raise EditError(f"Unknown change '{kind}'.")
            if kind == "summary":
                done.append(_summary_op(t, op, wb))
                continue
            fn = {"add_column": _add_column, "rename_column": _rename, "delete_columns": _delete_columns,
                  "sort": _sort, "dedupe": _dedupe, "remove_rows": _remove_rows, "replace": _replace,
                  "fill_blank": _fill_blank, "format": _format, "highlight": _highlight_op, "totals": _totals}[kind]
            done.append(fn(t, op))
        except EditError as e:
            skipped.append(f"{kind}: {e}")
    if not done:  # nothing could be applied: leave the file exactly as it was
        raise EditError("; ".join(x.split(": ", 1)[-1] for x in skipped))
    out = Path(save_as) if save_as else p
    try:
        wb.save(out)
    except PermissionError as e:
        raise EditError(f"{out.name} is open in Excel (or read-only). Close it there and say 'try again'.") from e
    return {"path": str(out), "sheet": ws.title, "rows": t.last - t.h, "columns": t.names, "done": done,
            "skipped": skipped}
