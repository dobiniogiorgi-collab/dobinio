# DOBINIO Accounting System

**Offline, auditable bank reconciliation for accountants and small businesses.**  
ქართული დოკუმენტაცია: [ქართულად](docs/README.ka.md) · Current version: **0.1.1**

DOBINIO is an early-stage, open-source accounting toolkit. Its first independently runnable module checks normalized bank statements without connecting to banks, tax portals, AI services or accounting databases. It helps a human reviewer trace movements and spot reconciliation problems; it does not decide tax treatment or post journal entries.

[![Tests](https://github.com/dobiniogiorgi-collab/dobinio/actions/workflows/tests.yml/badge.svg)](https://github.com/dobiniogiorgi-collab/dobinio/actions/workflows/tests.yml)

## Quick start

Requires Python 3.10+; no third-party runtime dependencies. Clone or download this repository and run these commands from its root (on Windows, use `py -3` if `python` is unavailable).

```sh
python -m dobinio --statement examples/statement.json --transactions examples/transactions.csv --output demo-report --illustrative-vat-rate 18
python -m unittest discover -s tests -v
```

A successful run creates a **new** output folder:
- `report.html`: bilingual, self-contained print view (open in a browser; print to A4 landscape PDF).
- `report.json`: exact decimal strings, source rows, controls, all transactions and exceptions.
- `transactions.csv`: dated movement register.
- `customers.csv`: separately grouped receipts, refunds and net cash by customer and currency.

## What works

- Opening + booked credits − booked debits = closing, per account and currency; optional running-balance checks on individual rows.
- Explicit own-account transfer matching using transfer IDs, two distinct accounts and equal opposite amounts in the same currency. Unmatched transfers are flagged, not guessed. Fees remain separate.
- Customer cash receipts and returns grouped by stable counterparty ID, never by potentially ambiguous name. POS settlements and financing remain separate categories.
- Monthly and category **bank movements**, not revenue or profit. Gross movement includes internal transfers; the matched-transfer register identifies them separately for consolidation.
- Optional illustrative VAT extraction from net customer cash at a user-entered percentage; it is not a tax assessment or an advance invoice calculation.
- Validation rejects duplicate transaction IDs within an account, invalid numbers, unknown accounts, reversed chronological order and incompatible signs. Unclassified records and balance differences are retained for review.
- Local-only processing with no dependency on a paid service.

## Input contract

See [the normalized schema](docs/input-format.md). The sample data are entirely fictional. This version **does not directly import native BOG, TBC, ORIS, Balance, RS.ge XLSX/PDF exports**; normalize each bank statement first and verify the mapping against the original. Include one entity, one common period, and its separate account/currency openings and closings. Never infer a customer from a transfer between your own accounts.

### Map a generic bank CSV

For banks that export delimited text, a configurable converter accepts explicitly mapped columns, signed amounts or separate debit/credit columns, ISO or declared date format and decimal dot/comma. It does not guess the bank or the transaction category.

```sh
python -m dobinio.normalize --input examples/generic-bank.csv --mapping examples/generic-mapping.json --statement examples/generic-statement.json --output normalized-demo.csv
python -m dobinio --statement examples/generic-statement.json --transactions normalized-demo.csv --output mapped-report
```

See [mapping documentation](docs/input-format.md#generic-csv-converter). Review mapped columns with the originating bank export. Keep private input and output outside this repository.

### Worked example (fictional)

| Account | Opening | In | Out | Closing | Difference |
|---|---:|---:|---:|---:|---:|
| BANK-A | 100.00 | 1,180.00 | 1,002.00 | 278.00 | 0.00 |
| BANK-B | 50.00 | 1,177.00 | 395.00 | 832.00 | 0.00 |

A 1,000.00 internal transfer matches across the two ledgers, and a 2.00 fee is separate. Customers' net cash is 944.00 and 59.00. If both are taxable, already VAT-inclusive consideration at the illustrative 18% rate, the calculated VAT is 144.00 and 9.00. This is an arithmetic example, not a tax conclusion.

### Exit codes

- 0: all implemented controls passed; this does **not** certify the books or the tax classification.
- 1: report created but review required (unclassified amounts, unmatched transfers, negative customer net, or balance differences).
- 2: invalid input or I/O problem (including an existing output directory).

## Development and roadmap

Contribution instructions: [CONTRIBUTING.md](CONTRIBUTING.md). Security: [SECURITY.md](SECURITY.md). Changes: [CHANGELOG.md](CHANGELOG.md).

Next technical priorities: independently tested bank adapters with synthetic fixtures; configurable reviewed mappings; genuine XLSX formula exports; multi-period customer ledger and documented adjustment workflow; independently verified POS settlement and source-file fingerprints. No timeline or completed integrations is implied.

This is not an accounting system of record, automatic tax adviser or filing tool. Only use reconciled data after checking the underlying documents. Keep real ledgers and credentials outside this repository. Licensed under [MIT](LICENSE).
