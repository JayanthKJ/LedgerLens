"""Intent classification and retrieval routing for LedgerLens hybrid financial Q&A."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal, Optional

ChatIntent = Literal[
    "invoice_lookup",
    "overdue_invoice_query",
    "payment_history",
    "reconciliation_explanation",
    "customer_analysis",
    "forecast_query",
    "document_question",
    "general",
]

_INVOICE_NUM_RE = re.compile(r"\b(INV[-_]?\d+[A-Z0-9-]*)\b", re.IGNORECASE)
_DOC_NUM_RE = re.compile(r"\b((?:PO|GRN|DN)[-_]?\d+[A-Z0-9-]*)\b", re.IGNORECASE)
_HORIZON_RE = re.compile(r"\b(\d{1,3})\s*(?:day|days|d)\b", re.IGNORECASE)
_CUSTOMER_FOR_RE = re.compile(
    r"(?:customer|buyer|client|company)\s+([A-Za-z0-9&.,' -]{2,60}?)(?:\s+(?:is|considered|has|have|made|payment|delay|risk|history)|\?|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class IntentClassification:
    """Structured routing decision combining intent, entity extraction, and RAG/tool flags."""

    intent: ChatIntent
    response_type: str
    needs_rag: bool
    needs_structured_tools: bool
    needs_forecast: bool
    invoice_number: Optional[str] = None
    record_number: Optional[str] = None
    customer_name: Optional[str] = None
    horizon_days: int = 30


def _extract_last_context_entities(
    recent_messages: Optional[list[dict[str, str]]],
) -> tuple[Optional[str], Optional[str]]:
    last_invoice: Optional[str] = None
    last_customer: Optional[str] = None
    for msg in reversed(recent_messages or []):
        text = str(msg.get("content") or "")
        if last_invoice is None:
            inv_m = _INVOICE_NUM_RE.search(text)
            if inv_m:
                last_invoice = inv_m.group(1).upper()
        if last_customer is None:
            cust_m = _CUSTOMER_FOR_RE.search(text)
            if cust_m:
                last_customer = cust_m.group(1).strip(" ?.,")
        if last_invoice and last_customer:
            break
    return last_invoice, last_customer


def classify_intent(
    question: str,
    *,
    recent_messages: Optional[list[dict[str, str]]] = None,
) -> IntentClassification:
    """Classify financial question deterministically into intent, RAG vs SQL route, and parameters."""
    text = question.strip()
    lower = text.lower()

    inv_match = _INVOICE_NUM_RE.search(text)
    doc_match = _DOC_NUM_RE.search(text)
    ctx_inv, ctx_cust = _extract_last_context_entities(recent_messages)

    invoice_number = inv_match.group(1).upper() if inv_match else None
    if invoice_number is None and any(
        pron in lower for pron in ("this invoice", "that invoice", "the invoice")
    ):
        invoice_number = ctx_inv

    cust_match = _CUSTOMER_FOR_RE.search(text)
    customer_name = cust_match.group(1).strip(" ?.,") if cust_match else None
    if customer_name is None and any(
        pron in lower for pron in ("this customer", "that customer", "the customer", "they ")
    ):
        customer_name = ctx_cust

    horizon_match = _HORIZON_RE.search(text)
    horizon_days = int(horizon_match.group(1)) if horizon_match else 30

    # 1. Forecasting queries (expected collections, 7/30/60 days, timing prediction)
    if any(
        kw in lower
        for kw in (
            "expect to collect",
            "expected to be collected",
            "expected collection",
            "will we collect",
            "forecast",
            "predict",
            "next 7 days",
            "next 30 days",
            "next 60 days",
            "cash flow",
            "when will",
        )
    ):
        return IntentClassification(
            intent="forecast_query",
            response_type="forecast_summary",
            needs_rag=False,
            needs_structured_tools=True,
            needs_forecast=True,
            invoice_number=invoice_number,
            customer_name=customer_name,
            horizon_days=horizon_days,
        )

    # 2. Unstructured document / payment-terms / clause questions (RAG primary!)
    doc_terms_keywords = (
        "payment terms",
        "credit terms",
        "net 30",
        "net 15",
        "net 45",
        "net 60",
        "mentioned in",
        "clause",
        "contract",
        "wording",
        "notes in",
        "line item",
        "description in",
        "instructions in",
        "what does the document",
        "according to the pdf",
    )
    if any(kw in lower for kw in doc_terms_keywords) or (doc_match is not None and not any(kw in lower for kw in ("overdue", "reconcil", "outstanding", "paid"))):
        return IntentClassification(
            intent="document_question",
            response_type="document_answer",
            needs_rag=True,
            needs_structured_tools=bool(invoice_number),
            needs_forecast=False,
            invoice_number=invoice_number,
            record_number=doc_match.group(1).upper() if doc_match else None,
            customer_name=customer_name,
        )

    # 3. Reconciliation explanations ("Why was INV-1042 not reconciled?", "unmatched", "discrepancy")
    if any(
        kw in lower
        for kw in (
            "reconcil",
            "unreconcil",
            "unmatched",
            "discrepanc",
            "mismatch",
            "pending match",
            "pending review",
            "why was",
            "not matched",
        )
    ):
        return IntentClassification(
            intent="reconciliation_explanation",
            response_type="reconciliation_explanation",
            needs_rag=True,
            needs_structured_tools=True,
            needs_forecast=False,
            invoice_number=invoice_number,
            customer_name=customer_name,
        )

    # 4. Overdue / immediate follow-up invoices
    if any(
        kw in lower
        for kw in (
            "overdue",
            "past due",
            "follow-up",
            "follow up",
            "urgent",
            "unpaid invoice",
        )
    ):
        # Hybrid RAG when asking "why" an overdue invoice is unpaid/overdue
        asks_why = "why" in lower and invoice_number is not None
        return IntentClassification(
            intent="overdue_invoice_query",
            response_type="invoice_list",
            needs_rag=asks_why,
            needs_structured_tools=True,
            needs_forecast=False,
            invoice_number=invoice_number,
            customer_name=customer_name,
        )

    # 5. Customer risk, payment delays, customer analysis
    if any(
        kw in lower
        for kw in (
            "longest payment delay",
            "payment delay",
            "delay",
            "payment risk",
            "high risk",
            "risk",
            "customer behaviour",
            "customer behavior",
            "which customer",
        )
    ):
        return IntentClassification(
            intent="customer_analysis",
            response_type="customer_analysis",
            needs_rag=False,
            needs_structured_tools=True,
            needs_forecast="risk" in lower or "delay" in lower,
            invoice_number=invoice_number,
            customer_name=customer_name,
        )

    # 6. Payment history / partial payments
    if any(
        kw in lower
        for kw in (
            "partial payment",
            "partial",
            "payment history",
            "payments made",
            "paid",
            "receipt",
            "transaction",
            "allocation",
        )
    ):
        return IntentClassification(
            intent="payment_history",
            response_type="payment_history",
            needs_rag=False,
            needs_structured_tools=True,
            needs_forecast=False,
            invoice_number=invoice_number,
            customer_name=customer_name,
        )

    # 7. Exact invoice / receivables lookup
    if invoice_number is not None or any(
        kw in lower
        for kw in (
            "outstanding",
            "balance",
            "receivables",
            "summarize",
            "summary",
            "invoice",
            "how much",
        )
    ):
        resp_type = (
            "portfolio_summary"
            if any(kw in lower for kw in ("receivables", "summarize", "summary"))
            else "invoice_detail"
        )
        return IntentClassification(
            intent="invoice_lookup",
            response_type=resp_type,
            needs_rag=False,
            needs_structured_tools=True,
            needs_forecast=False,
            invoice_number=invoice_number,
            customer_name=customer_name,
        )

    # 8. General / ambiguous financial question
    return IntentClassification(
        intent="general",
        response_type="general_answer",
        needs_rag=True,
        needs_structured_tools=True,
        needs_forecast=False,
        invoice_number=invoice_number,
        customer_name=customer_name,
    )
