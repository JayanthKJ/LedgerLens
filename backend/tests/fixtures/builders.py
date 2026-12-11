"""Synthetic PDF and image fixture builders matching sample_data/expected_outputs/source_truth.json."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import pypdfium2 as pdfium
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

FIXTURES_DIR = Path(__file__).resolve().parent


def _write_pdf_lines(output_path: Path, title: str, lines: list[str]) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(output_path), pagesize=A4)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, 790, title)
    c.setFont("Helvetica", 11)
    y = 755
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
    c.save()
    return output_path


def generate_canonical_fixtures(target_dir: Path = FIXTURES_DIR) -> dict[str, Path]:
    """Generate synthetic digital PDFs, scanned image, and scanned-only PDF in target_dir."""
    po_pdf = _write_pdf_lines(
        target_dir / "PO-2026-041.pdf",
        "PURCHASE ORDER (SYNTHETIC DEMO)",
        [
            "PO Number: PO-2026-041",
            "Issue Date: 2026-11-28",
            "Buyer: ABC Manufacturing Pvt Ltd",
            "Seller: XYZ Components Pvt Ltd",
            "Currency: INR",
            "Item: Industrial Control Module | Qty: 100 | Unit Price: INR 1000.00 | Total: INR 100000.00",
            "Total Amount: INR 100000.00",
        ],
    )

    grn_pdf = _write_pdf_lines(
        target_dir / "GRN-2026-088.pdf",
        "GOODS RECEIPT NOTE (SYNTHETIC DEMO)",
        [
            "GRN Number: GRN-2026-088",
            "Issue Date: 2026-11-30",
            "Purchase Order Reference: PO-2026-041",
            "Receiving Party: ABC Manufacturing Pvt Ltd",
            "Supplier: XYZ Components Pvt Ltd",
            "Item: Industrial Control Module",
            "Accepted Quantity: 100",
            "Currency: INR",
        ],
    )

    inv_pdf = _write_pdf_lines(
        target_dir / "INV-1042.pdf",
        "TAX INVOICE (SYNTHETIC DEMO)",
        [
            "Invoice No: INV-1042",
            "Issue Date: 2026-12-01",
            "Due Date: 2026-12-31",
            "Purchase Order Reference: PO-2026-041",
            "Seller: XYZ Components Pvt Ltd",
            "Buyer: ABC Manufacturing Pvt Ltd",
            "Currency: INR",
            "Item: Industrial Control Module | Qty: 100 | Unit Price: INR 1000.00 | Line Total: INR 100000.00",
            "Total Payable: INR 100000.00",
        ],
    )

    bank_pdf = _write_pdf_lines(
        target_dir / "BANK-STATEMENT-2026-12.pdf",
        "BANK STATEMENT (SYNTHETIC DEMO)",
        [
            "Account Holder: XYZ Components Pvt Ltd",
            "Statement Period: 2026-12-01 to 2026-12-31",
            "Currency: INR",
            "Row 1 | 2026-12-03 | UTR-DEMO-AX9-001 | Credit | INR 30000.00 | From: ABC Manufacturing Pvt Ltd | To: XYZ Components Pvt Ltd | Ref: INV-1042 PART PAYMENT",
            "Row 2 | 2026-12-05 | UTR-DEMO-AX9-002 | Credit | INR 20000.00 | From: ABC MFG | To: XYZ Components | Ref: SETTLEMENT BATCH 7781",
        ],
    )

    # Scanned PNG variant of INV-1042 for direct RapidOCR testing.
    scan_png = target_dir / "INV-1042-scan.png"
    img = Image.new("RGB", (1000, 420), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=20)
    png_lines = [
        "INVOICE NO: INV-1042",
        "DATE: 2026-12-01  DUE: 2026-12-31",
        "PO REF: PO-2026-041",
        "SELLER: XYZ Components Pvt Ltd",
        "BUYER: ABC Manufacturing Pvt Ltd",
        "ITEM: Industrial Control Module x 100",
        "TOTAL AMOUNT: INR 100000.00",
    ]
    y = 25
    for line in png_lines:
        draw.text((30, y), line, fill="black", font=font)
        y += 50
    img.save(scan_png)

    # Scanned-only PDF (rasterized image inside PDF with zero selectable text).
    scanned_pdf = target_dir / "INV-1042-scanned.pdf"
    c = canvas.Canvas(str(scanned_pdf), pagesize=A4)
    c.drawImage(str(scan_png), 40, 450, width=500, height=210)
    c.save()

    # Multi-row Bank Statement with bank metadata, opening/closing balance, debits & credits.
    bank_multi_pdf = _write_pdf_lines(
        target_dir / "BANK-STATEMENT-MULTI-001.pdf",
        "FIRST NATIONAL COMMERCIAL BANK - ACCOUNT STATEMENT",
        [
            "Bank Name: First National Commercial Bank",
            "Account Number: 0045123498765432",
            "Account Holder: XYZ Components Pvt Ltd",
            "Statement Period: 2026-12-01 to 2026-12-15",
            "Currency: INR",
            "Opening Balance: INR 150000.00",
            "Closing Balance: INR 192500.00",
            "Row 1 | 2026-12-03 | UTR-MULTI-101 | Credit | 30000.00 | Bal: 180000.00 | From: ABC Manufacturing Pvt Ltd | Ref: INV-1042 PART PAYMENT",
            "Row 2 | 2026-12-05 | UTR-MULTI-102 | Debit | 7500.00 | Bal: 172500.00 | To: Kaveri Logistics LLP | Ref: FREIGHT CHARGES",
            "Row 3 | 2026-12-08 | UTR-MULTI-103 | Credit | 20000.00 | Bal: 192500.00 | From: ABC MFG | Ref: SETTLEMENT BATCH 7781",
        ],
    )

    # Bank Payment Advice / Remittance Advice.
    payment_advice_pdf = _write_pdf_lines(
        target_dir / "PAYMENT-ADVICE-001.pdf",
        "ELECTRONIC PAYMENT ADVICE / REMITTANCE ADVICE",
        [
            "Transaction Reference: TXN-ADV-2026-509",
            "UTR Reference: UTR-ADV-2026-509",
            "Transaction Date: 2026-12-10",
            "Direction: Credit",
            "Sender: ABC Manufacturing Pvt Ltd",
            "Receiver: XYZ Components Pvt Ltd",
            "Currency: INR",
            "Amount: INR 50000.00",
            "Payment Description: NEFT Transfer towards INV-1042 balance settlement",
            "Remittance Details: Invoice INV-1042 final tranche INR 50000.00",
        ],
    )

    # Delivery Note / Challan.
    delivery_note_pdf = _write_pdf_lines(
        target_dir / "DELIVERY-NOTE-001.pdf",
        "DELIVERY NOTE / DISPATCH CHALLAN",
        [
            "Delivery Note Number: DN-2026-055",
            "PO Reference: PO-2026-041",
            "Invoice Reference: INV-1042",
            "Delivery Date: 2026-12-02",
            "Supplier: XYZ Components Pvt Ltd",
            "Recipient: ABC Manufacturing Pvt Ltd",
            "Item: Industrial Control Module | Delivered Quantity: 100 | Unit: pcs",
            "Total Delivered Quantity: 100",
        ],
    )

    # Unknown / Unsupported document (non-financial HR policy memo).
    unknown_pdf = _write_pdf_lines(
        target_dir / "UNKNOWN-HR-MEMO.pdf",
        "INTERNAL OFFICE MEMORANDUM",
        [
            "To: All Engineering Staff",
            "From: Human Resources Department",
            "Date: 2026-12-01",
            "Subject: Annual Holiday Schedule and Office Maintenance Notice",
            "Please note that the Mysuru facility will observe maintenance on Saturday.",
            "No commercial order, invoice, or payment information is contained herein.",
        ],
    )

    # Ambiguous document (conflicting PO and Invoice signals).
    ambiguous_pdf = _write_pdf_lines(
        target_dir / "AMBIGUOUS-PO-INV.pdf",
        "PURCHASE ORDER / PROFORMA TAX INVOICE DRAFT",
        [
            "Reference No: DOC-AMB-771",
            "PO Number / Invoice Number: AMB-771",
            "Date: 2026-12-04",
            "Party A: ABC Manufacturing Pvt Ltd",
            "Party B: XYZ Components Pvt Ltd",
            "Note: Draft combined order and proforma billing confirmation.",
        ],
    )

    # Poor-quality scanned document (low contrast / noisy PNG).
    poor_scan_png = target_dir / "INV-POOR-SCAN.png"
    poor_img = Image.new("RGB", (900, 320), (235, 235, 235))
    poor_draw = ImageDraw.Draw(poor_img)
    poor_font = ImageFont.load_default(size=18)
    poor_lines = [
        "INVOICE NO: INV-3099",
        "DATE: 2026-12-09",
        "BUYER: ABC Manufacturing",
        "TOTAL: [BLURRED]",
    ]
    py = 25
    for line in poor_lines:
        poor_draw.text((30, py), line, fill=(115, 115, 115), font=poor_font)
        py += 55
    poor_img.save(poor_scan_png)

    return {
        "po_pdf": po_pdf,
        "grn_pdf": grn_pdf,
        "inv_pdf": inv_pdf,
        "bank_pdf": bank_pdf,
        "scan_png": scan_png,
        "scanned_pdf": scanned_pdf,
        "bank_multi_pdf": bank_multi_pdf,
        "payment_advice_pdf": payment_advice_pdf,
        "delivery_note_pdf": delivery_note_pdf,
        "unknown_pdf": unknown_pdf,
        "ambiguous_pdf": ambiguous_pdf,
        "poor_scan_png": poor_scan_png,
    }


if __name__ == "__main__":
    paths = generate_canonical_fixtures()
    for name, path in paths.items():
        print(f"{name}: {path}")
