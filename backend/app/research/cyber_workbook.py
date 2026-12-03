"""Excel version of the blind coding sheet (Paper 2 validation).

``backfill.py --topic cyber export`` writes ``coding_workbook.xlsx`` next to
``coding_sheet.csv``. Same items, same item_ids, same blind columns. The
workbook adds:
  * a drop-down list on every coded field, holding exactly the codebook's
    allowed values (so coders cannot type a value the scorer would reject);
  * a Codebook sheet with every question, value and definition;
  * wrapped article text and frozen headers, so long Bangla text is readable.
``read_workbook`` reads a returned workbook into the same structure as
``cyber_validation.read_coding`` reads the CSV, so ``score`` accepts either.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Sequence, Tuple

from app.research.cyber_codebook import FIELDS

META = ["item_id", "language", "outlet", "published", "url", "title", "text"]
TEXT_CHARS = 3000

INSTRUCTIONS = [
    "BLIND CODING WORKBOOK - news-reported cybercrime in Bangladesh (Paper 2 validation)",
    "",
    "1. Work in the 'Coding' sheet. One row = one news article. Read the title and the text (open the URL if the text is cut).",
    "2. Fill every YELLOW column using its drop-down list. The 'Codebook' sheet defines every value - use it, not your own judgement of what a word means.",
    "3. If is_cybercrime = no, set every other coded column to its none / not_applicable / no / not_mentioned option and leave amount_bdt and incident_date blank.",
    "4. Code only what the article states. Do not search for other information about the case.",
    "5. Work alone. Do not discuss items with the other coder until both of you have finished.",
    "6. Use 'notes' for anything uncertain. Save as coding_<YourName>.xlsx and send it back. Do not change answers after sending.",
    "",
    "Expect about 3 minutes per article.",
]


def write_workbook(sample: Sequence[Dict[str, object]], path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ins = wb.active
    ins.title = "Instructions"
    for line in INSTRUCTIONS:
        ins.append([line])
    ins.column_dimensions["A"].width = 140
    ins["A1"].font = Font(bold=True)

    cb = wb.create_sheet("Codebook")
    cb.append(["field", "question", "value", "definition"])
    for c in cb[1]:
        c.font = Font(bold=True)
    for f in FIELDS:
        if f.options:
            for i, (value, definition) in enumerate(f.options):
                cb.append([f.name if i == 0 else "", f.question if i == 0 else "", value, definition])
        else:
            cb.append([f.name, f.question, "(free text)", ""])
    for col, w in zip("ABCD", (18, 60, 24, 90)):
        cb.column_dimensions[col].width = w
    for row in cb.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")

    ws = wb.create_sheet("Coding", 1)
    header = META + [f.name for f in FIELDS] + ["notes"]
    ws.append(header)
    head_fill = PatternFill("solid", fgColor="1F3A5F")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for index, record in enumerate(sample, start=1):
        ws.append([
            f"C{index:04d}", record.get("language", ""), record.get("outlet", ""),
            str(record.get("published", ""))[:10], record.get("url", ""), record.get("title", ""),
            str(record.get("body", ""))[:TEXT_CHARS],
        ] + [""] * (len(FIELDS) + 1))
    n = len(sample) + 1
    yellow = PatternFill("solid", fgColor="FFF4CC")
    widths = {"item_id": 8, "language": 6, "outlet": 12, "published": 11, "url": 18, "title": 40, "text": 80}
    from openpyxl.utils import get_column_letter
    for i, name in enumerate(header, start=1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = widths.get(name, 18)
        field = next((f for f in FIELDS if f.name == name), None)
        if field is not None or name == "notes":
            for r in range(2, n + 1):
                ws.cell(r, i).fill = yellow
        if field is not None and field.options:
            dv = DataValidation(type="list", formula1='"' + ",".join(field.values) + '"', allow_blank=True,
                                showErrorMessage=True, errorTitle="Not a codebook value",
                                error="Choose a value from the list (see the Codebook sheet).")
            ws.add_data_validation(dv)
            dv.add(f"{letter}2:{letter}{n}")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "H2"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def read_workbook(path: Path) -> Tuple[Dict[str, Dict[str, str]], Dict[str, str]]:
    from openpyxl import load_workbook

    ws = load_workbook(path, read_only=True, data_only=True)["Coding"]
    rows = ws.iter_rows(values_only=True)
    header = [str(h or "").strip() for h in next(rows)]
    codes = [f.name for f in FIELDS]
    coding: Dict[str, Dict[str, str]] = {}
    languages: Dict[str, str] = {}
    for values in rows:
        row = {h: ("" if v is None else str(v)).strip() for h, v in zip(header, values)}
        item_id = row.get("item_id", "")
        if not item_id:
            continue
        coding[item_id] = {c: row.get(c, "") for c in codes}
        if row.get("language"):
            languages[item_id] = row["language"]
    return coding, languages
