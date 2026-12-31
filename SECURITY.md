# Security and privacy

DOBINIO runs offline, does not request credentials, and has no built-in integrations or telemetry. Only provide files to the tool in a private local workspace. Reports may contain sensitive input text; do not share them publicly.

Never commit real records, API keys, tokens, bank exports, account numbers or private customer names. The public examples are fictional. The input metadata and normalized CSV may still contain private company data, so store them outside the repository. Review your staged file list before any push.

The HTML report escapes input and loads no external resources. CSV output mitigates common formula injection patterns; open unfamiliar spreadsheets cautiously and use JSON when raw text is needed. A clean reconciliation is not evidence of complete, correct classification.

Report vulnerabilities through GitHub's private security reporting feature if enabled, or contact the maintainer privately without sending real financial information. Public issues may describe non-sensitive bugs using fabricated test data.
