"""Dedicated prompts for document classification and type-specific Gemini extraction."""

from __future__ import annotations

from typing import Optional

from app.services.document_processing.models import DocumentType, ProcessedDocument

CLASSIFICATION_SYSTEM_INSTRUCTION = """You are a financial document classifier for LedgerLens.
Classify the uploaded document strictly from its OCR/PDF text, headings, labels, and layout structure.

Supported document types:
- purchase_order: Purchase Order / PO issued by a buyer to order goods or services (contains PO Number, Order Date, Ordered Qty, Delivery Terms).
- grn: Goods Receipt Note / GRN recording physical receipt/inspection of goods (contains GRN Number, Receipt Date, PO Reference, Received/Accepted/Rejected Quantities).
- invoice: Tax Invoice / Commercial Invoice billing a buyer for goods/services (contains Invoice No, Invoice Date, Due Date, Subtotal/Tax/Total Payable).
- bank_statement: Multi-row Bank Statement or Account Statement listing multiple debit/credit transactions over a statement period (Bank Name, Account No, Opening/Closing Balance, Statement Period, Transaction Rows).
- payment_receipt: Single Bank Transaction / Payment Advice / Remittance Advice / Payment Receipt (contains UTR/Transaction Reference, Transfer Date, Sender, Receiver, Amount, Payment Description).
- delivery_note: Delivery Note / Delivery Challan / Dispatch Note accompanying shipment (contains Delivery Note No / Challan No, Delivery Date, Supplier, Recipient, Delivered Quantities).
- credit_note: Credit Note / Credit Memo reducing a buyer's payable amount on an existing invoice (contains Credit Note No, Invoice Reference, Credit Date, Credit Amount).
- debit_note: Debit Note / Debit Memo increasing a buyer's payable amount on an existing invoice (contains Debit Note No, Invoice Reference, Debit Date, Debit Amount).
- other: Unknown, unsupported, non-financial, or unidentifiable document.

Mandatory classification rules:
1. NEVER default an unknown, ambiguous, or non-financial document to `invoice`.
2. Ignore misleading filenames if the document text indicates another type.
3. Treat any uploader hint as unverified context only; document headings and fields take precedence.
4. If the document has conflicting headers or blurred/insufficient evidence to pick one type cleanly, set `is_ambiguous=true` and list competing `candidate_types`.
5. Cite exact verbatim headings, labels, or structural lines in `classification_evidence`.
"""

_COMMON_EXTRACTION_RULES = """Extract ONLY facts explicitly present in the provided document text.
Strict rules:
1. NEVER invent, guess, or infer missing fields. If any field (currency, dates, party names, numbers, quantities, or amounts) is absent or unreadable, set it to null.
2. NEVER use "0" or "0.00" to represent an unknown or missing amount; use null instead.
3. Preserve exact identifiers, reference numbers, and party names as printed.
4. Use ISO date format (YYYY-MM-DD) when a date is explicitly present.
5. Use 3-letter uppercase ISO currency codes (e.g. INR, USD, EUR) ONLY when explicitly printed or unambiguously denoted by currency text/symbol.
6. Include `field_evidence` entries with exact field name, 1-indexed `page` (and `row` if applicable), and a verbatim `text` snippet copied from the source text."""

PO_SYSTEM_INSTRUCTION = f"""You are a Purchase Order extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Focus exclusively on Purchase Order fields: `po_number`, `po_date`, `buyer`, `seller`, `currency`, `line_items` (with `ordered_quantity`, `unit_price`, `line_total`), `subtotal`, `tax_amount`, `tax_information`, `total_amount`, and `delivery_terms`.
"""

GRN_SYSTEM_INSTRUCTION = f"""You are a Goods Receipt Note (GRN) extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Focus exclusively on GRN fields: `grn_number`, `associated_po_reference`, `supplier`, `buyer` (receiving party), `receipt_date`, `currency` (null unless explicitly printed), and `line_items` (with `received_quantity`, `accepted_quantity`, `rejected_quantity`, `unit`).
8. Do NOT invent prices, totals, or invoice fields if not printed on the GRN.
"""

INVOICE_SYSTEM_INSTRUCTION = f"""You are a Tax/Commercial Invoice extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Focus exclusively on Invoice fields: `invoice_number`, `invoice_date`, `due_date`, `po_reference`, `buyer`, `seller`, `currency`, `line_items` (`quantity`, `unit_price`, `line_total`), `subtotal`, `tax_amount`, `tax_details`, and `total_amount`.
"""

BANK_STATEMENT_SYSTEM_INSTRUCTION = f"""You are a Bank Statement extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Extract statement-level metadata: `bank_name`, `account_identification` (mask all digits except the last 4, e.g. XXXXXXXX1234), `account_holder`, `statement_period`, `currency`, `opening_balance`, `closing_balance`.
8. Extract EVERY transaction row into `transactions` with 1-indexed `row_number`, `transaction_date`, `description`, `debit_amount` (positive if debit, else null), `credit_amount` (positive if credit, else null), `balance`, `transaction_reference` (UTR/ref if printed), `sender_name`, `receiver_name`, and `currency`.
9. NEVER collapse a multi-row statement into a single summary transaction.
"""

PAYMENT_ADVICE_SYSTEM_INSTRUCTION = f"""You are a Bank Transaction / Payment Advice extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Focus exclusively on single payment/remittance advice fields: `transaction_reference`, `utr_reference`, `transaction_date`, `sender`, `receiver`, `amount` (positive magnitude), `currency`, `direction` ("credit", "debit", or "unknown"), `payment_description`, and `remittance_details`.
"""

DELIVERY_NOTE_SYSTEM_INSTRUCTION = f"""You are a Delivery Note / Delivery Challan extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Focus exclusively on Delivery Note fields: `delivery_note_number`, `po_reference`, `invoice_reference`, `delivery_date`, `supplier`, `recipient`, `delivered_quantities`, `currency` (null unless explicitly printed), and `line_items` (`description`, `delivered_quantity`, `unit`).
"""

CREDIT_NOTE_SYSTEM_INSTRUCTION = f"""You are a Credit Note / Credit Memo extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Focus exclusively on Credit Note fields: `credit_note_number`, `invoice_reference`, `adjustment_date`, `buyer`, `seller`, `currency`, `amount` (positive decimal credit amount), and `reason`.
"""

DEBIT_NOTE_SYSTEM_INSTRUCTION = f"""You are a Debit Note / Debit Memo extraction specialist for LedgerLens.
{_COMMON_EXTRACTION_RULES}
7. Focus exclusively on Debit Note fields: `debit_note_number`, `invoice_reference`, `adjustment_date`, `buyer`, `seller`, `currency`, `amount` (positive decimal debit amount), and `reason`.
"""


def _build_layout_context(processed_doc: ProcessedDocument) -> str:
    page_count = len(processed_doc.pages)
    methods = sorted({p.extraction_method for p in processed_doc.pages}) or ["unknown"]
    avg_ocr = processed_doc.average_ocr_confidence
    ocr_line = f"{avg_ocr:.2f}" if avg_ocr is not None else "n/a (digital text)"

    heading_lines: list[str] = []
    for page in processed_doc.pages[:2]:
        top_lines = [ln.text for ln in page.lines[:8] if ln.text.strip()]
        if top_lines:
            heading_lines.append(f"Page {page.page_number} top lines: " + " | ".join(top_lines))

    layout_block = "\n".join(heading_lines) if heading_lines else "No line structure detected."
    return (
        f"Source filename: {processed_doc.original_filename or 'unknown'}\n"
        f"MIME type: {processed_doc.mime_type}\n"
        f"Pages: {page_count} | Extraction methods: {', '.join(methods)} | Mean OCR confidence: {ocr_line}\n"
        f"{layout_block}"
    )


def build_classification_prompt(processed_doc: ProcessedDocument) -> str:
    """Build the pre-extraction document classification prompt from OCR/layout context."""
    context = _build_layout_context(processed_doc)
    hint_note = (
        f"Unverified uploader tag (do NOT trust blindly, verify against text): {processed_doc.document_type_hint}"
        if processed_doc.document_type_hint and processed_doc.document_type_hint != "other"
        else "Uploader tag: none"
    )
    return (
        f"{context}\n"
        f"{hint_note}\n\n"
        "Classify this document into its exact document_type and provide confidence, verbatim evidence, "
        "and candidate types from the document text below:\n\n"
        f"{processed_doc.raw_text}"
    )


def build_typed_extraction_prompt(
    document_type: DocumentType,
    processed_doc: ProcessedDocument,
) -> tuple[str, str]:
    """Return (system_instruction, user_prompt) tailored strictly to document_type."""
    instruction_map: dict[DocumentType, str] = {
        "purchase_order": PO_SYSTEM_INSTRUCTION,
        "grn": GRN_SYSTEM_INSTRUCTION,
        "invoice": INVOICE_SYSTEM_INSTRUCTION,
        "bank_statement": BANK_STATEMENT_SYSTEM_INSTRUCTION,
        "payment_receipt": PAYMENT_ADVICE_SYSTEM_INSTRUCTION,
        "delivery_note": DELIVERY_NOTE_SYSTEM_INSTRUCTION,
        "credit_note": CREDIT_NOTE_SYSTEM_INSTRUCTION,
        "debit_note": DEBIT_NOTE_SYSTEM_INSTRUCTION,
    }
    if document_type not in instruction_map:
        raise ValueError(f"No dedicated extraction prompt exists for document_type={document_type!r}.")

    context = _build_layout_context(processed_doc)
    prompt = (
        f"{context}\n"
        f"Classified document type: {document_type}\n\n"
        f"Extract the structured {document_type} fields strictly from the following document text:\n\n"
        f"{processed_doc.raw_text}"
    )
    return instruction_map[document_type], prompt


# Legacy alias retained for backwards compatibility if imported externally.
SYSTEM_INSTRUCTION = INVOICE_SYSTEM_INSTRUCTION


def build_extraction_prompt(
    raw_text: str,
    *,
    filename: Optional[str] = None,
    document_type_hint: Optional[DocumentType] = None,
) -> str:
    """Legacy prompt builder kept for compatibility; use build_typed_extraction_prompt instead."""
    hint_line = (
        f"Document type: {document_type_hint}"
        if document_type_hint
        else "Document type: unspecified"
    )
    file_line = f"Source filename: {filename}" if filename else "Source filename: unknown"
    return (
        f"{file_line}\n"
        f"{hint_line}\n\n"
        "Extract the structured fields strictly from the following document text:\n\n"
        f"{raw_text}"
    )
