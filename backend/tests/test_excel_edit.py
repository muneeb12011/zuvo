"""excel_edit: change an existing workbook in one call (office/xledit.py)."""

from __future__ import annotations

import datetime as dt

import openpyxl
import pytest

from app import config
from app.office import xledit
from app.tools.office_tools import excel_edit


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    p = tmp_path / "sales.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Monthly sales"])  # a title row above the table
    ws.append([])
    ws.append(["Customer", "Phone", "Sale", "Cost", "City", "Date"])
    ws.append(["Ali Traders", "0300-1", 5000, 3000, "Lhr", "01/12/2026"])
    ws.append(["Bilal Store", "0300-2", "12,000", 9000, None, "03/12/2026"])
    ws.append(["Ali Traders", "0300-1", 5000, 3000, "Lhr", "01/12/2026"])  # duplicate
    ws.append(["Usman", "0300-3", 800, 500, "Karachi", "05/12/2026"])
    ws.append(["Cancelled Co", "0300-4", 100, 0, "Lhr", "06/12/2026"])
    wb.save(p)
    return p


def table(p, sheet="Sales"):
    ws = openpyxl.load_workbook(p)[sheet]
    return [[c.value for c in row] for row in ws.iter_rows(min_row=3)]


def test_a_cleanup_in_one_call(book):
    res = xledit.edit(book, [
        {"op": "dedupe", "columns": ["Phone"]},
        {"op": "remove_rows", "column": "Customer", "contains": "cancelled"},
        {"op": "replace", "find": "Lhr", "replace": "Lahore", "columns": ["City"]},
        {"op": "fill_blank", "column": "City", "value": "Unknown"},
        {"op": "format", "column": "Sale", "type": "money"},
        {"op": "format", "column": "Date", "type": "date"},
        {"op": "add_column", "name": "Profit", "formula": "[Sale] - [Cost]"},
        {"op": "sort", "by": "Sale", "desc": True},
        {"op": "totals", "columns": ["Sale", "Profit"]},
        {"op": "nonsense"},
    ])
    assert res["rows"] == 3 and len(res["done"]) == 9 and res["skipped"] == ["nonsense: Unknown change 'nonsense'."]
    rows = table(book)
    assert rows[0] == ["Customer", "Phone", "Sale", "Cost", "City", "Date", "Profit"]
    assert [r[0] for r in rows[1:4]] == ["Bilal Store", "Ali Traders", "Usman"]
    assert rows[1][2] == 12000 and rows[1][4] == "Unknown" and isinstance(rows[1][5], dt.datetime)
    assert rows[2][4] == "Lahore"
    # formulas moved with their rows when sorting
    assert rows[1][6] == "=C4 - D4" and rows[2][6] == "=C5 - D5" and rows[3][6] == "=C6 - D6"
    assert rows[4][0] == "Total" and rows[4][2] == "=SUBTOTAL(9,C4:C6)"
    assert "Total row: Sale 17,800.00" in res["done"][-1]


def test_summary_rename_delete_and_save_as(book, tmp_path):
    out = tmp_path / "copy.xlsx"
    res = xledit.edit(book, [{"op": "rename_column", "from": "city", "to": "Town"},
                             {"op": "delete_columns", "columns": ["Phone"]},
                             {"op": "summary", "by": "Customer", "sum": ["Sale"]}], save_as=out)
    assert res["path"] == str(out) and not res["skipped"]
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Sales", "By Customer"]
    assert table(out)[0] == ["Customer", "Sale", "Cost", "Town", "Date"]
    assert table(book)[0][1] == "Phone"  # the original is untouched


def test_errors_are_plain(book, tmp_path):
    with pytest.raises(xledit.EditError, match="No column 'Price'"):
        xledit.edit(book, [{"op": "sort", "by": "Price"}])  # nothing applied: an error, file untouched
    (tmp_path / "a.csv").write_text("a,b\n1,2\n")
    with pytest.raises(xledit.EditError, match="xlsx"):
        xledit.edit(tmp_path / "a.csv", [{"op": "sort", "by": "a"}])


def test_the_tool_reports_and_asks_before_deleting(book):
    from app.tools import load_all

    t = load_all()["excel_edit"]
    assert t.confirmation_reason({"path": str(book), "ops": [{"op": "dedupe"}]})
    assert t.confirmation_reason({"path": str(book), "ops": [{"op": "sort", "by": "Sale"}]}) is None
    r = excel_edit(str(book), [{"op": "totals", "columns": ["Sale"]}, {"op": "sort", "by": "Nope"}])
    assert r.ok and "Total row" in r.text and "Couldn't do: sort" in r.text


def test_word_edit_replaces_everywhere_and_appends(tmp_path, monkeypatch):
    import docx

    from app.tools.office_tools import word_edit

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    p = tmp_path / "letter.docx"
    d = docx.Document()
    par = d.add_paragraph("Rates for ")
    par.add_run("2025").bold = True
    d.add_paragraph("Valid in 20").add_run("25 only")  # split across runs
    t = d.add_table(rows=1, cols=1)
    t.cell(0, 0).text = "Price list 2025"
    d.sections[0].header.paragraphs[0].text = "Acme 2025"
    d.save(p)
    r = word_edit(str(p), replace=[{"find": "2025", "replace": "2026"}],
                  append=[{"heading": "Items"}, {"table": [["Item", "Qty"], ["Box", 10]]}])
    assert r.ok and "4 places" in r.text, r.text
    d2 = docx.Document(str(p))
    texts = [x.text for x in d2.paragraphs]
    assert texts[0] == "Rates for 2026" and d2.paragraphs[0].runs[1].bold
    assert texts[1] == "Valid in 2026 only"
    assert d2.tables[0].cell(0, 0).text == "Price list 2026" and d2.sections[0].header.paragraphs[0].text == "Acme 2026"
    assert d2.tables[1].cell(1, 1).text == "10" and "Items" in texts
    assert not word_edit(str(p)).ok
