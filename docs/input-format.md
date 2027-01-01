# Normalized input format (v0.1)

Each invocation reconciles one entity over one common inclusive period. The operator must capture complete booked rows for each listed account, including fees, transfers and returns. Do not mix entities, time cutoffs, pending transactions or currencies. Keep original bank files privately and document mapping from source columns; this module does not verify completeness against originals.

## Statement JSON

UTF-8, object with exactly:
- entity: a stable non-secret identifier (ASCII letters/digits, dots, underscores, colon, hyphen, 1–100 chars).
- start and end: ISO dates YYYY-MM-DD.
- accounts: nonempty array of objects with id, currency (three uppercase letters), opening, closing. Account ID is stable and unique within this run. Opening and closing are decimal **strings**, with dot separator and at most two fractional places. Negative balances are allowed. Use a separate account ID per statement/currency.

Amounts are restricted to at most 15 integer digits and 2 decimals. No exponent, commas, grouping, NaN or rounding of imported amounts. This version supports two-decimal ledgers only; validate the currency's scale before use.

## Transactions CSV

UTF-8 (optional BOM), standard CSV quoting, exact header/order:

```csv
account_id,transaction_id,date,amount,category,counterparty_id,counterparty_name,transfer_id,balance,description
```

| Field | Rules |
|---|---|
| account_id | Must exist in JSON. |
| transaction_id | Stable source transaction identifier, unique per account; same ID on different accounts allowed. |
| date | Booking date in the covered period; chronological per account, preserving same-day source order. |
| amount | Signed nonzero decimal, receipt positive / payment negative. |
| category | Explicit accounting-review classification (see list below). |
| counterparty_id | Stable ID required for customer receipt/refund; optional otherwise. Do not use name alone. |
| counterparty_name | Optional display name. |
| transfer_id | Required only for internal_transfer. Same stable reference for both sides. |
| balance | Optional running balance **after** this movement; blank if absent. |
| description | Original description if available; keep sensitive data private. |

The CSV's source_row points to the physical starting line, including the header. True empty records are skipped without shifting source references. Quoted multiline descriptions preserve their physical starting line; whitespace-only or delimiter-only records are validated, not silently discarded. A bank reference reused by multiple booked movements (such as a payment and its fee) is a grouping value, not a posting identifier. Identifier syntax is the same as entity. Avoid whitespace changes to IDs. If a bank export lacks a unique reference, create a reproducible unique identifier tied to the source document and row; manually verify overlap before combining statements.

### Supported categories

Positive only: customer_receipt, loan_draw, capital_contribution, cash_deposit, pos_settlement.

Negative only: customer_refund, bank_fee, supplier_payment, payroll, tax, loan_repayment, loan_interest, dividend, cash_withdrawal.

Either direction: internal_transfer, other, unclassified. Use unclassified whenever classification is uncertain. other is an explicit human categorization, not an unknown escape hatch.

### Transfer and tax limitations

No amount-based automatic pairing. One transfer ID must have exactly two legs, on distinct accounts with same currency and equal opposite amounts. Cross-currency, split or net-of-fee pairs are flagged. A verified separately recorded fee is not a transfer leg. Cross-period or missing legs remain review items. The system does not prove the transfer reference independently.

Monthly summaries show gross bank movement, not tax turnover. All customer cash is grouped across accounts using counterparty ID and currency. Negative net customer cash is flagged; no illustrative positive/negative tax is produced for it. The optional rate is explicit; illustrative VAT = net cash × rate / (100 + rate), rounded to cents half-up by customer/currency, with the remaining gross less VAT. This assumes no outstanding opening balance, completed delivery adjustment or prior invoicing only for purposes of the example; actual advance invoices and declarations require separate evidence. No VAT rate or tax jurisdiction is assumed by the program.

CSV exports prefix formula-like text with an apostrophe to reduce formula injection risk; JSON retains source text. Reports never send network requests. Read reports locally.

## Generic CSV converter

Use `python -m dobinio.normalize` with the mapping/statement/CSV/output paths shown in the README. Input is CSV only (UTF-8 or UTF-8 BOM); the output is a new UTF-8 normalized CSV checked against the metadata. No bank-specific adapters are assumed.

- columns maps each normalized field to the exact original header. constants can provide account_id and/or category (only when not mapped from a header).
- Either map amount to a signed column **or** declare debit_column and credit_column. Split input requires exactly one positive nonzero side, the other blank or zero. Negative debit/credit is rejected.
- delimiter accepts comma, semicolon or tab; decimal_separator accepts dot or comma. Thousands separators are not accepted. date_format supports %Y-%m-%d, %d.%m.%Y, %d/%m/%Y, %m/%d/%Y; use the explicit correct format.
- category_map optionally maps exact original category strings to normalized ones. Unknown mapped values remain unclassified. If no category column/constant, every row is unclassified.
- Keep row order; the converter refuses invalid results rather than sorting, deleting or inventing rows. It preserves each source reference. Source row numbers in the report refer to the normalized CSV; keep the original file and mapping for lineage.
