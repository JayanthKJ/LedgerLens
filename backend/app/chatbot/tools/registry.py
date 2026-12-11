"""Validated read-only tool dispatcher enforcing Pydantic schemas and tenant scope."""

from __future__ import annotations

from datetime import date
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.chatbot.schemas import SourceItem
from app.chatbot.tools import (
    customer_tools,
    forecasting_tools,
    invoice_tools,
    payment_tools,
    reconciliation_tools,
)
from app.core.exceptions import ValidationAppError


class _GetInvoiceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_id: Optional[UUID] = None
    invoice_number: Optional[str] = None
    as_of: Optional[date] = None


class _ListOverdueArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: Optional[date] = None
    limit: int = Field(default=20, ge=1, le=50)


class _GetPaymentHistoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_id: Optional[UUID] = None
    invoice_number: Optional[str] = None
    customer_name: Optional[str] = None


class _GetReconciliationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_id: Optional[UUID] = None
    invoice_number: Optional[str] = None


class _GetCustomerSummaryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: Optional[UUID] = None
    customer_name: Optional[str] = None
    period_days: Optional[int] = Field(default=None, ge=1, le=3650)
    as_of: Optional[date] = None


class _ListCustomerDelaysArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: Optional[date] = None
    limit: int = Field(default=10, ge=1, le=50)


class _PortfolioSummaryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    as_of: Optional[date] = None


class _ForecastArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    horizon_days: int = Field(default=30, ge=1, le=365)
    as_of: Optional[date] = None


class _UnmatchedPaymentsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=20, ge=1, le=50)


class _DiscrepanciesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=20, ge=1, le=50)


class ToolRegistry:
    """Allow-listed read-only financial tools callable by router or Gemini tool calling."""

    APPROVED_TOOLS: dict[str, type[BaseModel]] = {
        "get_invoice": _GetInvoiceArgs,
        "list_overdue_invoices": _ListOverdueArgs,
        "get_payment_history": _GetPaymentHistoryArgs,
        "get_reconciliation_result": _GetReconciliationArgs,
        "get_customer_payment_summary": _GetCustomerSummaryArgs,
        "list_customer_payment_delays": _ListCustomerDelaysArgs,
        "get_portfolio_receivables_summary": _PortfolioSummaryArgs,
        "get_collection_forecast": _ForecastArgs,
        "list_unmatched_payments": _UnmatchedPaymentsArgs,
        "list_open_discrepancies": _DiscrepanciesArgs,
    }


def execute_approved_tool(
    db: Session,
    *,
    tool_name: str,
    raw_args: Optional[dict[str, Any]],
    organization_id: UUID,
    allow_unscoped: bool = False,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Validate tool name and arguments strictly and execute inside organization scope."""
    schema_cls = ToolRegistry.APPROVED_TOOLS.get(tool_name)
    if schema_cls is None:
        raise ValidationAppError(f"Tool '{tool_name}' is not an approved read-only tool.")

    try:
        validated = schema_cls.model_validate(raw_args or {})
    except ValidationError as exc:
        raise ValidationAppError(f"Invalid arguments for tool '{tool_name}': {exc}") from exc

    if tool_name == "get_invoice":
        assert isinstance(validated, _GetInvoiceArgs)
        return invoice_tools.get_invoice(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            invoice_id=validated.invoice_id,
            invoice_number=validated.invoice_number,
            as_of=validated.as_of,
        )
    if tool_name == "list_overdue_invoices":
        assert isinstance(validated, _ListOverdueArgs)
        return invoice_tools.list_overdue_invoices(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            as_of=validated.as_of,
            limit=validated.limit,
        )
    if tool_name == "get_portfolio_receivables_summary":
        assert isinstance(validated, _PortfolioSummaryArgs)
        return invoice_tools.get_portfolio_receivables_summary(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            currency=validated.currency,
            as_of=validated.as_of,
        )
    if tool_name == "get_payment_history":
        assert isinstance(validated, _GetPaymentHistoryArgs)
        return payment_tools.get_payment_history(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            invoice_id=validated.invoice_id,
            invoice_number=validated.invoice_number,
            customer_name=validated.customer_name,
        )
    if tool_name == "list_unmatched_payments":
        assert isinstance(validated, _UnmatchedPaymentsArgs)
        return payment_tools.list_unmatched_payments(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            limit=validated.limit,
        )
    if tool_name == "get_reconciliation_result":
        assert isinstance(validated, _GetReconciliationArgs)
        return reconciliation_tools.get_reconciliation_result(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            invoice_id=validated.invoice_id,
            invoice_number=validated.invoice_number,
        )
    if tool_name == "list_open_discrepancies":
        assert isinstance(validated, _DiscrepanciesArgs)
        return reconciliation_tools.list_open_discrepancies(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            limit=validated.limit,
        )
    if tool_name == "get_customer_payment_summary":
        assert isinstance(validated, _GetCustomerSummaryArgs)
        return customer_tools.get_customer_payment_summary(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            customer_id=validated.customer_id,
            customer_name=validated.customer_name,
            period_days=validated.period_days,
            as_of=validated.as_of,
        )
    if tool_name == "list_customer_payment_delays":
        assert isinstance(validated, _ListCustomerDelaysArgs)
        return customer_tools.list_customer_payment_delays(
            db,
            organization_id=organization_id,
            allow_unscoped=allow_unscoped,
            as_of=validated.as_of,
            limit=validated.limit,
        )
    if tool_name == "get_collection_forecast":
        assert isinstance(validated, _ForecastArgs)
        return forecasting_tools.get_collection_forecast(
            db,
            organization_id=organization_id,
            horizon_days=validated.horizon_days,
            as_of=validated.as_of,
        )

    raise ValidationAppError(f"Tool '{tool_name}' is not implemented.")


def get_gemini_tool_declarations() -> list[Any]:
    """Build google-genai FunctionDeclaration definitions for optional verified read-only tool calling."""
    try:
        from google.genai import types
    except ImportError:
        return []

    decls = [
        types.FunctionDeclaration(
            name="get_invoice",
            description="Look up structured amounts, dates, due dates, and confirmed/pending balances for an invoice.",
            parameters_json_schema=_GetInvoiceArgs.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="list_overdue_invoices",
            description="List currently overdue invoices with confirmed outstanding balances.",
            parameters_json_schema=_ListOverdueArgs.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="get_payment_history",
            description="Retrieve confirmed, pending, and rejected payment allocations for an invoice or customer.",
            parameters_json_schema=_GetPaymentHistoryArgs.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="get_reconciliation_result",
            description="Explain why an invoice is or is not reconciled, including matches, links, and discrepancies.",
            parameters_json_schema=_GetReconciliationArgs.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="get_customer_payment_summary",
            description="Summarize customer payment behaviour, delays, partial payments, and risk indicators.",
            parameters_json_schema=_GetCustomerSummaryArgs.model_json_schema(),
        ),
        types.FunctionDeclaration(
            name="get_collection_forecast",
            description="Fetch Phase 2 collection forecast for a 7, 30, or 60 day horizon.",
            parameters_json_schema=_ForecastArgs.model_json_schema(),
        ),
    ]
    return [types.Tool(function_declarations=decls)]
