"""Evidence-grounded PDF report generator for LedgerLens invoices (Team Member 4)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Iterable, Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .schemas import (
    InvoiceReportContext,
    ReportDiscrepancyItem,
    ReportLinkedRecordItem,
    ReportPaymentMatchItem,
)

_PAGE_WIDTH, _PAGE_HEIGHT = A4
_MARGIN_X = 16 * mm
_MARGIN_TOP = 18 * mm
_MARGIN_BOTTOM = 18 * mm
_CONTENT_WIDTH = _PAGE_WIDTH - (2 * _MARGIN_X)

_BRAND_NAVY = colors.HexColor("#102A43")
_SLATE_TEXT = colors.HexColor("#243B53")
_MUTED_TEXT = colors.HexColor("#486581")
_BORDER_GRAY = colors.HexColor("#CBD2D9")
_ROW_ALT_BG = colors.HexColor("#F8FAFC")
_HEADER_BG = colors.HexColor("#E6EFF8")
_NOTICE_BG = colors.HexColor("#FFFBEB")
_NOTICE_BORDER = colors.HexColor("#D97706")
_CONFIRMED_BG = colors.HexColor("#ECFDF5")
_CONFIRMED_BORDER = colors.HexColor("#059669")
_PENDING_BG = colors.HexColor("#FFF7ED")
_PENDING_BORDER = colors.HexColor("#EA580C")
_REJECTED_BG = colors.HexColor("#FEF2F2")
_REJECTED_BORDER = colors.HexColor("#DC2626")


def _esc(value: object) -> str:
    if value is None:
        return "—"
    text = str(value).strip()
    return escape(text) if text else "—"


def _fmt_money(amount: Optional[Decimal], currency: Optional[str]) -> str:
    if amount is None:
        return "—"
    quantized = Decimal(amount).quantize(Decimal("0.01"))
    curr = (currency or "").strip()
    return f"{curr} {quantized:,.2f}".strip()


def _fmt_dt(value: Optional[datetime]) -> str:
    if value is None:
        return "—"
    return value.strftime("%Y-%m-%d %H:%M:%S %Z").strip()


def _fmt_date(value: object) -> str:
    if value is None:
        return "—"
    return str(value)


class _NumberedCanvas(Canvas):
    """Canvas subclass that stamps consistent page footers ('Page X of Y')."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, object]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        self.saveState()
        self.setStrokeColor(_BORDER_GRAY)
        self.setLineWidth(0.5)
        self.line(_MARGIN_X, 13 * mm, _PAGE_WIDTH - _MARGIN_X, 13 * mm)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(_MUTED_TEXT)
        self.drawString(
            _MARGIN_X,
            9 * mm,
            "LedgerLens Evidence Report — Informational summary only; not a legally certified statement.",
        )
        self.drawRightString(
            _PAGE_WIDTH - _MARGIN_X,
            9 * mm,
            f"Page {self._pageNumber} of {page_count}",
        )
        self.restoreState()


def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "LLTitle",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=_BRAND_NAVY,
            spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "LLSubtitle",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=_MUTED_TEXT,
            spaceAfter=6,
        ),
        "section": ParagraphStyle(
            "LLSection",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=_BRAND_NAVY,
            spaceBefore=10,
            spaceAfter=4,
        ),
        "subsection": ParagraphStyle(
            "LLSubsection",
            parent=base["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=12,
            textColor=_SLATE_TEXT,
            spaceBefore=6,
            spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "LLBody",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            textColor=_SLATE_TEXT,
        ),
        "muted": ParagraphStyle(
            "LLMuted",
            parent=base["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=8.2,
            leading=11,
            textColor=_MUTED_TEXT,
        ),
        "cell": ParagraphStyle(
            "LLCell",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=_SLATE_TEXT,
        ),
        "cell_bold": ParagraphStyle(
            "LLCellBold",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10.5,
            textColor=_BRAND_NAVY,
        ),
        "notice": ParagraphStyle(
            "LLNotice",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.2,
            leading=11,
            textColor=colors.HexColor("#78350F"),
        ),
    }


def _styled_table(
    rows: list[list[Paragraph]],
    col_widths: list[float],
    *,
    header_bg: colors.Color = _HEADER_BG,
    border_color: colors.Color = _BORDER_GRAY,
    repeat_header: bool = True,
) -> Table:
    table = Table(
        rows,
        colWidths=col_widths,
        repeatRows=1 if repeat_header and len(rows) > 1 else 0,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), header_bg),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _ROW_ALT_BG]),
                ("BOX", (0, 0), (-1, -1), 0.6, border_color),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, border_color),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


class InvoicePdfGenerator:
    """ReportLab-based implementation of `InvoiceReportRenderer`."""

    def render_invoice_report_pdf(self, context: InvoiceReportContext) -> bytes:
        """Render an evidence-linked PDF document from a verified `InvoiceReportContext`."""
        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=_MARGIN_X,
            rightMargin=_MARGIN_X,
            topMargin=_MARGIN_TOP,
            bottomMargin=_MARGIN_BOTTOM,
            title=f"LedgerLens Invoice Report - {context.invoice_number or context.invoice_record_id}",
            author="LedgerLens",
        )
        styles = _build_styles()
        story: list[object] = []

        # 1. Header & Informational Disclaimer
        inv_label = context.invoice_number or str(context.invoice_record_id)
        story.append(_p(f"LedgerLens Evidence Report — {_esc(inv_label)}", styles["title"]))
        story.append(
            _p(
                f"Invoice Record ID: <font name='Courier'>{_esc(context.invoice_record_id)}</font> "
                f"&nbsp;|&nbsp; Generated: {_esc(_fmt_dt(context.generated_at))}",
                styles["subtitle"],
            )
        )

        notice_table = Table(
            [[_p(f"<b>Informational Notice:</b> {_esc(context.disclaimer)}", styles["notice"])]],
            colWidths=[_CONTENT_WIDTH],
        )
        notice_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _NOTICE_BG),
                    ("BOX", (0, 0), (-1, -1), 0.8, _NOTICE_BORDER),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(notice_table)
        story.append(Spacer(1, 6))

        # 2. Invoice Metadata & Source Evidence
        story.append(_p("1. Invoice Details &amp; Primary Source Reference", styles["section"]))
        meta_rows = [
            [_p("Field", styles["cell_bold"]), _p("Value", styles["cell_bold"]), _p("Field", styles["cell_bold"]), _p("Value", styles["cell_bold"])],
            [
                _p("Invoice Number", styles["cell_bold"]),
                _p(_esc(context.invoice_number), styles["cell"]),
                _p("Extraction Status", styles["cell_bold"]),
                _p(_esc(context.extraction_status), styles["cell"]),
            ],
            [
                _p("Seller", styles["cell_bold"]),
                _p(_esc(context.seller_name), styles["cell"]),
                _p("Buyer", styles["cell_bold"]),
                _p(_esc(context.buyer_name), styles["cell"]),
            ],
            [
                _p("Issue Date", styles["cell_bold"]),
                _p(_esc(_fmt_date(context.issue_date)), styles["cell"]),
                _p("Due Date", styles["cell_bold"]),
                _p(_esc(_fmt_date(context.due_date)), styles["cell"]),
            ],
            [
                _p("Total Amount", styles["cell_bold"]),
                _p(_esc(_fmt_money(context.total_amount, context.currency)), styles["cell_bold"]),
                _p("Source Document", styles["cell_bold"]),
                _p(
                    f"{_esc(context.invoice_source_document.file_name)}<br/>"
                    f"<font name='Courier' size='7'>{_esc(context.invoice_source_document.document_id)}</font>",
                    styles["cell"],
                ),
            ],
        ]
        story.append(
            _styled_table(
                meta_rows,
                [_CONTENT_WIDTH * 0.17, _CONTENT_WIDTH * 0.33, _CONTENT_WIDTH * 0.17, _CONTENT_WIDTH * 0.33],
            )
        )

        if context.invoice_field_evidence:
            story.append(_p("Invoice Field Evidence Locators", styles["subsection"]))
            ev_rows = [
                [
                    _p("Field", styles["cell_bold"]),
                    _p("Page", styles["cell_bold"]),
                    _p("Row", styles["cell_bold"]),
                    _p("Extracted Source Snippet", styles["cell_bold"]),
                ]
            ]
            for ev in context.invoice_field_evidence:
                ev_rows.append(
                    [
                        _p(_esc(ev.field), styles["cell"]),
                        _p(_esc(ev.page), styles["cell"]),
                        _p(_esc(ev.row), styles["cell"]),
                        _p(_esc(ev.text), styles["cell"]),
                    ]
                )
            story.append(
                _styled_table(
                    ev_rows,
                    [_CONTENT_WIDTH * 0.20, _CONTENT_WIDTH * 0.10, _CONTENT_WIDTH * 0.10, _CONTENT_WIDTH * 0.60],
                )
            )

        # 3. Balance Summary (Confirmed vs Pending/Projected clearly separated)
        story.append(_p("2. Reconciliation Balance Summary", styles["section"]))
        bal = context.balance_summary
        curr = bal.currency
        bal_rows = [
            [
                _p("Balance Category", styles["cell_bold"]),
                _p("Verification Basis", styles["cell_bold"]),
                _p("Amount", styles["cell_bold"]),
            ],
            [
                _p("Invoice Payable Total", styles["cell"]),
                _p("Extracted &amp; persisted invoice total", styles["cell"]),
                _p(_esc(_fmt_money(bal.invoice_amount, curr)), styles["cell_bold"]),
            ],
            [
                _p("Confirmed Paid", styles["cell_bold"]),
                _p("Confirmed payment matches only (excludes pending &amp; rejected)", styles["cell"]),
                _p(_esc(_fmt_money(bal.confirmed_paid, curr)), styles["cell_bold"]),
            ],
            [
                _p("Confirmed Outstanding", styles["cell_bold"]),
                _p("Invoice total minus confirmed paid", styles["cell"]),
                _p(_esc(_fmt_money(bal.confirmed_outstanding, curr)), styles["cell_bold"]),
            ],
            [
                _p("Pending Review Payment (Not Confirmed)", styles["cell"]),
                _p("Uncertain candidates awaiting human approval — NOT counted as paid", styles["cell"]),
                _p(_esc(_fmt_money(bal.pending_payment, curr)), styles["cell"]),
            ],
            [
                _p("Projected Outstanding if Pending Approved (Informational)", styles["cell"]),
                _p("Hypothetical projection only; not a confirmed balance", styles["cell"]),
                _p(_esc(_fmt_money(bal.projected_outstanding_if_pending_approved, curr)), styles["cell"]),
            ],
        ]
        story.append(
            _styled_table(
                bal_rows,
                [_CONTENT_WIDTH * 0.36, _CONTENT_WIDTH * 0.44, _CONTENT_WIDTH * 0.20],
            )
        )

        # 4. Linked Records (PO, GRN via PO, Delivery Note)
        story.append(_p("3. Linked Supporting Records", styles["section"]))
        story.extend(self._build_linked_records_section(context.linked_records, styles))

        # 5. Payment Matches Partitioned by Status
        story.append(_p("4. Payment Matches Breakdown", styles["section"]))
        story.extend(
            self._build_match_section(
                "4.1 Confirmed Payments (Included in Confirmed Paid)",
                context.confirmed_matches,
                styles,
                header_bg=_CONFIRMED_BG,
                border_color=_CONFIRMED_BORDER,
                empty_msg="No confirmed payment matches recorded for this invoice.",
            )
        )
        story.extend(
            self._build_match_section(
                "4.2 Pending Review Candidates (Excluded from Confirmed Paid — Human Review Required)",
                context.pending_matches,
                styles,
                header_bg=_PENDING_BG,
                border_color=_PENDING_BORDER,
                empty_msg="No pending-review payment matches awaiting verification.",
            )
        )
        story.extend(
            self._build_match_section(
                "4.3 Rejected Candidates (Excluded from Confirmed &amp; Projected Totals)",
                context.rejected_matches,
                styles,
                header_bg=_REJECTED_BG,
                border_color=_REJECTED_BORDER,
                empty_msg="No rejected payment match candidates.",
            )
        )

        # 6. Human Verification Events
        story.append(_p("5. Human Verification Audit Log", styles["section"]))
        if context.verification_events:
            ve_rows = [
                [
                    _p("Timestamp", styles["cell_bold"]),
                    _p("Decision", styles["cell_bold"]),
                    _p("Reviewer", styles["cell_bold"]),
                    _p("Match ID", styles["cell_bold"]),
                    _p("Notes", styles["cell_bold"]),
                ]
            ]
            for ve in context.verification_events:
                ve_rows.append(
                    [
                        _p(_esc(_fmt_dt(ve.created_at)), styles["cell"]),
                        _p(_esc(ve.decision.upper()), styles["cell_bold"]),
                        _p(_esc(ve.reviewer_name), styles["cell"]),
                        _p(f"<font name='Courier' size='7'>{_esc(ve.payment_match_id)}</font>", styles["cell"]),
                        _p(_esc(ve.notes), styles["cell"]),
                    ]
                )
            story.append(
                _styled_table(
                    ve_rows,
                    [
                        _CONTENT_WIDTH * 0.19,
                        _CONTENT_WIDTH * 0.11,
                        _CONTENT_WIDTH * 0.15,
                        _CONTENT_WIDTH * 0.23,
                        _CONTENT_WIDTH * 0.32,
                    ],
                )
            )
        else:
            story.append(_p("No human verification decisions have been recorded yet.", styles["muted"]))

        # 7. Discrepancies
        story.append(_p("6. Discrepancies &amp; Exceptions", styles["section"]))
        story.extend(self._build_discrepancies_section(context.discrepancies, styles))

        # 8. Evidence-Linked Transaction Timeline
        story.append(_p("7. Source-Linked Transaction Timeline", styles["section"]))
        if context.timeline_events:
            tl_rows = [
                [
                    _p("Event Date", styles["cell_bold"]),
                    _p("Event Type", styles["cell_bold"]),
                    _p("Description", styles["cell_bold"]),
                    _p("Source Document ID", styles["cell_bold"]),
                ]
            ]
            for ev in context.timeline_events:
                tl_rows.append(
                    [
                        _p(_esc(_fmt_date(ev.event_date)), styles["cell"]),
                        _p(_esc(ev.event_type), styles["cell"]),
                        _p(_esc(ev.description), styles["cell"]),
                        _p(
                            f"<font name='Courier' size='7'>{_esc(ev.source_document_id)}</font>",
                            styles["cell"],
                        ),
                    ]
                )
            story.append(
                _styled_table(
                    tl_rows,
                    [_CONTENT_WIDTH * 0.14, _CONTENT_WIDTH * 0.21, _CONTENT_WIDTH * 0.41, _CONTENT_WIDTH * 0.24],
                )
            )
        else:
            story.append(_p("No timeline events recorded for this invoice.", styles["muted"]))

        # 9. Source Documents Register
        story.append(_p("8. Supporting Source Documents Register", styles["section"]))
        if context.source_documents:
            doc_rows = [
                [
                    _p("File Name", styles["cell_bold"]),
                    _p("Document Type", styles["cell_bold"]),
                    _p("Document ID (UUID)", styles["cell_bold"]),
                    _p("Uploaded At", styles["cell_bold"]),
                ]
            ]
            for src in context.source_documents:
                doc_rows.append(
                    [
                        _p(_esc(src.file_name), styles["cell_bold"]),
                        _p(_esc(src.document_type), styles["cell"]),
                        _p(f"<font name='Courier' size='7'>{_esc(src.document_id)}</font>", styles["cell"]),
                        _p(_esc(_fmt_dt(src.uploaded_at)), styles["cell"]),
                    ]
                )
            story.append(
                _styled_table(
                    doc_rows,
                    [_CONTENT_WIDTH * 0.28, _CONTENT_WIDTH * 0.18, _CONTENT_WIDTH * 0.32, _CONTENT_WIDTH * 0.22],
                )
            )
        else:
            story.append(_p("No source documents attached.", styles["muted"]))

        doc.build(story, canvasmaker=_NumberedCanvas)
        return buffer.getvalue()

    def _build_linked_records_section(
        self,
        records: Iterable[ReportLinkedRecordItem],
        styles: dict[str, ParagraphStyle],
    ) -> list[object]:
        items = list(records)
        if not items:
            return [_p("No linked Purchase Order, GRN, or Delivery Note records.", styles["muted"])]

        rows = [
            [
                _p("Type / Number", styles["cell_bold"]),
                _p("Relationship / Status", styles["cell_bold"]),
                _p("Date / Amount", styles["cell_bold"]),
                _p("Source Document &amp; Evidence", styles["cell_bold"]),
            ]
        ]
        for rec in items:
            ev_summary = "; ".join(
                f"{ev.field} (p.{ev.page or '?'}): {ev.text}"
                for ev in rec.field_evidence[:3]
            )
            src_block = (
                f"{_esc(rec.source_file_name)}<br/>"
                f"<font name='Courier' size='7'>{_esc(rec.source_document_id)}</font>"
            )
            if ev_summary:
                src_block += f"<br/><i>{_esc(ev_summary)}</i>"

            rows.append(
                [
                    _p(
                        f"<b>{_esc(rec.record_type)}</b><br/>{_esc(rec.record_number)}<br/>"
                        f"<font name='Courier' size='7'>{_esc(rec.record_id)}</font>",
                        styles["cell"],
                    ),
                    _p(f"{_esc(rec.relationship_type)}<br/>Status: <b>{_esc(rec.link_status)}</b>", styles["cell"]),
                    _p(
                        f"{_esc(_fmt_date(rec.issue_date))}<br/>{_esc(_fmt_money(rec.total_amount, rec.currency))}",
                        styles["cell"],
                    ),
                    _p(src_block, styles["cell"]),
                ]
            )

        return [
            _styled_table(
                rows,
                [_CONTENT_WIDTH * 0.25, _CONTENT_WIDTH * 0.20, _CONTENT_WIDTH * 0.19, _CONTENT_WIDTH * 0.36],
            )
        ]

    def _build_match_section(
        self,
        heading: str,
        matches: Iterable[ReportPaymentMatchItem],
        styles: dict[str, ParagraphStyle],
        *,
        header_bg: colors.Color,
        border_color: colors.Color,
        empty_msg: str,
    ) -> list[object]:
        items = list(matches)
        elements: list[object] = [_p(heading, styles["subsection"])]
        if not items:
            elements.append(_p(empty_msg, styles["muted"]))
            return elements

        rows = [
            [
                _p("Payment Ref / Date", styles["cell_bold"]),
                _p("Allocated", styles["cell_bold"]),
                _p("Sender &amp; Bank Reference", styles["cell_bold"]),
                _p("Confidence &amp; Match Reasons", styles["cell_bold"]),
                _p("Source File / Row", styles["cell_bold"]),
            ]
        ]
        for m in items:
            conf_str = f"{float(m.confidence_score):.2f}" if m.confidence_score is not None else "—"
            reasons_html = "<br/>".join(f"• {_esc(r)}" for r in m.match_reasons) if m.match_reasons else "—"
            row_loc = f"Row {m.source_row_number}" if m.source_row_number is not None else "Row —"
            rows.append(
                [
                    _p(
                        f"<b>{_esc(m.external_reference)}</b><br/>{_esc(_fmt_date(m.transaction_date))}<br/>"
                        f"<font name='Courier' size='7'>{_esc(m.payment_id)}</font>",
                        styles["cell"],
                    ),
                    _p(_esc(_fmt_money(m.allocated_amount, m.currency)), styles["cell_bold"]),
                    _p(f"Sender: {_esc(m.sender_name)}<br/>Ref: {_esc(m.reference_text)}", styles["cell"]),
                    _p(f"Score: <b>{_esc(conf_str)}</b><br/>{reasons_html}", styles["cell"]),
                    _p(
                        f"{_esc(m.source_file_name)}<br/>{_esc(row_loc)}<br/>"
                        f"<font name='Courier' size='7'>{_esc(m.source_document_id)}</font>",
                        styles["cell"],
                    ),
                ]
            )

        elements.append(
            _styled_table(
                rows,
                [
                    _CONTENT_WIDTH * 0.21,
                    _CONTENT_WIDTH * 0.13,
                    _CONTENT_WIDTH * 0.22,
                    _CONTENT_WIDTH * 0.25,
                    _CONTENT_WIDTH * 0.19,
                ],
                header_bg=header_bg,
                border_color=border_color,
            )
        )
        return elements

    def _build_discrepancies_section(
        self,
        discrepancies: Iterable[ReportDiscrepancyItem],
        styles: dict[str, ParagraphStyle],
    ) -> list[object]:
        items = list(discrepancies)
        if not items:
            return [_p("No discrepancies linked to this invoice or its payments.", styles["muted"])]

        rows = [
            [
                _p("Type", styles["cell_bold"]),
                _p("Severity / Status", styles["cell_bold"]),
                _p("Description", styles["cell_bold"]),
                _p("Related IDs", styles["cell_bold"]),
            ]
        ]
        for d in items:
            rel_parts = []
            if d.related_record_id is not None:
                rel_parts.append(f"Rec: <font name='Courier' size='7'>{_esc(d.related_record_id)}</font>")
            if d.related_payment_id is not None:
                rel_parts.append(f"Pay: <font name='Courier' size='7'>{_esc(d.related_payment_id)}</font>")
            rows.append(
                [
                    _p(_esc(d.discrepancy_type), styles["cell_bold"]),
                    _p(f"{_esc(d.severity)} / <b>{_esc(d.status)}</b>", styles["cell"]),
                    _p(_esc(d.description), styles["cell"]),
                    _p("<br/>".join(rel_parts) if rel_parts else "—", styles["cell"]),
                ]
            )
        return [
            _styled_table(
                rows,
                [_CONTENT_WIDTH * 0.24, _CONTENT_WIDTH * 0.14, _CONTENT_WIDTH * 0.37, _CONTENT_WIDTH * 0.25],
            )
        ]


def render_invoice_report_pdf(context: InvoiceReportContext) -> bytes:
    """Module-level convenience wrapper matching `InvoiceReportRenderer` contract."""
    return InvoicePdfGenerator().render_invoice_report_pdf(context)
