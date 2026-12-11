# LedgerLens Sample Data — INR Edition

Dataset: `LL-SYNTH-002-INR`

This package contains synthetic financial source documents and QA reference data for LedgerLens.

## Currency
All invoice, bank transaction, receipt and allocation values are denominated in INR (`₹`). The original synthetic amounts were normalized using fixed dataset-only conversion assumptions. These are not live exchange rates.

## Important evidence rule
Source documents deliberately omit account-state labels. The system must infer the account position using invoice values, bank transaction dates, references and deterministic allocation rules.

`expected_outputs/` is ground truth for automated QA only. Do not pass it to OCR or Gemini extraction.

## Folders
- `source_documents/` — PDF source documents.
- `image_documents/` — Corresponding image versions and checksums.
- `expected_outputs/` — QA reference records and expected results.
- `scripts/` — Image generation and OCR validation scripts.
- `templates/` — Starter CSV templates.

## Regenerate image documents
Run from the repository root:
```bash
python sample_data/scripts/generate_image_documents.py
```

## PDF source files
PDFs in `source_documents/` are image-based versions of the corresponding source images so the OCR pipeline can process them.


## Additional procurement documents

- `image_documents/purchase_orders/` contains INR and USD purchase orders.
- `image_documents/delivery_challans/` contains matching INR and USD delivery challans.
- Matching PDF copies are in `source_documents/purchase_orders/` and `source_documents/delivery_challans/`.
- Bank statement images use the common account-holder display name `ABC`.
- The word “Synthetic” has been removed from the visible source document images. The underlying dataset remains fictional test data.


## Additional USD image examples

- Three USD invoices are included in `image_documents/invoices/` (INV-USD-2701 to INV-USD-2703).
- Three matching USD payment receipts are included in `image_documents/payment_receipts/`.
- A separate USD bank statement for account holder ABC is included in `image_documents/bank_statements/`.
- Original INR documents are retained; the image folders now contain both INR and USD examples.
