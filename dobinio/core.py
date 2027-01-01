"""Normalized bank ledger validation and reconciliation (no I/O or network)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
import csv
import re
from pathlib import Path
import json

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
# Restrict magnitude to keep all supported arithmetic exact under the default context.
MONEY = re.compile(r"[+-]?[0-9]{1,15}(?:\.[0-9]{1,2})?\Z")
ID = re.compile(r"[A-Za-z0-9_.:-]{1,100}\Z")
CURRENCY = re.compile(r"[A-Z]{3}\Z")
FIELDS = (
    "account_id", "transaction_id", "date", "amount", "category",
    "counterparty_id", "counterparty_name", "transfer_id", "balance", "description"
)
CATEGORIES = frozenset({
    "customer_receipt", "customer_refund", "internal_transfer",
    "bank_fee", "supplier_payment", "payroll", "tax", "loan_draw",
    "loan_repayment", "loan_interest", "capital_contribution", "dividend",
    "cash_deposit", "cash_withdrawal", "pos_settlement", "other", "unclassified"
})
POSITIVE = {"customer_receipt", "loan_draw", "capital_contribution", "cash_deposit", "pos_settlement"}
NEGATIVE = {"customer_refund", "bank_fee", "supplier_payment", "payroll", "tax",
            "loan_repayment", "loan_interest", "dividend", "cash_withdrawal"}


class ValidationError(ValueError):
    """Malformed or ambiguous source: stop instead of silently correcting it."""


def identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValidationError(f"Invalid {field}: expected 1-100 ASCII identifier characters")
    return value


def money(value: str, field: str) -> Decimal:
    if not isinstance(value, str) or not MONEY.fullmatch(value):
        raise ValidationError(f"{field}: use a decimal string with up to two fractional digits")
    return Decimal(value).quantize(CENT)


def iso_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if value != parsed.isoformat():
            raise ValueError
        return parsed
    except (TypeError, ValueError):
        raise ValidationError("Dates must use YYYY-MM-DD") from None


def rate(value: str | None) -> Decimal | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4})?", value):
        raise ValidationError("VAT rate must be a percentage, e.g. 18")
    result = Decimal(value)
    if not ZERO <= result <= Decimal("100"):
        raise ValidationError("VAT rate must be between 0 and 100")
    return result


@dataclass(frozen=True)
class Account:
    id: str
    currency: str
    opening: Decimal
    closing: Decimal


@dataclass(frozen=True)
class Statement:
    entity: str
    start: date
    end: date
    accounts: dict[str, Account]


@dataclass(frozen=True)
class Transaction:
    account_id: str
    id: str
    date: date
    amount: Decimal
    category: str
    counterparty_id: str
    counterparty_name: str
    transfer_id: str
    balance: Decimal | None
    description: str
    source_row: int


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def load_statement(path: Path) -> Statement:
    try:
        with path.open(encoding="utf-8-sig") as source:
            data = json.load(source, object_pairs_hook=_unique_object)
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise ValidationError(f"Invalid statement JSON: {exc}") from None
    try:
        if not isinstance(data, dict) or set(data) != {"entity", "start", "end", "accounts"}:
            raise ValidationError("Statement JSON must contain entity, start, end, accounts")
        entity = identifier(data["entity"], "entity")
        start, end = iso_date(data["start"]), iso_date(data["end"])
        if end < start:
            raise ValidationError("Statement end precedes start")
        if not isinstance(data["accounts"], list) or not data["accounts"]:
            raise ValidationError("At least one statement account is required")
        accounts = {}
        for raw in data["accounts"]:
            if not isinstance(raw, dict) or set(raw) != {"id", "currency", "opening", "closing"}:
                raise ValidationError("Each account requires id, currency, opening, closing")
            account_id = identifier(raw["id"], "account id")
            currency = raw["currency"]
            if not isinstance(currency, str) or not CURRENCY.fullmatch(currency):
                raise ValidationError("Currency must use three uppercase letters")
            if account_id in accounts:
                raise ValidationError(f"Duplicate account ID: {account_id}")
            accounts[account_id] = Account(account_id, currency, money(raw["opening"], "opening"),
                                           money(raw["closing"], "closing"))
        return Statement(entity, start, end, accounts)
    except (KeyError, TypeError) as exc:
        raise ValidationError(f"Invalid statement structure: {exc}") from None


def iter_csv_records(reader):
    """Yield the physical starting line and fields of each nonempty CSV record.

    csv.reader counts physical lines, including multiline quoted fields. Skip an
    empty record only after reading it, so later source positions stay exact.
    Delimiter-only and whitespace-only records must still reach validation.
    The caller consumes and validates the header first.
    """
    while True:
        first_line = reader.line_num + 1
        try:
            fields = next(reader)
        except StopIteration:
            return
        if fields:
            yield first_line, fields


def load_transactions(path: Path, statement: Statement) -> list[Transaction]:
    """Read booked signed amounts in source order; keep source line numbers."""
    transactions = []
    seen = set()
    last_dates = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, strict=True)
            headers = next(reader, [])
            if tuple(headers) != FIELDS:
                raise ValidationError("CSV header must match the documented normalized schema")
            for rownum, fields in iter_csv_records(reader):
                try:
                    if len(fields) != len(headers):
                        raise ValidationError("Wrong number of columns")
                    row = dict(zip(headers, fields))
                    account = identifier(row["account_id"], "account_id")
                    if account not in statement.accounts:
                        raise ValidationError(f"Unknown account: {account}")
                    txid = identifier(row["transaction_id"], "transaction_id")
                    if (account, txid) in seen:
                        raise ValidationError("Duplicate account / transaction ID")
                    when = iso_date(row["date"])
                    if not statement.start <= when <= statement.end:
                        raise ValidationError("Transaction outside statement period")
                    if account in last_dates and when < last_dates[account]:
                        raise ValidationError("Transactions must be chronological per account")
                    amount = money(row["amount"], "amount")
                    if amount == ZERO:
                        raise ValidationError("Zero amount is not a booked movement")
                    category = row["category"]
                    if category not in CATEGORIES:
                        raise ValidationError("Unknown category; use unclassified to retain uncertainty")
                    if (category in POSITIVE and amount < ZERO) or (category in NEGATIVE and amount > ZERO):
                        raise ValidationError("Amount sign conflicts with category")
                    cp = row["counterparty_id"]
                    if category in {"customer_receipt", "customer_refund"} or cp:
                        identifier(cp, "counterparty_id")
                    transfer = row["transfer_id"]
                    if category == "internal_transfer":
                        identifier(transfer, "transfer_id")
                    elif transfer:
                        raise ValidationError("Only internal_transfer may carry a transfer_id")
                    balance = money(row["balance"], "balance") if row["balance"] else None
                    transactions.append(Transaction(account, txid, when, amount, category,
                                                    cp, row["counterparty_name"], transfer,
                                                    balance, row["description"], rownum))
                    seen.add((account, txid))
                    last_dates[account] = when
                except ValidationError as exc:
                    raise ValidationError(f"CSV line {rownum}: {exc}") from None
    except (csv.Error, UnicodeError) as exc:
        raise ValidationError(f"CSV parsing error: {exc}") from None
    return transactions


def reconcile(statement: Statement, transactions: list[Transaction],
              *, vat_rate: Decimal | None = None) -> dict:
    """Reconcile explicitly classified records; never infer accounting/tax identity."""
    if vat_rate is not None and (not isinstance(vat_rate, Decimal)
                                 or not vat_rate.is_finite()
                                 or not ZERO <= vat_rate <= Decimal("100")):
        raise ValidationError("VAT rate must be between 0 and 100")
    issues = []
    by_account = defaultdict(list)
    transfers = defaultdict(list)
    monthly = defaultdict(lambda: {"inflow": ZERO, "outflow": ZERO, "count": 0})
    customers = defaultdict(lambda: {"receipts": ZERO, "refunds": ZERO, "count": 0})
    category_totals = defaultdict(lambda: {"inflow": ZERO, "outflow": ZERO, "count": 0})
    rows = []
    for tx in transactions:
        by_account[tx.account_id].append(tx)
        currency = statement.accounts[tx.account_id].currency
        if tx.category == "internal_transfer":
            transfers[tx.transfer_id].append(tx)
        elif tx.category in {"customer_receipt", "customer_refund"}:
            customer = customers[(currency, tx.counterparty_id)]
            customer["receipts" if tx.amount > ZERO else "refunds"] += abs(tx.amount)
            customer["count"] += 1
        if tx.category == "unclassified":
            issues.append({"code": "unclassified", "account_id": tx.account_id,
                           "transaction_id": tx.id, "source_row": tx.source_row})
        for grouping, key in ((monthly, (tx.date.strftime("%Y-%m"), currency)),
                              (category_totals, (currency, tx.category))):
            item = grouping[key]
            item["inflow" if tx.amount > ZERO else "outflow"] += abs(tx.amount)
            item["count"] += 1
        rows.append({"account_id": tx.account_id, "transaction_id": tx.id,
                     "date": tx.date.isoformat(), "currency": currency, "amount": tx.amount,
                     "category": tx.category, "counterparty_id": tx.counterparty_id,
                     "counterparty_name": tx.counterparty_name, "transfer_id": tx.transfer_id,
                     "reported_balance": tx.balance, "description": tx.description,
                     "source_row": tx.source_row})

    controls = []
    for account in statement.accounts.values():
        running = account.opening
        inflow = outflow = ZERO
        checked = mismatches = 0
        for tx in by_account[account.id]:
            running += tx.amount
            if tx.amount > ZERO:
                inflow += tx.amount
            else:
                outflow -= tx.amount
            if tx.balance is not None:
                checked += 1
                if running != tx.balance:
                    mismatches += 1
                    issues.append({"code": "running_balance_mismatch", "account_id": account.id,
                                   "transaction_id": tx.id, "source_row": tx.source_row,
                                   "difference": running - tx.balance})
        difference = running - account.closing
        if difference:
            issues.append({"code": "closing_balance_mismatch", "account_id": account.id,
                           "difference": difference})
        controls.append({"account_id": account.id, "currency": account.currency,
                         "opening": account.opening, "inflow": inflow, "outflow": outflow,
                         "computed_closing": running, "reported_closing": account.closing,
                         "difference": difference, "row_count": len(by_account[account.id]),
                         "running_balances_checked": checked, "running_balance_mismatches": mismatches})

    matched = []
    for transfer_id, group in sorted(transfers.items()):
        # Never auto-match by amount or nearest date. Explicit ID plus objective controls.
        if (len(group) == 2 and group[0].account_id != group[1].account_id
                and statement.accounts[group[0].account_id].currency ==
                    statement.accounts[group[1].account_id].currency
                and group[0].amount == -group[1].amount):
            outgoing, incoming = sorted(group, key=lambda tx: tx.amount)
            matched.append({"transfer_id": transfer_id,
                            "currency": statement.accounts[outgoing.account_id].currency,
                            "amount": incoming.amount, "from_account": outgoing.account_id,
                            "to_account": incoming.account_id,
                            "outgoing_transaction": outgoing.id, "incoming_transaction": incoming.id,
                            "outgoing_date": outgoing.date.isoformat(), "incoming_date": incoming.date.isoformat()})
        else:
            issues.append({"code": "unmatched_transfer", "transfer_id": transfer_id,
                           "source_rows": [tx.source_row for tx in group]})

    customer_rows = []
    for (currency, party), item in sorted(customers.items()):
        net = item["receipts"] - item["refunds"]
        result = {"currency": currency, "counterparty_id": party, **item, "net_cash": net}
        if net < ZERO:
            issues.append({"code": "net_customer_refund", "currency": currency, "counterparty_id": party})
        # Optional arithmetic only. No VAT determination, no positive figure for negative net.
        if vat_rate is not None and net >= ZERO:
            with localcontext() as ctx:
                ctx.prec = 38
                vat = (net * vat_rate / (Decimal("100") + vat_rate)).quantize(CENT, ROUND_HALF_UP)
            result.update({"illustrative_vat": vat, "illustrative_net_of_vat": net - vat})
        customer_rows.append(result)
    return {
        "entity": statement.entity, "start": statement.start.isoformat(), "end": statement.end.isoformat(),
        "status": "review_required" if issues else "reconciled",
        "transaction_count": len(transactions), "vat_rate_percent": vat_rate,
        "vat_note": "Illustration assumes all nonnegative net customer cash is VAT-inclusive taxable consideration; classification and filing require primary evidence.",
        "account_controls": controls, "matched_transfers": matched, "customers": customer_rows,
        "monthly_bank_movement": [{"month": m, "currency": c, **v} for (m,c),v in sorted(monthly.items())],
        "category_bank_movement": [{"currency": c, "category": cat, **v}
                                   for (c,cat),v in sorted(category_totals.items())],
        "issues": issues, "transactions": rows,
    }
