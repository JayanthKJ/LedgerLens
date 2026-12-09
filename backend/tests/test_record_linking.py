"""Tests for PO-invoice, PO-GRN, and invoice-delivery record linking."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

from app.services.extraction.schemas import LineItem, NormalizedFinancialRecord
from app.services.record_linking import ExistingTransactionLink, suggest_record_links


def _make_canonical_records():
    po = NormalizedFinancialRecord(
        record_id=uuid4(),
        record_type="purchase_order",
        record_number="PO-2026-041",
        buyer_name="ABC Manufacturing Pvt Ltd",
        seller_name="XYZ Components Pvt Ltd",
        issue_date=date(2026, 11, 28),
        currency="INR",
        total_amount=Decimal("100000.00"),
        line_items=[LineItem(description="Industrial Control Module", quantity=Decimal("100"))],
    )
    grn = NormalizedFinancialRecord(
        record_id=uuid4(),
        record_type="grn",
        record_number="GRN-2026-088",
        issue_date=date(2026, 11, 30),
        currency="INR",
        extraction_data={"purchase_order_reference": "PO-2026-041", "accepted_quantity": "100"},
    )
    inv = NormalizedFinancialRecord(
        record_id=uuid4(),
        record_type="invoice",
        record_number="INV-1042",
        buyer_name="ABC Manufacturing Pvt Ltd",
        seller_name="XYZ Components Pvt Ltd",
        issue_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        currency="INR",
        total_amount=Decimal("100000.00"),
        line_items=[LineItem(description="Industrial Control Module", quantity=Decimal("100"))],
        extraction_data={"purchase_order_reference": "PO-2026-041"},
    )
    dn = NormalizedFinancialRecord(
        record_id=uuid4(),
        record_type="delivery_note",
        record_number="DN-2026-088",
        buyer_name="ABC Manufacturing Pvt Ltd",
        issue_date=date(2026, 11, 30),
        extraction_data={
            "purchase_order_reference": "PO-2026-041",
            "invoice_reference": "INV-1042",
            "accepted_quantity": "100",
        },
    )
    return po, grn, inv, dn


def test_canonical_linking_uses_only_allowed_relationship_types() -> None:
    po, grn, inv, dn = _make_canonical_records()
    result = suggest_record_links([po, grn, inv, dn])

    rel_types = {link.relationship_type for link in result.links}
    assert rel_types == {"po_to_invoice", "po_to_grn", "invoice_to_delivery"}
    assert result.discrepancies == []
    assert all(link.status == "suggested" for link in result.links)
    assert result.links_created == 3


def test_missing_po_flags_discrepancy_without_inventing_link_tc09() -> None:
    _, grn, inv, _ = _make_canonical_records()
    result = suggest_record_links([grn, inv])

    assert result.links == []
    assert len(result.discrepancies) == 2
    assert all(d.discrepancy_type == "missing_document" for d in result.discrepancies)


def test_amount_mismatch_between_po_and_invoice_flags_discrepancy_tc10() -> None:
    po, _, inv, _ = _make_canonical_records()
    altered_inv = inv.model_copy(update={"total_amount": Decimal("120000.00")})

    result = suggest_record_links([po, altered_inv])

    assert len(result.links) == 1
    assert result.links[0].relationship_type == "po_to_invoice"
    assert result.links[0].status == "pending_review"
    assert any(d.discrepancy_type == "amount_mismatch" for d in result.discrepancies)


def test_linking_rerun_is_idempotent_and_preserves_confirmed_links() -> None:
    po, grn, inv, _ = _make_canonical_records()
    first = suggest_record_links([po, grn, inv])
    existing = [
        ExistingTransactionLink(
            id=uuid4(),
            source_record_id=first.links[0].source_record_id,
            target_record_id=first.links[0].target_record_id,
            relationship_type=first.links[0].relationship_type,
            status="confirmed",
        ),
        ExistingTransactionLink(
            id=uuid4(),
            source_record_id=first.links[1].source_record_id,
            target_record_id=first.links[1].target_record_id,
            relationship_type=first.links[1].relationship_type,
            status="suggested",
        ),
    ]

    second = suggest_record_links([po, grn, inv], existing_links=existing)
    assert second.links_created == 0
    assert second.links_updated == 1
    assert len(second.links) == 1
    assert second.links[0].existing_link_id == existing[1].id
