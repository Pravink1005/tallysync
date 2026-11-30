"""Audit trail PDF report (MCA Companies (Accounts) Rules, 2014 - Rule 3(1)).

Landscape A4 report with the TallyFlow logo on every page, a report-details
block, a summary, and one row per audit entry. Uses Windows' Segoe UI (which
has the ₹ glyph) when available and falls back to Helvetica with "Rs.".
"""

from __future__ import annotations

import io
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PAGE_W, PAGE_H = landscape(A4)
MARGIN = 32

# Brand colours (from the TallyFlow logo artwork)
NAVY = colors.HexColor("#0B1B31")
TEAL = colors.HexColor("#1BBBAE")
FLOW_TEAL = colors.HexColor("#32C4CD")
BLUE = colors.HexColor("#2563EB")
INK = colors.HexColor("#0F172A")
BODY = colors.HexColor("#1E293B")
MUTED = colors.HexColor("#64748B")
LINE = colors.HexColor("#E2E8F0")
ZEBRA = colors.HexColor("#F8FAFC")


# --------------------------------------------------------------------------- fonts
def _register_fonts() -> tuple[str, str, bool]:
    """(regular, bold, has_rupee). Segoe UI on Windows, else Helvetica."""
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    regular, bold = fonts_dir / "segoeui.ttf", fonts_dir / "segoeuib.ttf"
    try:
        if regular.exists() and bold.exists():
            if "TF-Regular" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("TF-Regular", str(regular)))
                pdfmetrics.registerFont(TTFont("TF-Bold", str(bold)))
                from reportlab.lib.fonts import addMapping
                for bold_flag, italic_flag, face in ((0, 0, "TF-Regular"), (1, 0, "TF-Bold"),
                                                     (0, 1, "TF-Regular"), (1, 1, "TF-Bold")):
                    addMapping("TF-Regular", bold_flag, italic_flag, face)
            return "TF-Regular", "TF-Bold", True
    except Exception:
        pass
    return "Helvetica", "Helvetica-Bold", False


FONT, FONT_BOLD, HAS_RUPEE = _register_fonts()


def clean_pdf_text(val: Any) -> str:
    """Make text safe for the PDF font.

    With Segoe UI only emojis/variation selectors are removed (₹ and arrows
    render). With the Helvetica fallback, ₹ becomes "Rs." and other symbols
    are replaced by ASCII so no black boxes (■) appear.
    """
    if val is None:
        return ""
    text = str(val)
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)  # emojis
    text = re.sub(r"[\ufe00-\ufe0f\u200b-\u200d]", "", text)
    text = text.replace("➔", "→").replace("✔", "").replace("✅", "").replace("❌", "")
    if not HAS_RUPEE:
        text = text.replace("—", " - ").replace("–", " - ").replace("₹", "Rs. ")
        text = text.replace("→", " -> ").replace("←", " <- ").replace("•", "|")
        text = re.sub(r"[\u2000-\u2bff]", "", text)
        text = "".join(c for c in text if 32 <= ord(c) <= 126 or c in "\n\t")
    return re.sub(r" +", " ", text).strip()


def _p(text: Any) -> str:
    """Clean + XML-escape for use inside a Paragraph."""
    return escape(clean_pdf_text(text))


# ------------------------------------------------------------------ activity names
ACTIVITY_LABELS = {
    "AUTH_LOGIN_SUCCESS": "Signed in",
    "AUTH_LOGIN_FAILED": "Sign-in failed",
    "AUTH_LOGIN_BLOCKED": "Sign-in blocked",
    "AUTH_LOGOUT": "Signed out",
    "AUTH_PASSWORD_CHANGED": "Password changed",
    "BILL_CREATE": "Bill created", "BILL_CREATED": "Bill created",
    "BILL_EDIT": "Bill edited", "BILL_EDITED": "Bill edited",
    "BILL_DELETE": "Bill deleted", "BILL_DELETED": "Bill deleted",
    "PAYMENT_RECORDED": "Payment posted", "PAYMENT_POSTED": "Payment posted",
    "PAYMENT_SETTLED": "Payment posted",
    "BANK_LEDGER_CREATED": "Bank ledger created",
    "LEDGER_CREATED": "Ledger created",
    "GROUP_CREATED": "Group created",
    "COMPANY_CREATED": "Company created",
    "USER_CREATE": "User created", "USER_CREATED": "User created",
    "USER_UPDATE": "User updated",
    "USER_DELETE": "User deleted",
    "USER_STATUS_TOGGLE": "User enabled/disabled",
    "TALLY_CONNECTION_SWITCHED": "Tally switched",
    "OFFLINE_SAVED": "Saved (Tally offline)",
    "OFFLINE_EDITED": "Saved entry edited",
    "OFFLINE_CANCELLED": "Saved entry deleted",
    "OFFLINE_POSTED": "Saved entry posted",
    "OFFLINE_POST_FAILED": "Saved entry failed",
    "CASH_LIMIT_CHANGED": "Cash rules changed",
    "CREDIT_DAYS_CHANGED": "Credit days changed",
    "RECEIPT_POSTED": "Payment received (Receipt)",
    "INVOICE_CREATED": "Sales invoice created",
    "INVOICE_PREFIX_CHANGED": "Invoice number prefix changed",
    "RECEIPT_RULES_CHANGED": "Receipt rules changed",
    "CASH_DAY_NOTICE_CONFIRMED": "Cash above day limit (confirmed)",
    "VOUCHER_RENUMBERED": "Tally voucher renumbered",
    "ATTACHMENT_ADDED": "File attached",
    "ATTACHMENT_REPLACED": "File replaced",
    "ATTACHMENT_VIEWED": "File viewed",
    "TDS_MASTER_CHANGED": "TDS master changed",
    "TDS_SETTINGS_CHANGED": "TDS switched on/off or settings changed",
    "SUPPLIER_PAN_SET": "Supplier PAN added",
    "SUPPLIER_PAN_CHANGED": "Supplier PAN changed",
    "SUPPLIER_TAX_PROFILE_CHANGED": "Supplier TDS details changed",
    "TDS_DECISION": "TDS decided on a bill",
    "TDS_OVERRIDE": "TDS rate overridden",
    "TDS_VOID": "TDS record voided",
}


def activity_label(code: str) -> str:
    return ACTIVITY_LABELS.get(code, code.replace("_", " ").strip().capitalize() or "Activity")


def activity_color(code: str) -> colors.Color:
    if "FAILED" in code or "BLOCKED" in code or "DELETE" in code:
        return colors.HexColor("#DC2626")
    if "EDIT" in code or "UPDATE" in code or "TOGGLE" in code:
        return colors.HexColor("#D97706")
    if "PAYMENT" in code or "SETTLE" in code:
        return colors.HexColor("#059669")
    if code.startswith("AUTH") or code.startswith("USER"):
        return colors.HexColor("#7C3AED")
    if "TALLY" in code:
        return colors.HexColor("#0E9F9A")
    return BLUE


def _is_success(status: str) -> bool:
    return status.upper() in ("SUCCESS", "VERIFIED", "TAMPER_VERIFIED", "OK")


# ------------------------------------------------------------------ page chrome
def _logo_path() -> Path | None:
    try:
        from src.app_paths import get_app_dir
        p = get_app_dir() / "assets" / "tallyflow_mark_print.png"
        return p if p.exists() else None
    except Exception:
        return None


def _logo_size(path: Path, height: float) -> tuple[float, float]:
    """Width/height keeping the logo's aspect ratio."""
    try:
        from reportlab.lib.utils import ImageReader
        iw, ih = ImageReader(str(path)).getSize()
        return height * iw / ih, height
    except Exception:
        return height, height


class _ReportCanvas(canvas.Canvas):
    """Draws the branded header and the footer (with 'Page X of Y') on every page."""

    report_meta: dict = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(total)
            super().showPage()
        super().save()

    def _draw_chrome(self, total: int) -> None:
        meta = self.report_meta
        self.saveState()
        top = PAGE_H - MARGIN
        # Logo mark + wordmark
        logo = _logo_path()
        x = MARGIN
        if logo:
            lw, lh = _logo_size(logo, height=26)
            self.drawImage(str(logo), x, top - 29, width=lw, height=lh, mask="auto")
            x += lw + 8
        self.setFont(FONT_BOLD, 17)
        self.setFillColor(INK)
        self.drawString(x, top - 24, "Tally")
        tw = pdfmetrics.stringWidth("Tally", FONT_BOLD, 17)
        self.setFont(FONT, 17)
        self.setFillColor(FLOW_TEAL)
        self.drawString(x + tw, top - 24, "Flow")
        # Right: report name + company
        self.setFont(FONT_BOLD, 12)
        self.setFillColor(INK)
        self.drawRightString(PAGE_W - MARGIN, top - 14, "Audit Trail Report")
        self.setFont(FONT, 8.5)
        self.setFillColor(MUTED)
        self.drawRightString(PAGE_W - MARGIN, top - 27, f"{meta.get('company', '')}  ·  {meta.get('period', '')}")
        # Accent rule (brand gradient approximated with two segments)
        y = top - 40
        self.setLineWidth(2)
        self.setStrokeColor(TEAL)
        self.line(MARGIN, y, MARGIN + (PAGE_W - 2 * MARGIN) * 0.35, y)
        self.setStrokeColor(BLUE)
        self.line(MARGIN + (PAGE_W - 2 * MARGIN) * 0.35, y, PAGE_W - MARGIN, y)
        # Footer
        self.setLineWidth(0.5)
        self.setStrokeColor(LINE)
        self.line(MARGIN, 30, PAGE_W - MARGIN, 30)
        self.setFont(FONT, 7.5)
        self.setFillColor(MUTED)
        self.drawString(
            MARGIN, 18,
            f"Generated by TallyFlow on {meta.get('generated_on', '')} by {meta.get('generated_by', '')}"
            "  ·  MCA Companies (Accounts) Rules, 2014 - Rule 3(1)  ·  Confidential",
        )
        self.drawRightString(PAGE_W - MARGIN, 18, f"Page {self._pageNumber} of {total}")
        self.restoreState()


# ------------------------------------------------------------------ report
def generate_audit_pdf(
    audit_records: list[dict[str, Any]],
    company_filter: str = "All Companies",
    user_filter: str = "All Users",
    action_filter: str = "All Actions",
    date_filter: str | None = None,
    generated_by: str = "admin",
) -> bytes:
    """Build the audit trail PDF and return its bytes."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN + 52, bottomMargin=44,
        title="TallyFlow Audit Trail Report", author="TallyFlow",
        subject="MCA Companies (Accounts) Rules, 2014 - Rule 3(1) audit trail",
    )
    width = PAGE_W - 2 * MARGIN

    def style(name, size, font=FONT, color=BODY, leading=None, **kw):
        return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading or size * 1.32, textColor=color, **kw)

    s_title = style("title", 18, FONT_BOLD, INK)
    s_sub = style("sub", 9.5, color=MUTED)
    s_label = style("label", 7.5, FONT_BOLD, MUTED)
    s_value = style("value", 9.5, FONT_BOLD, INK)
    s_kpi_n = style("kpin", 17, FONT_BOLD, INK, leading=20)
    s_kpi_l = style("kpil", 7.5, color=MUTED)
    s_th = style("th", 7.5, FONT_BOLD, colors.white)
    s_cell = style("cell", 8.5)
    s_small = style("small", 7, color=MUTED)
    s_num = style("num", 7.5, color=MUTED, alignment=TA_RIGHT)

    company = clean_pdf_text(company_filter) or "All Companies"
    period = clean_pdf_text(date_filter) if date_filter else "All dates"
    try:
        period = datetime.strptime(period, "%Y-%m-%d").strftime("%d-%m-%Y")
    except ValueError:
        pass
    generated_on = datetime.now().strftime("%d-%m-%Y %H:%M IST")
    _ReportCanvas.report_meta = {
        "company": company, "period": period,
        "generated_on": generated_on, "generated_by": clean_pdf_text(generated_by) or "admin",
    }

    story: list = []
    story.append(Paragraph("Audit Trail Report", s_title))
    story.append(Spacer(1, 3))
    story.append(Paragraph(
        "Every change made through TallyFlow - sign-ins, bills, payments, ledgers and user changes - "
        "recorded as required by the Companies (Accounts) Rules, 2014, Rule 3(1).", s_sub))
    story.append(Spacer(1, 10))

    # Report details
    def detail(label, value):
        return [Paragraph(label.upper(), s_label), Paragraph(escape(value), s_value)]

    details = Table(
        [[*detail("Company", company), *detail("Period", period), *detail("User", clean_pdf_text(user_filter) or "All Users")],
         [*detail("Activity", clean_pdf_text(action_filter) or "All Actions"), *detail("Generated on", generated_on),
          *detail("Generated by", clean_pdf_text(generated_by) or "admin")]],
        colWidths=[78, width / 3 - 78] * 3,
    )
    details.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), ZEBRA),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(details)
    story.append(Spacer(1, 10))

    # Summary tiles
    codes = [str(r.get("action", "")) for r in audit_records]
    statuses = [clean_pdf_text(r.get("status", "SUCCESS")) for r in audit_records]
    failed = sum(1 for s in statuses if not _is_success(s))
    by_label = Counter(activity_label(c) for c in codes)
    kpis = [
        (str(len(audit_records)), "Entries in this report"),
        (str(len(audit_records) - failed), "Successful"),
        (str(failed), "Failed / blocked"),
        (str(len({r.get('username') for r in audit_records})), "Users"),
        (str(sum(v for k, v in by_label.items() if k.startswith("Bill"))), "Bill changes"),
        (str(by_label.get("Payment posted", 0)), "Payments posted"),
    ]
    tiles = Table(
        [[Paragraph(n, s_kpi_n) for n, _ in kpis], [Paragraph(l, s_kpi_l) for _, l in kpis]],
        colWidths=[width / len(kpis)] * len(kpis),
    )
    tile_style = [
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEBEFORE", (1, 0), (-1, -1), 0.6, LINE),
        ("TOPPADDING", (0, 0), (-1, 0), 7), ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
    ]
    if failed:
        tile_style.append(("TEXTCOLOR", (2, 0), (2, 0), colors.HexColor("#DC2626")))
    tiles.setStyle(TableStyle(tile_style))
    story.append(tiles)
    story.append(Spacer(1, 12))

    # Entries table
    header = ["#", "Date & time (IST)", "User", "Activity", "Company", "Reference", "Details", "Result"]
    col_w = [24, 74, 82, 108, 74, 92, 0, 52]
    col_w[6] = width - sum(col_w)
    rows = [[Paragraph(h, s_th) for h in header]]
    result_cells = []
    for i, r in enumerate(audit_records, start=1):
        code = clean_pdf_text(r.get("action", "")) or "UNKNOWN"
        ts = clean_pdf_text(r.get("timestamp", ""))
        date_part, _, time_part = ts.partition(" ")
        try:
            date_part = datetime.strptime(date_part, "%Y-%m-%d").strftime("%d-%m-%Y")
        except ValueError:
            pass
        role = clean_pdf_text(r.get("role", "")).capitalize()
        status = clean_pdf_text(r.get("status", "SUCCESS")) or "SUCCESS"
        ok = _is_success(status)
        color = activity_color(code).hexval()[2:]
        rows.append([
            Paragraph(str(i), s_num),
            Paragraph(f"{escape(date_part)}<br/><font color='#64748B'>{escape(time_part)}</font>", s_cell),
            Paragraph(f"<b>{_p(r.get('username', '')) or '-'}</b><br/><font size='7' color='#64748B'>{escape(role)}</font>", s_cell),
            Paragraph(f"<font color='#{color}'><b>{escape(activity_label(code))}</b></font>"
                      f"<br/><font size='6.5' color='#94A3B8'>{escape(code)}</font>", s_cell),
            Paragraph(_p(r.get("company", "")) or "-", s_cell),
            Paragraph(f"<b>{_p(r.get('target_ref', '')) or '-'}</b>", s_cell),
            Paragraph(_p(r.get("diff_summary", "")) or "<font color='#94A3B8'>No details recorded</font>", s_cell),
            Paragraph(f"<b>{'Success' if ok else escape(status.capitalize())}</b>",
                      style(f"res{i}", 8, FONT_BOLD, colors.HexColor("#047857" if ok else "#B91C1C"))),
        ])
        result_cells.append((i, ok))

    if len(rows) == 1:
        rows.append(["", "", "", "", "", "", Paragraph("No audit entries match these filters.", s_cell), ""])

    table = Table(rows, colWidths=col_w, repeatRows=1)
    ts_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
    ]
    for i in range(1, len(rows)):
        if i % 2 == 0:
            ts_cmds.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    for i, ok in result_cells:
        ts_cmds.append(("BACKGROUND", (7, i), (7, i), colors.HexColor("#ECFDF5" if ok else "#FEF2F2")))
    table.setStyle(TableStyle(ts_cmds))
    story.append(table)

    doc.build(story, canvasmaker=_ReportCanvas)
    return buffer.getvalue()
