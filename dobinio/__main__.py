"""Command line entry point: python -m dobinio --help."""
from __future__ import annotations
import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path
import sys
from . import __version__
from .core import load_statement, load_transactions, reconcile, rate, ValidationError
from .report import render_html, spreadsheet_safe


def json_default(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    raise TypeError(type(value).__name__)


def write_csv(path, rows, fields):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: spreadsheet_safe(value) for key, value in row.items()
                             if key in fields})


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline normalized bank ledger reconciliation")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--statement", required=True, type=Path, help="Statement metadata JSON")
    parser.add_argument("--transactions", required=True, type=Path, help="Normalized CSV, not a raw bank export")
    parser.add_argument("--output", required=True, type=Path, help="New output directory; never overwrites")
    parser.add_argument("--illustrative-vat-rate", help="Optional percentage; not a tax determination")
    args = parser.parse_args(argv)
    try:
        stmt = load_statement(args.statement)
        rows = load_transactions(args.transactions, stmt)
        report = reconcile(stmt, rows, vat_rate=rate(args.illustrative_vat_rate))
        # Render before creating the output directory. Exclusive creation protects existing data.
        serialized = json.dumps(report, default=json_default, ensure_ascii=False, indent=2) + "\n"
        html = render_html(report)
        args.output.mkdir(parents=False, exist_ok=False)
        with (args.output / "report.json").open("x", encoding="utf-8") as stream:
            stream.write(serialized)
        with (args.output / "report.html").open("x", encoding="utf-8") as stream:
            stream.write(html)
        write_csv(args.output / "customers.csv", report["customers"],
                  ["currency", "counterparty_id", "receipts", "refunds", "net_cash", "count",
                   "illustrative_net_of_vat", "illustrative_vat"])
        write_csv(args.output / "transactions.csv", report["transactions"],
                  ["date", "account_id", "transaction_id", "currency", "amount", "category",
                   "counterparty_id", "counterparty_name", "transfer_id", "reported_balance",
                   "description", "source_row"])
        print(f'{report["status"]}: {report["transaction_count"]} movements, '
              f'{len(report["issues"])} review items. Output: {args.output}')
        return 0 if report["status"] == "reconciled" else 1
    except (ValidationError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
