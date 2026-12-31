"""Explicit mapping of generic bank CSV exports to the normalized ledger.

No guesses about bank formats, entity, dates, customer identity or category.
"""
from __future__ import annotations
import argparse
import csv
from datetime import datetime
from decimal import Decimal
import io
import json
from pathlib import Path
import sys
import tempfile
from .core import FIELDS, money, ValidationError, load_statement, load_transactions

OPTIONAL = {"category":"unclassified", "counterparty_id":"", "counterparty_name":"",
            "transfer_id":"", "balance":"", "description":""}
REQUIRED = {"account_id", "transaction_id", "date", "amount"}


def normalize(source: Path, mapping: dict) -> str:
    """Return canonical CSV; preserve row order; fail closed on ambiguous fields."""
    if not isinstance(mapping, dict) or set(mapping) - {
        "columns", "constants", "delimiter", "decimal_separator", "date_format",
        "debit_column", "credit_column", "category_map"
    }:
        raise ValidationError("Unknown mapping option")
    columns, constants = mapping.get("columns", {}), mapping.get("constants", {})
    category_map = mapping.get("category_map", {})
    if not all(isinstance(x, dict) for x in (columns, constants, category_map)):
        raise ValidationError("columns, constants and category_map must be objects")
    for group in (columns, constants, category_map):
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in group.items()):
            raise ValidationError("Mapping keys and values must be strings")
    if (set(columns) | set(constants)) - set(FIELDS):
        raise ValidationError("Unknown normalized field")
    if set(columns) & set(constants):
        raise ValidationError("Fields cannot be both columns and constants")
    if set(constants) - {"account_id", "category"}:
        raise ValidationError("Only account_id and category may be constants")
    debit, credit = mapping.get("debit_column"), mapping.get("credit_column")
    split = debit is not None or credit is not None
    if split:
        if (not isinstance(debit, str) or not isinstance(credit, str) or debit == credit
                or "amount" in columns):
            raise ValidationError("Specify distinct debit/credit columns OR a signed amount column")
    expected = set(columns) | set(constants) | ({"amount"} if split else set())
    if not REQUIRED <= expected:
        raise ValidationError("Mapping must supply account_id, transaction_id, date and amount")
    delimiter = mapping.get("delimiter", ",")
    separator = mapping.get("decimal_separator", ".")
    fmt = mapping.get("date_format", "%Y-%m-%d")
    if delimiter not in (",", ";", "\t") or separator not in (".", ","):
        raise ValidationError("Unsupported delimiter or decimal separator")
    if fmt not in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y"):
        raise ValidationError("Use an explicitly supported date format")

    def parse_money(raw, label, blank=False):
        cleaned = raw.strip()
        if not cleaned and blank:
            return Decimal("0.00")
        if separator == ",":
            if "." in cleaned:
                raise ValidationError(f"{label}: thousands separators are not supported")
            cleaned = cleaned.replace(",", ".")
        return money(cleaned, label)

    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=delimiter, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)):
            raise ValidationError("Duplicate source headers")
        needed = set(columns.values()) | ({debit, credit} if split else set())
        if not needed <= set(headers):
            raise ValidationError("Missing mapped headers: " + ", ".join(sorted(needed - set(headers))))
        while True:
            line = reader.line_num + 1
            try:
                raw = next(reader)
            except StopIteration:
                break
            try:
                if None in raw or any(v is None for v in raw.values()):
                    raise ValidationError("Wrong column count")
                row = dict(OPTIONAL)
                row.update(constants)
                row.update({field: raw[header] for field, header in columns.items()})
                try:
                    row["date"] = datetime.strptime(row["date"].strip(), fmt).date().isoformat()
                except ValueError:
                    raise ValidationError("Date does not match declared format") from None
                if split:
                    outflow = parse_money(raw[debit], debit, blank=True)
                    inflow = parse_money(raw[credit], credit, blank=True)
                    if min(outflow, inflow) < 0 or (outflow and inflow) or not (outflow or inflow):
                        raise ValidationError("Exactly one nonnegative debit/credit value must be nonzero")
                    row["amount"] = format(inflow - outflow, "f")
                else:
                    row["amount"] = format(parse_money(row["amount"], "amount"), "f")
                if row["balance"].strip():
                    row["balance"] = format(parse_money(row["balance"], "balance"), "f")
                else:
                    row["balance"] = ""
                if category_map and "category" in columns:
                    row["category"] = category_map.get(row["category"], "unclassified")
                if not row["category"]:
                    row["category"] = "unclassified"
                writer.writerow(row)
            except ValidationError as exc:
                raise ValidationError(f"Source CSV line {line}: {exc}") from None
    return out.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert a deliberately mapped generic CSV to DOBINIO schema")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--mapping", required=True, type=Path)
    parser.add_argument("--statement", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New normalized CSV file")
    args = parser.parse_args(argv)
    try:
        with args.mapping.open(encoding="utf-8-sig") as stream:
            mapping = json.load(stream)
        result = normalize(args.input, mapping)
        with tempfile.TemporaryDirectory() as temp:
            candidate = Path(temp) / "normalized.csv"
            candidate.write_text(result, encoding="utf-8", newline="")
            rows = load_transactions(candidate, load_statement(args.statement))
        with args.output.open("x", encoding="utf-8", newline="") as stream:
            stream.write(result)
        print(f"Normalized {len(rows)} rows; review all categories and original references.")
        return 0
    except (ValidationError, OSError, ValueError, csv.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
