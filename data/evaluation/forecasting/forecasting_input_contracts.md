# LedgerLens Phase 2.2 — Forecasting Input Contracts

**Modules:** [schemas.py](file:///d:/ledgerlens/backend/app/services/forecasting/schemas.py) and [canonical_inputs.py](file:///d:/ledgerlens/backend/app/services/forecasting/canonical_inputs.py)

Phase 2.2 finalizes the strict contract separation between **verified canonical point-in-time features** and **three independent prediction targets** (payment amount, payment timing, and default/write-off risk), while preserving all Phase 2.1 HighRadius timing baselines unchanged.

---

## 1. Input Contract: `VerifiedInvoiceAmountInput`

Captures the exact financial state of an invoice observable on or before `asOfDate`.

| Field | Type | Causal Semantics & Source Guarantee |
|---|---|---|
| `invoiceRecordId`, `businessId`, `customerId`, `currency` | `str` | Canonical identifiers scoped by business and currency. |
| `issueDate`, `dueDate`, `asOfDate` | `date` | Requires `issueDate <= asOfDate`. Invoices issued after `asOfDate` are excluded. |
| `invoiceStatusAtCutoff` | `InvoiceStatus` | Latest `InvoiceStatusHistory` event with `effective_at.date() <= asOfDate`. |
| `verifiedOriginalAmount` | `Decimal > 0.00` | Billed gross invoice total. **Hard guardrail:** rejects `datasetPartition == 'highradius_observed'`. |
| `verifiedCreditNoteAmountToDate`, `verifiedDebitNoteAmountToDate`, `verifiedFeeWaiverAmountToDate`, `verifiedFxRoundingAmountToDate`, `verifiedWriteOffAmountToDate`, `verifiedRecoveryAmountToDate` | `Decimal` | Verified adjustments with `effective_date <= asOfDate`. |
| `netCollectibleAmountToDate` | `Decimal` | Verified collectible total (`original + debits - credits - waivers - fx`). |
| `confirmedPaidToDate`, `confirmedOutstanding`, `pendingPaymentAmount`, `projectedOutstandingIfPendingApproved`, `overpaymentAmountToDate` | `Decimal` | Computed strictly from allocations where `payment.transaction_date <= asOfDate`. |
| `daysPastDueAtCutoff`, `invoiceAgeAtCutoff` | `int` | `max(0, asOfDate - dueDate)` and `(asOfDate - issueDate)`. |
| `isDisputedAtCutoff` | `bool` | `invoiceStatusAtCutoff == "disputed"`. |
| `customerPriorSettledInvoiceCount`, `customerPriorOpenInvoiceCount` | `int` | Other same-customer/seller/currency invoices strictly observable as of `asOfDate`. |
| `amountSource`, `origin`, `datasetPartition` | Literals | Provenance lock (`canonical_financial_record` or `synthetic_canonical_ledger`). |

---

## 2. Separated Target Contracts

### 2.1 `PaymentEventTarget` (Cash Collection Amount Target)
Built via `build_payment_event_targets(dataset, as_of_date, horizon_days)` for allocations with `as_of_date < transaction_date <= min(observation_cutoff, as_of_date + horizon_days)`:
- Captures `allocatedAmount`, `cumulativeConfirmedPaidAfterEvent`, `remainingOutstandingAfterEvent`, `matchStatus`, `allocationMethod`, `isFinalSettlement`, `isPostWriteoffRecovery`, and `isOverpayment`.
- Rejects `SYNTHETIC` contamination when evaluating observed portfolios unless explicitly enabled in synthetic lab mode.

### 2.2 `PaymentTimingTarget` (Timing / Survival Target)
Built via `build_payment_timing_targets(dataset, as_of_date, horizon_days)`:
- Captures `firstPaymentDateAfterCutoff`, `finalSettlementDateAfterCutoff`, `daysToFinalSettlementFromAsOf`, `paymentDelayFromDueDays`, `settledWithinHorizon`, and `isRightCensored`.
- When an invoice has not fully settled by `observation_cutoff` and `as_of_date + horizon_days > observation_cutoff`, `settledWithinHorizon` MUST remain `None` with `isRightCensored = True`.

### 2.3 `DefaultRiskTarget` (Write-Off / Dispute / Recovery Target)
Built via `build_default_risk_targets(dataset, as_of_date, horizon_days)`:
- Captures `isWrittenOffWithinHorizon`, `isDisputedWithinHorizon`, `writeOffDateAfterCutoff`, `netWrittenOffAmountAtHorizon`, `recoveredAfterWriteOffAmount`, and `isRightCensored`.
- Never assumes unpaid open invoices without sufficient follow-up are non-defaulted (`isWrittenOffWithinHorizon = None` when right-censored).

---

## 3. Causality & Anti-Leakage Guarantees

`build_separated_forecasting_bundle(dataset, as_of_date, horizon_days)` enforces:
1. Future payments, allocations, status updates, and adjustments occurring after `as_of_date` have **zero effect** on `VerifiedInvoiceAmountInput`.
2. Future invoices (`issue_date > as_of_date`) cannot enter either inputs or peer customer counts.
3. HighRadius `total_open_amount` rows raise `AmountForecastingRestrictedError` if passed to `VerifiedInvoiceAmountInput`.
4. Phase 2.1 timing predictors (`DelayedEntryCustomerClearanceBaseline`, etc.) remain untouched.
