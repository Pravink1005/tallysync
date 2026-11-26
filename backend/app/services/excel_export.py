"""Small Excel (.xlsx) builder for list downloads (unpaid lists, statements)."""

from __future__ import annotations

import io
from typing import Any, Iterable, List, Sequence, Tuple

Sheet = Tuple[str, Sequence[str], Iterable[Sequence[Any]], Sequence[int], Sequence[int]]  # name, header, rows, money cols (1-based), widths


def workbook(title_lines: List[str], sheets: List[Sheet]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    for name, header, rows, money_cols, widths in sheets:
        ws = wb.create_sheet(name[:31])
        for i, line in enumerate(title_lines):
            ws.append([line])
            ws.cell(row=i + 1, column=1).font = Font(bold=(i == 0), size=12 if i == 0 else 10)
        ws.append([])
        ws.append(list(header))
        hr = ws.max_row
        for c in ws[hr]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(list(r))
            if r and str(r[0]) == "Total":
                for c in ws[ws.max_row]:
                    c.font = Font(bold=True)
        for row in ws.iter_rows(min_row=hr + 1):
            for c in row:
                if c.column in money_cols and isinstance(c.value, (int, float)):
                    c.number_format = "#,##0.00"
        for i, w in enumerate(widths):
            ws.column_dimensions[chr(65 + i)].width = w
        ws.freeze_panes = ws.cell(row=hr + 1, column=1)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def dmy(d: str) -> str:
    s = str(d or "").replace("-", "")
    return f"{s[6:8]}-{s[4:6]}-{s[:4]}" if len(s) == 8 and s.isdigit() else str(d or "")


def safe_name(s: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in s)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
