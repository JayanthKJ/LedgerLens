"""Backend database orchestration services wrapping domain packages."""

from .dashboard_service import get_dashboard_summary, get_invoice_timeline
from .discrepancy_service import get_discrepancy_detail, list_discrepancies
from .document_service import (
    execute_document_processing,
    get_document_extraction_payload,
    get_document_or_404,
    list_documents,
    queue_document_processing,
    resolve_document_file,
    upload_document_file,
)
from .linking_service import list_link_suggestions, review_transaction_link, sync_record_links
from .party_service import get_or_create_party
from .reconciliation_service import (
    add_invoice_adjustment,
    create_manual_allocation,
    create_split_allocations,
    get_invoice_history,
    get_invoice_reconciliation_summary,
    get_payment_event_detail,
    list_invoice_adjustments,
    list_payment_events,
    list_payment_matches,
    run_reconciliation,
    verify_payment_match,
)
from .record_service import (
    apply_record_field_corrections,
    get_financial_record_detail,
    list_financial_records,
)

__all__ = [
    "add_invoice_adjustment",
    "apply_record_field_corrections",
    "create_manual_allocation",
    "create_split_allocations",
    "execute_document_processing",
    "get_dashboard_summary",
    "get_discrepancy_detail",
    "get_document_extraction_payload",
    "get_document_or_404",
    "get_financial_record_detail",
    "get_invoice_history",
    "get_invoice_reconciliation_summary",
    "get_invoice_timeline",
    "get_or_create_party",
    "get_payment_event_detail",
    "list_discrepancies",
    "list_documents",
    "list_financial_records",
    "list_invoice_adjustments",
    "list_link_suggestions",
    "list_payment_events",
    "list_payment_matches",
    "queue_document_processing",
    "resolve_document_file",
    "review_transaction_link",
    "run_reconciliation",
    "sync_record_links",
    "upload_document_file",
    "verify_payment_match",
]
