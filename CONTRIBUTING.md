# Contributing

Bug reports, documentation, schema improvements, and tested import adapters are welcome. Do not post actual bank statements, identities, credentials or tax records in issues, PRs, fixtures or screenshots. Use small synthetic examples.

1. Fork and create a feature branch.
2. Describe the problem and expected accounting controls.
3. Add tests for valid inputs, edge cases and failure behavior. Run `python -m unittest discover -s tests -v`.
4. Keep source data immutable; new output directories only. Use Decimal for money, preserve row identifiers, and never hide discrepancies.
5. Submit a pull request explaining changes, tests and known limitations. Changes to calculation/classification must clearly identify assumptions.

The initial project is small and early-stage. The maintainer reviews changes based on correctness, traceability, privacy and reproducibility. No fabricated usage metrics or production claims.
