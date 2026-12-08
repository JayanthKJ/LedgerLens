# LedgerLens - Data Preparation Plan

This guide explains how to prepare a small, consistent financial-document dataset that every team member can use for implementation, testing and the final demonstration. The goal is to avoid conflicting document values and make the data usable by OCR, extraction, matching, backend, frontend, reporting and QA work.

## 1. Data preparation objective

Prepare one fictional B2B transaction journey with source documents, a single source-of-truth register, expected extraction outputs and test cases.

The dataset must demonstrate:

1. A PO linked to an invoice.
2. A GRN supporting the delivery.
3. One payment with a clear invoice reference.
4. One payment with an unclear reference that requires human verification.
5. Outstanding balance before and after approval.
6. Source evidence for every important result.

Use fictional businesses and synthetic bank references only. Do not use real customer documents, bank statements, GSTINs, account numbers or personal details.

## 2. Dataset folder structure

Use this structure in the repository:

```text
sample_data/
+-- README.md
+-- source_documents/
|   +-- purchase_orders/
|   +-- grns/
|   +-- invoices/
|   +-- bank_statements/
|   +-- delivery_records/
+-- expected_outputs/
|   +-- source_truth.json
|   +-- expected_extraction.json
|   +-- expected_reconciliation.json
+-- templates/
    +-- document_manifest.csv
    +-- bank_transactions.csv
    +-- reconciliation_test_cases.csv
```

The starter pack includes the templates and initial expected values. Add the generated PDFs/images under `source_documents/`.

## 3. Single source of truth

Before creating any document, agree on the facts below. The source documents, CSV files, expected extraction JSON, mock frontend and backend fixtures must all use these values.

### 3.1 Fictional parties

| Role | Name | Notes |
|---|---|---|
| Buyer | ABC Manufacturing Pvt Ltd | Fictional buyer/customer |
| Seller | XYZ Components Pvt Ltd | Fictional seller/supplier |

Do not add real contact details, bank accounts, tax IDs or addresses. If a document needs an address, use a clearly fictional address such as `Demo Industrial Estate, Mysuru, Karnataka` and label the dataset as synthetic.

### 3.2 Focal transaction

| Document/record | Identifier | Date | Key facts |
|---|---|---|---|
| Purchase Order | PO-2026-041 | 2026-11-28 | Buyer ABC orders 100 Industrial Control Modules from XYZ at INR 1,000 each; total INR 100,000 |
| Goods Receipt Note | GRN-2026-088 | 2026-11-30 | 100 units received and accepted; references PO-2026-041 |
| Invoice | INV-1042 | 2026-12-01 | Seller XYZ invoices buyer ABC for 100 units; total payable INR 100,000; references PO-2026-041 |
| Bank payment 1 | UTR-DEMO-AX9-001 | 2026-12-03 | INR 30,000 incoming credit; reference includes `INV-1042 PART PAYMENT`; clear match |
| Bank payment 2 | UTR-DEMO-AX9-002 | 2026-12-05 | INR 20,000 incoming credit; reference `SETTLEMENT BATCH 7781`; payer name is ABC MFG but invoice reference is absent; candidate requires review |

Product/line item for PO, GRN and invoice:

- Description: `Industrial Control Module`
- Quantity: `100`
- Unit price: `INR 1,000.00`
- Line total: `INR 100,000.00`
- Currency: `INR`

For this demo, use the total payable amount as INR 100,000 in each source record. Do not introduce tax calculations or additional charges unless the entire source-of-truth register, extracted outputs and expected calculations are updated together.

### 3.3 Expected reconciliation result for INV-1042

Before the second payment is approved:

| Measure | Amount |
|---|---:|
| Invoice amount | INR 100,000 |
| Confirmed payment 1 | INR 30,000 |
| Pending payment 2 | INR 20,000 |
| Confirmed paid | INR 30,000 |
| Confirmed outstanding | INR 70,000 |
| Projected outstanding if pending payment is approved | INR 50,000 |

After approving payment 2:

| Measure | Amount |
|---|---:|
| Invoice amount | INR 100,000 |
| Confirmed payments | INR 50,000 |
| Pending payment | INR 0 |
| Confirmed outstanding | INR 50,000 |

After rejecting payment 2, confirmed outstanding remains INR 70,000.

Important: The unclear payment may be shown as a candidate for INV-1042, but it must remain `pending_review` until a person approves it. Its amount must not be counted as confirmed paid before approval.

## 4. Source documents to create

Prepare the following fictional files. PDF is preferred for business documents; the bank statement can be a simple table in PDF. At least one scanned/image-style document is useful for exercising OCR, but keep a clean digital-text version for predictable testing.

| File name | Document | Required content |
|---|---|---|
| `PO-2026-041.pdf` | Purchase order | PO number/date, buyer, seller, item, quantity, unit price, total and terms |
| `GRN-2026-088.pdf` | Goods receipt note | GRN number/date, PO reference, item, received quantity, accepted quantity and receiving party |
| `INV-1042.pdf` | Invoice | Invoice number/date, due date, PO reference, buyer, seller, line item and total payable |
| `BANK-STATEMENT-2026-12.pdf` | Bank statement | Account-holder name as fictional seller, statement period and both incoming payment rows with date, amount, reference and synthetic UTR |

Optional additional document:

| File name | Document | Use |
|---|---|---|
| `DELIVERY-DN-2026-088.pdf` | Delivery note | Additional source record linking the delivery to the PO/GRN/invoice |

The MVP does not need all optional documents to be processed if time is limited. The PO, invoice, GRN and bank statement are the priority set.

## 5. How to create consistent source documents

1. Start from `expected_outputs/source_truth.json` and the tables in this guide.
2. Use a single document template/style for each type so the values are easy to locate.
3. Use the exact IDs, names, dates, quantities and amounts in every related document.
4. Put references visibly on the documents: invoice should reference PO-2026-041; GRN should reference PO-2026-041.
5. The bank statement must contain both transactions as separate rows.
6. Include a page number or statement row location where possible.
7. Save files using the exact filenames listed above.
8. Add each file to `document_manifest.csv` with its document type and related business identifiers.
9. Do not write the expected extraction answer onto the source document as a hidden annotation or metadata field.
10. Mark the dataset itself as fictional/synthetic in a cover note or README where appropriate.

## 6. Digital and scanned document variants

For OCR testing, prepare two variants of one or two documents:

- **Digital PDF:** selectable text; useful for direct PDF text extraction.
- **Scanned-style PDF/image:** rasterised page; useful for OCR testing.

Both variants must contain exactly the same business facts. Give variants distinct filenames and mark them as alternate test inputs in the manifest. Do not upload both variants in the main end-to-end demo at the same time, or the same invoice/payment could be duplicated.

Suggested test variants:

- `INV-1042-digital.pdf`
- `INV-1042-scan.png`

The main demo should use only one variant of each logical document.

## 7. Expected outputs and ground truth

Keep expected extraction values separate from source documents. They are the test oracle used to check OCR/AI output; they must not be supplied to the extraction model as if they were source evidence.

For each document, record:

- expected document type;
- expected document number;
- party names;
- dates;
- currency and amount;
- line items where applicable;
- referenced related document IDs;
- source page/row for important fields;
- fields that are intentionally absent or ambiguous.

`expected_extraction.json` should describe the expected normalized output. `expected_reconciliation.json` should describe expected matches and balances before/after human review.

## 8. Bank transaction preparation rules

The statement should have two separate incoming credit rows:

| Field | Payment 1 | Payment 2 |
|---|---|---|
| Transaction ID | UTR-DEMO-AX9-001 | UTR-DEMO-AX9-002 |
| Date | 2026-12-03 | 2026-12-05 |
| Amount | INR 30,000 | INR 20,000 |
| Direction | Credit | Credit |
| Sender | ABC Manufacturing Pvt Ltd | ABC MFG |
| Receiver | XYZ Components Pvt Ltd | XYZ Components |
| Reference | INV-1042 PART PAYMENT | SETTLEMENT BATCH 7781 |
| Expected state | Confirmed exact-reference match | Candidate; human review required |

Do not add minus signs to credit amounts if the schema stores a positive amount plus a separate direction field. Make sure the statement perspective is clear: the statement is for the seller's account, so the incoming customer payments appear as credits.

## 9. Reconciliation and QA test cases

Prepare at least the following cases:

| Test ID | Scenario | Input variation | Expected result |
|---|---|---|---|
| TC-01 | Exact invoice reference | Payment 1 reference contains INV-1042 | Match confirmed by configured exact-reference rule; INR 30,000 counted |
| TC-02 | Unclear reference | Payment 2 has payer name but no invoice number | Candidate is pending review; INR 20,000 not counted as confirmed |
| TC-03 | Approve pending payment | Approve TC-02 match | Confirmed paid becomes INR 50,000; outstanding becomes INR 50,000 |
| TC-04 | Reject pending payment | Reject TC-02 match | Confirmed outstanding remains INR 70,000 |
| TC-05 | Duplicate document upload | Upload same statement/file twice | Duplicate warning/checksum prevents duplicate imported transactions |
| TC-06 | Duplicate transaction reference | Repeat UTR-DEMO-AX9-001 in a second import | Must not double-count the same bank transaction |
| TC-07 | Over-allocation | Attempt to allocate more than payment amount | Request is rejected; no balance changes |
| TC-08 | Invoice overpayment | Attempt confirmed allocations above invoice payable total | Request is rejected or flagged; no negative confirmed outstanding |
| TC-09 | Missing PO | Remove or omit PO source document | Invoice remains usable but PO relationship is absent/flagged; no invented link |
| TC-10 | Amount mismatch | Change invoice total in a test copy | Discrepancy is flagged; do not alter the main demo source document |
| TC-11 | OCR unreadable field | Blur/omit an optional field in a test copy | Field remains null/needs review; no invented value |
| TC-12 | Reconciliation rerun | Run matching twice on same dataset | No duplicate matches or payment allocations |

Use separate test copies/fixtures for altered documents. Never mutate the canonical main demo source files.

## 10. Responsibilities and shared usage

The member preparing the dataset should publish these items early:

1. `source_truth.json` - canonical facts.
2. Source documents - actual PDFs/images.
3. `document_manifest.csv` - filenames, types and identifiers.
4. `expected_extraction.json` - ground-truth extraction values.
5. `expected_reconciliation.json` - expected match statuses and balances.
6. `reconciliation_test_cases.csv` - scenarios and expected outcomes.

Every teammate uses them as follows:

- Document AI/reconciliation work: source documents + expected extraction + test cases.
- Backend/database work: source truth + manifest + expected reconciliation.
- Frontend work: same expected data mirrored in mock provider fixtures.
- Reporting/QA work: source documents + manifest + expected reconciliation + test cases.

The frontend mock data should be generated from the same canonical values, not independently retyped with different amounts or dates.

## 11. Dataset reset and versioning

- Assign a dataset ID, for example `LL-DEMO-001`.
- Keep the canonical files in Git because they are synthetic.
- Do not overwrite canonical inputs when testing an edge case; create a clearly named copy under a test-case folder.
- If a source value changes, update `source_truth.json`, source documents, expected outputs, manifest and mock data together in one reviewed change.
- Add a short `CHANGELOG.md` entry explaining the dataset revision.
- Provide a reset script or documented database reset procedure so the main scenario can be demonstrated repeatedly.

## 12. Final data readiness checklist

- [ ] Fictional buyer and seller names are consistent.
- [ ] PO, GRN and invoice reference each other correctly.
- [ ] Quantity, unit price and totals agree.
- [ ] Both bank rows are incoming credits from the seller's statement perspective.
- [ ] Payment 1 has a clear invoice reference.
- [ ] Payment 2 has an unclear reference and stays pending.
- [ ] Expected balances are written down and checked.
- [ ] Source documents are separate from expected-output JSON.
- [ ] Manifest lists every file and its logical role.
- [ ] Test cases cover approval, rejection, duplicates and over-allocation.
- [ ] All four members use the same dataset version.
