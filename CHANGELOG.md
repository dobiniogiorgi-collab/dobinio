# Changelog

## 0.1.1 — Source traceability and verification

- Correct physical source-line references across blank and multiline CSV records in reconciliation and conversion.
- Add synthetic regression coverage for LF/CRLF, malformed rows, multiline descriptions, and shared bank references with distinct postings.
- Add cross-platform GitHub Actions tests for Python 3.10 and 3.14; no credentials or customer data.

## 0.1.0 — Initial public development version

- Normalized CSV/JSON statement contract and validation.
- Exact decimal bank controls and optional row-balance checks.
- Explicit internal-transfer matching, customer receipt/refund grouping, monthly movement summaries.
- Optional illustrative VAT split, separate review flags.
- Configurable generic CSV mapping with explicit date, decimal separator, debit/credit and category conversions.
- Offline CLI, JSON, spreadsheet-safe CSV, printable bilingual HTML, synthetic sample data.
- Automated unit and command-line tests; documented limitations.
