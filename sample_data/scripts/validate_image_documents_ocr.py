"""Validate all 33 LL-SYNTH-002 image documents with LedgerLens RapidOCR and anti-hallucination checks."""

from __future__ import annotations

import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import time

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.document_processing import process_document  # noqa: E402
from app.services.extraction import validate_extraction_payload  # noqa: E402

SAMPLE_DIR = REPO_ROOT / "sample_data"
EXPECTED_DIR = SAMPLE_DIR / "expected_outputs"
IMG_ROOT = SAMPLE_DIR / "image_documents"
MANIFEST_PATH = IMG_ROOT / "image_manifest.csv"


def _digits_amount(val_str: str) -> str:
    d = Decimal(val_str).quantize(Decimal("0.01"))
    return f"{d:,.2f}"


def main() -> None:
    """Run image readability, SHA-256 manifest, RapidOCR, and extraction checks."""
    t0 = time.perf_counter()
    invoices_data = json.loads((EXPECTED_DIR / "invoices.json").read_text(encoding="utf-8"))
    payments_data = json.loads((EXPECTED_DIR / "payments.json").read_text(encoding="utf-8"))
    inv_by_num = {inv["invoice_number"]: inv for inv in invoices_data["invoices"]}
    tx_list = payments_data["bank_transactions"]

    with MANIFEST_PATH.open("r", encoding="utf-8", newline="") as fh:
        manifest = list(csv.DictReader(fh))

    assert len(manifest) == 33, f"Expected 33 manifest entries, got {len(manifest)}"

    inv_2616_sha = hashlib.sha256((IMG_ROOT / "invoices/INV-2616.png").read_bytes()).hexdigest()
    dup_2616_sha = hashlib.sha256((IMG_ROOT / "invoices/INV-2616-DUPLICATE.png").read_bytes()).hexdigest()
    assert inv_2616_sha == dup_2616_sha, "INV-2616 duplicate image must match SHA-256"

    ocr_summary: list[dict[str, object]] = []
    failures: list[str] = []

    for row in manifest:
        img_path = IMG_ROOT / row["image_filename"]
        assert img_path.is_file(), f"Missing image: {img_path}"
        raw_bytes = img_path.read_bytes()
        assert hashlib.sha256(raw_bytes).hexdigest() == row["sha256_checksum"]

        with Image.open(img_path) as im:
            im.verify()
        with Image.open(img_path) as im:
            w, h = im.size
            assert (w, h) == (1654, 2339), f"Unexpected size {im.size} for {img_path}"

        doc_type_hint = row["document_type"] if row["document_type"] != "credit_note_adjustment" else "other"
        processed = process_document(img_path, document_type_hint=doc_type_hint)
        assert processed.processing_status == "processed", f"Failed processing {img_path}: {processed.error_message}"
        text = processed.raw_text
        conf = processed.pages[0].ocr_confidence if processed.pages else None

        doc_id = row["document_id"]
        curr = row["currency"]
        expected_tokens = [curr]

        if row["document_type"] == "invoice":
            inv_num = row["related_invoice_id"]
            inv = inv_by_num[inv_num]
            expected_tokens.extend(
                [
                    inv_num,
                    inv["issue_date"],
                    inv["due_date"],
                    _digits_amount(inv["original_amount"]),
                ]
            )
            payload = {
                "document_type": "invoice",
                "records": [
                    {
                        "record_type": "invoice",
                        "record_number": inv["invoice_number"],
                        "buyer_name": inv["buyer_name"],
                        "seller_name": inv["seller_name"],
                        "issue_date": inv["issue_date"],
                        "due_date": inv["due_date"],
                        "currency": inv["currency"],
                        "total_amount": inv["original_amount"],
                        "line_items": inv["line_items"],
                        "field_evidence": [{"field": "record_number", "page": 1, "text": inv["invoice_number"]}],
                    }
                ],
                "bank_transactions": [],
                "warnings": [],
            }
            ext_res = validate_extraction_payload(payload, raw_text=text, source_file=img_path.name)
            unexpected_warnings = [w for w in ext_res.warnings if not w.startswith("Line item sum (")]
            if unexpected_warnings:
                failures.append(f"{row['image_filename']} extraction warnings: {unexpected_warnings}")

        elif row["document_type"] == "bank_statement":
            if "08_10" in row["image_filename"]:
                stmt_txs = [t for t in tx_list if t["source_file"].endswith("08_10.pdf")]
            elif "page1" in row["image_filename"]:
                stmt_txs = [t for t in tx_list if t["source_file"].endswith("11_12.pdf")][:5]
            elif "page2" in row["image_filename"]:
                stmt_txs = [t for t in tx_list if t["source_file"].endswith("11_12.pdf")][5:]
            else:
                stmt_txs = [t for t in tx_list if t["source_file"].endswith("07_12.pdf")]
            for stx in stmt_txs:
                expected_tokens.append(stx["external_reference"])
                expected_tokens.append(_digits_amount(stx["amount"]))

        elif row["document_type"] == "payment_receipt":
            expected_tokens.append(doc_id)
            expected_tokens.append(_digits_amount(row["amount"]))
            matching_tx = [t for t in tx_list if t["payment_id"] in row["source_dataset_record"]]
            if matching_tx:
                expected_tokens.append(matching_tx[0]["external_reference"])

        elif row["document_type"] == "credit_note_adjustment":
            expected_tokens.extend(["CN-2026-017", "INV-2617", "9,440.00", "12,000.00", "2,560.00"])

        missing_tokens = [tok for tok in expected_tokens if tok not in text]
        if missing_tokens:
            failures.append(f"{row['image_filename']} missing OCR tokens {missing_tokens}")

        ocr_summary.append(
            {
                "file": row["image_filename"],
                "type": row["document_type"],
                "chars": len(text),
                "ocr_conf": round(conf, 4) if conf is not None else None,
                "scanned": row["is_scanned_variant"],
                "ok": not missing_tokens,
            }
        )

    elapsed = round(time.perf_counter() - t0, 2)
    confs = [float(r["ocr_conf"]) for r in ocr_summary if r["ocr_conf"] is not None]
    min_conf = min(confs) if confs else None
    avg_conf = round(sum(confs) / len(confs), 4) if confs else None

    print(f"OCR_TOTAL_FILES={len(ocr_summary)} FAILURES={len(failures)} ELAPSED_SEC={elapsed}")
    print(f"MIN_OCR_CONF={min_conf} AVG_OCR_CONF={avg_conf}")
    for item in ocr_summary:
        print(
            f"  {item['file']:48s} | conf={item['ocr_conf']} | chars={item['chars']:4d} | scanned={item['scanned']} | ok={item['ok']}"
        )
    if failures:
        print("FAILURE DETAILS:")
        for f in failures:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
