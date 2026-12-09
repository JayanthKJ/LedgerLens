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

    return {
        "po_pdf": po_pdf,
        "grn_pdf": grn_pdf,
        "inv_pdf": inv_pdf,
        "bank_pdf": bank_pdf,
        "scan_png": scan_png,
        "scanned_pdf": scanned_pdf,
    }


if __name__ == "__main__":
    paths = generate_canonical_fixtures()
    for name, path in paths.items():
        print(f"{name}: {path}")
