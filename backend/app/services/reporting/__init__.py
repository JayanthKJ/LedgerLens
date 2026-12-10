"""Reporting integration package for Team Member 4 PDF report generation."""

from .interface import (
    InvoiceReportRenderer,
    build_invoice_report_context,
    get_report_renderer,
    register_report_renderer,
)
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
]
