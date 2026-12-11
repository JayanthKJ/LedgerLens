# LedgerLens Synthetic Dataset Card — INR Edition

## Overview
- Dataset ID: `LL-SYNTH-002-INR`
- Purpose: Test document extraction, transaction linking, receivables calculations, discrepancy detection, evidence traceability and future forecasting.
- Currency: Indian Rupees only (`INR`, `₹`) across invoices, bank statements, receipts, allocations and manifests.
- Synthetic guarantee: All companies, customer identifiers, addresses, tax identifiers and bank references are fictional.

## Contents
- `source_documents/`: OCR-ready PDF source documents.
- `image_documents/`: Matching image versions, including scanned-style examples and an image manifest.
- `expected_outputs/`: Canonical QA reference data. This folder intentionally retains machine-readable expected states so tests can compare system output with known answers. Do not feed these files into OCR or extraction.
- `scripts/`: Image generation and OCR validation utilities.
- `templates/`: Starter CSVs for integration testing.

## Currency conversion
The original synthetic amounts were normalized using fixed dataset-only conversion assumptions, not live exchange rates. Relative transaction relationships and dates are preserved.

## Evidence design
Source invoices, bank statements and advice documents intentionally do not contain account-state labels. The application must infer the account position from invoice amounts, transaction records, dates, references and allocation rules.

The `expected_outputs/` folder is QA ground truth only. It contains expected machine states for automated tests and must remain separate from the OCR input.
