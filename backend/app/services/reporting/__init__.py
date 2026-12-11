"""Reporting integration package for Team Member 4 PDF report generation."""

from .interface import (
    InvoiceReportRenderer,
    build_invoice_report_context,
    get_report_renderer,
    register_report_renderer,
)
from .pdf_generator import InvoicePdfGenerator, render_invoice_report_pdf
from .schemas import (
    InvoiceReportContext,
    ReportDiscrepancyItem,
    ReportLinkedRecordItem,
    ReportPaymentMatchItem,
    ReportSourceDocumentRef,
    ReportTimelineItem,
    ReportVerificationEventItem,
)

__all__ = [
    "InvoicePdfGenerator",
    "InvoiceReportContext",
    "InvoiceReportRenderer",
    "ReportDiscrepancyItem",
    "ReportLinkedRecordItem",
    "ReportPaymentMatchItem",
    "ReportSourceDocumentRef",
    "ReportTimelineItem",
    "ReportVerificationEventItem",
    "build_invoice_report_context",
    "get_report_renderer",
    "register_report_renderer",
    "render_invoice_report_pdf",
]
