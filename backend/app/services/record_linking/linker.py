"""Record-linking candidate generation for PO, GRN, Invoice, and Delivery Note records."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Optional, Sequence
from uuid import UUID

from app.services.extraction.schemas import NormalizedFinancialRecord, parse_decimal_value

from .party_matching import parties_match
from .schemas import (
    ExistingTransactionLink,
    LinkingConfig,
    LinkingDiscrepancy,
    LinkingResult,
    LinkStatus,
    RecordLinkCandidate,
    RelationshipType,
)


def _norm_ref(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", "", value.strip().upper())


def _require_record_id(record: NormalizedFinancialRecord) -> UUID:
    if record.record_id is None:
        raise ValueError(
            f"Record {record.record_number or record.record_type} is missing record_id; "
            "persisted UUIDs are required for transaction_links."
        )
    return record.record_id


def _total_line_quantity(record: NormalizedFinancialRecord) -> Optional[Decimal]:
    qtys = [item.quantity for item in record.line_items if item.quantity is not None]
    if not qtys:
        return None
    return sum(qtys, Decimal("0"))


def _score_po_to_invoice(
    po: NormalizedFinancialRecord,
    invoice: NormalizedFinancialRecord,
    config: LinkingConfig,
) -> tuple[Decimal, list[str], bool]:
    score = Decimal("0.0000")
    reasons: list[str] = []
    has_conflict = False

    po_num = _norm_ref(po.record_number)
    inv_po_ref = _norm_ref(
        invoice.extraction_data.get("purchase_order_reference")
        or invoice.extraction_data.get("po_number")
    )

    if po_num and inv_po_ref:
        if po_num == inv_po_ref:
            score += Decimal("0.5500")
            reasons.append(f"Invoice references PO number {po.record_number}")
        else:
            # Explicit mismatching PO reference disqualifies this PO-invoice pairing.
            return Decimal("0.0000"), [], False

    buyer_ok, buyer_sim = parties_match(
        po.buyer_name, invoice.buyer_name, threshold=config.party_similarity_threshold
    )
    seller_ok, seller_sim = parties_match(
        po.seller_name, invoice.seller_name, threshold=config.party_similarity_threshold
    )
    if buyer_ok and seller_ok:
        score += Decimal("0.2500")
        reasons.append("Buyer and seller names agree")
    elif buyer_ok or seller_ok:
        score += Decimal("0.1200")
        reasons.append(
            f"One party matches (buyer similarity={buyer_sim:.0f}%, seller similarity={seller_sim:.0f}%)"
        )
    elif po.buyer_name and invoice.buyer_name and not inv_po_ref:
        return Decimal("0.0000"), [], False

    if po.currency and invoice.currency:
        if po.currency != invoice.currency:
            has_conflict = True
            reasons.append(f"Currency mismatch ({po.currency} vs {invoice.currency})")
        elif po.total_amount is not None and invoice.total_amount is not None:
            if po.total_amount == invoice.total_amount:
                score += Decimal("0.1500")
                reasons.append(f"Total amount matches ({invoice.currency} {invoice.total_amount})")
            else:
                has_conflict = True
                reasons.append(
                    f"Amount mismatch between PO ({po.total_amount}) and Invoice ({invoice.total_amount})"
                )

    if po.issue_date and invoice.issue_date:
        if po.issue_date <= invoice.issue_date:
            score += Decimal("0.0500")
            reasons.append("Invoice date is on or after PO issue date")
        else:
            has_conflict = True
            reasons.append("Invoice date precedes PO issue date")

    return min(score, Decimal("1.0000")).quantize(Decimal("0.0001")), reasons, has_conflict


def _score_po_to_grn(
    po: NormalizedFinancialRecord,
    grn: NormalizedFinancialRecord,
    config: LinkingConfig,
) -> tuple[Decimal, list[str], bool]:
    score = Decimal("0.0000")
    reasons: list[str] = []
    has_conflict = False

    po_num = _norm_ref(po.record_number)
    grn_po_ref = _norm_ref(
        grn.extraction_data.get("purchase_order_reference")
        or grn.extraction_data.get("po_number")
    )

    if po_num and grn_po_ref:
        if po_num == grn_po_ref:
            score += Decimal("0.6000")
            reasons.append(f"GRN references PO number {po.record_number}")
        else:
            return Decimal("0.0000"), [], False
    elif not grn_po_ref:
        # Without a PO reference on a GRN, require strong party/item evidence.
        if not (po.buyer_name and grn.buyer_name):
            return Decimal("0.0000"), [], False

    po_qty = _total_line_quantity(po)
    grn_qty = parse_decimal_value(grn.extraction_data.get("accepted_quantity")) or _total_line_quantity(grn)
    if po_qty is not None and grn_qty is not None:
        if po_qty == grn_qty:
            score += Decimal("0.2000")
            reasons.append(f"Accepted quantity ({grn_qty}) matches PO quantity")
        else:
            has_conflict = True
            reasons.append(f"Quantity mismatch between PO ({po_qty}) and GRN ({grn_qty})")

    if grn.buyer_name and po.buyer_name:
        ok, _ = parties_match(po.buyer_name, grn.buyer_name, threshold=config.party_similarity_threshold)
        if ok:
            score += Decimal("0.1000")
            reasons.append("Receiving buyer party agrees with PO")

    if po.issue_date and grn.issue_date:
        if po.issue_date <= grn.issue_date:
            score += Decimal("0.1000")
            reasons.append("GRN date is on or after PO issue date")
        else:
            has_conflict = True
            reasons.append("GRN date precedes PO issue date")

    return min(score, Decimal("1.0000")).quantize(Decimal("0.0001")), reasons, has_conflict


def _score_invoice_to_delivery(
    invoice: NormalizedFinancialRecord,
    delivery: NormalizedFinancialRecord,
    config: LinkingConfig,
) -> tuple[Decimal, list[str], bool]:
    score = Decimal("0.0000")
    reasons: list[str] = []
    has_conflict = False

    inv_num = _norm_ref(invoice.record_number)
    del_inv_ref = _norm_ref(delivery.extraction_data.get("invoice_reference"))
    inv_po_ref = _norm_ref(invoice.extraction_data.get("purchase_order_reference"))
    del_po_ref = _norm_ref(delivery.extraction_data.get("purchase_order_reference"))

    if inv_num and del_inv_ref:
        if inv_num == del_inv_ref:
            score += Decimal("0.5500")
            reasons.append(f"Delivery note references invoice {invoice.record_number}")
        else:
            return Decimal("0.0000"), [], False
    elif inv_po_ref and del_po_ref and inv_po_ref == del_po_ref:
        score += Decimal("0.4500")
        reasons.append(f"Invoice and delivery note share PO reference {invoice.extraction_data.get('purchase_order_reference')}")
    else:
        return Decimal("0.0000"), [], False

    buyer_ok, _ = parties_match(
        invoice.buyer_name, delivery.buyer_name, threshold=config.party_similarity_threshold
    )
    if buyer_ok:
        score += Decimal("0.2500")
        reasons.append("Buyer party matches between invoice and delivery note")

    inv_qty = _total_line_quantity(invoice)
    del_qty = parse_decimal_value(delivery.extraction_data.get("accepted_quantity")) or _total_line_quantity(delivery)
    if inv_qty is not None and del_qty is not None:
        if inv_qty == del_qty:
            score += Decimal("0.2000")
            reasons.append(f"Delivered quantity ({del_qty}) matches invoiced quantity")
        else:
            has_conflict = True
            reasons.append(f"Quantity mismatch between invoice ({inv_qty}) and delivery ({del_qty})")

    return min(score, Decimal("1.0000")).quantize(Decimal("0.0001")), reasons, has_conflict


def suggest_record_links(
    records: Sequence[NormalizedFinancialRecord],
    *,
    existing_links: Optional[Sequence[ExistingTransactionLink]] = None,
    config: Optional[LinkingConfig] = None,
) -> LinkingResult:
    """Suggest PO-to-invoice, PO-to-GRN, and invoice-to-delivery links with discrepancy checks.

    Only emits schema-approved relationship types (`po_to_invoice`, `po_to_grn`, `invoice_to_delivery`).
    Indirect GRN-to-invoice relationships are represented via the shared PO.
    """
    cfg = config or LinkingConfig()
    existing_map: dict[tuple[UUID, UUID, RelationshipType], ExistingTransactionLink] = {}
    for link in existing_links or ():
        existing_map[(link.source_record_id, link.target_record_id, link.relationship_type)] = link

    pos = [r for r in records if r.record_type == "purchase_order"]
    invoices = [r for r in records if r.record_type == "invoice"]
    grns = [r for r in records if r.record_type == "grn"]
    deliveries = [r for r in records if r.record_type == "delivery_note"]

    po_numbers = {_norm_ref(po.record_number): po for po in pos if po.record_number}

    candidates: list[RecordLinkCandidate] = []
    discrepancies: list[LinkingDiscrepancy] = []
    created = 0
    updated = 0

    def _emit(
        source: NormalizedFinancialRecord,
        target: NormalizedFinancialRecord,
        rel_type: RelationshipType,
        score: Decimal,
        reasons: list[str],
        has_conflict: bool,
    ) -> None:
        nonlocal created, updated
        src_id = _require_record_id(source)
        tgt_id = _require_record_id(target)

        if score < cfg.min_candidate_confidence:
            return

        existing = existing_map.get((src_id, tgt_id, rel_type))
        if existing and existing.status in {"confirmed", "rejected"}:
            return

        status: LinkStatus = (
            "suggested"
            if (score >= cfg.suggested_confidence_threshold and not has_conflict)
            else "pending_review"
        )
        candidates.append(
            RecordLinkCandidate(
                existing_link_id=existing.id if existing else None,
                source_record_id=src_id,
                target_record_id=tgt_id,
                relationship_type=rel_type,
                confidence_score=score,
                status=status,
                match_reasons=reasons,
            )
        )
        if existing:
            updated += 1
        else:
            created += 1

    # 1. PO -> Invoice
    linked_invoices: set[UUID] = set()
    for inv in invoices:
        inv_id = _require_record_id(inv)
        inv_po_ref = _norm_ref(
            inv.extraction_data.get("purchase_order_reference")
            or inv.extraction_data.get("po_number")
        )
        if inv_po_ref and inv_po_ref not in po_numbers:
            discrepancies.append(
                LinkingDiscrepancy(
                    related_record_id=inv_id,
                    discrepancy_type="missing_document",
                    description=(
                        f"Invoice {inv.record_number or inv_id} references PO "
                        f"'{inv.extraction_data.get('purchase_order_reference') or inv.extraction_data.get('po_number')}', "
                        "which is not present in the uploaded documents."
                    ),
                    severity="medium",
                )
            )

        for po in pos:
            score, reasons, has_conflict = _score_po_to_invoice(po, inv, cfg)
            if score >= cfg.min_candidate_confidence:
                _emit(po, inv, "po_to_invoice", score, reasons, has_conflict)
                linked_invoices.add(inv_id)
                if (
                    po.total_amount is not None
                    and inv.total_amount is not None
                    and po.currency == inv.currency
                    and po.total_amount != inv.total_amount
                ):
                    discrepancies.append(
                        LinkingDiscrepancy(
                            related_record_id=inv_id,
                            discrepancy_type="amount_mismatch",
                            description=(
                                f"Invoice {inv.record_number} total ({inv.currency} {inv.total_amount}) "
                                f"differs from PO {po.record_number} total ({po.currency} {po.total_amount})."
                            ),
                            severity="high",
                        )
                    )

        if inv_id not in linked_invoices and not inv_po_ref:
            discrepancies.append(
                LinkingDiscrepancy(
                    related_record_id=inv_id,
                    discrepancy_type="missing_document",
                    description=(
                        f"Invoice {inv.record_number or inv_id} has no matching Purchase Order link."
                    ),
                    severity="low",
                )
            )

    # 2. PO -> GRN
    for grn in grns:
        grn_id = _require_record_id(grn)
        grn_po_ref = _norm_ref(
            grn.extraction_data.get("purchase_order_reference")
            or grn.extraction_data.get("po_number")
        )
        if grn_po_ref and grn_po_ref not in po_numbers:
            discrepancies.append(
                LinkingDiscrepancy(
                    related_record_id=grn_id,
                    discrepancy_type="missing_document",
                    description=(
                        f"GRN {grn.record_number or grn_id} references PO "
                        f"'{grn.extraction_data.get('purchase_order_reference') or grn.extraction_data.get('po_number')}', "
                        "which is missing."
                    ),
                    severity="medium",
                )
            )

        for po in pos:
            score, reasons, has_conflict = _score_po_to_grn(po, grn, cfg)
            if score >= cfg.min_candidate_confidence:
                _emit(po, grn, "po_to_grn", score, reasons, has_conflict)
                if has_conflict:
                    discrepancies.append(
                        LinkingDiscrepancy(
                            related_record_id=grn_id,
                            discrepancy_type="amount_mismatch",
                            description=f"GRN {grn.record_number} quantity or date conflicts with PO {po.record_number}.",
                            severity="medium",
                        )
                    )

    # 3. Invoice -> Delivery Note
    for delivery in deliveries:
        for inv in invoices:
            score, reasons, has_conflict = _score_invoice_to_delivery(inv, delivery, cfg)
            if score >= cfg.min_candidate_confidence:
                _emit(inv, delivery, "invoice_to_delivery", score, reasons, has_conflict)

    return LinkingResult(
        links=candidates,
        discrepancies=discrepancies,
        links_created=created,
        links_updated=updated,
    )
