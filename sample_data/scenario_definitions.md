# LedgerLens Synthetic Dataset — Scenario Coverage (INR)

**Dataset ID:** `LL-SYNTH-002-INR`  
**Evaluation as-of date:** `2026-12-10`  
**Scope:** 20 fictional B2B invoices, 19 incoming bank transactions, supporting advice documents, one duplicate invoice file and one account adjustment notice.

All monetary values are in INR. Source documents contain transaction evidence only; they do not label the resulting invoice or allocation state.

## Coverage represented by the source records

| Area | Records | Evidence available |
|---|---|---|
| Transactions before due date | INV-2601, INV-2602, INV-2603, INV-2613 | Invoice due dates and bank transaction dates |
| Transactions on due date | INV-2604, INV-2605, INV-2620 | Invoice due dates and bank transaction dates |
| Transactions after due date | INV-2606, INV-2607, INV-2614, INV-2616 | Invoice due dates and bank transaction dates |
| Multiple transaction events for one invoice | INV-2609, INV-2610, INV-2617 | Separate bank references, dates and amounts |
| Invoice with no matching transaction in the statement window | INV-2608 | Invoice amount and due date |
| Future-due invoices | INV-2618, INV-2619 | Invoice due dates |
| Customer with no earlier transaction history | CUST-40744 | Customer and invoice records |
| Variable transaction timing | CUST-40522 | Multiple historical invoice dates and transaction dates |
| Duplicate source file | INV-2616 and INV-2616-DUPLICATE | Identical file checksum |
| Ambiguous bank narration | PAY-SYNTH-019 | Sender alias and narration without an invoice reference |
| Bank transaction without a matching account record | PAY-SYNTH-014 | Sender, amount and narration |
| One transfer referencing multiple invoices | PAY-SYNTH-012 | Advice document with two invoice references and amounts |
| Transfer amount differs from invoice remainder | PAY-SYNTH-013 | Invoice amount, earlier transaction record and later transfer amount |

## QA separation

Expected allocation and account-state labels remain in `expected_outputs/` solely as test oracles. They are not printed on the source documents and must not be used as extraction input.
