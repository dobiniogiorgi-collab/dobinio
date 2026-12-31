import csv
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from dobinio.core import (load_statement, load_transactions, reconcile, rate, money,
                          ValidationError, Account, FIELDS)
from dobinio.report import render_html, spreadsheet_safe

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples"
D = Decimal

class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.stmt = load_statement(EXAMPLE / "statement.json")
        self.rows = load_transactions(EXAMPLE / "transactions.csv", self.stmt)

    def modified_csv(self, transform):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rows.csv"
            with (EXAMPLE / "transactions.csv").open(newline="", encoding="utf-8") as source:
                rows = list(csv.DictReader(source))
            transform(rows)
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            return load_transactions(path, self.stmt)

    def test_accounts_and_running_balances(self):
        report = reconcile(self.stmt, self.rows)
        self.assertEqual(report["status"], "reconciled")
        self.assertEqual(report["transaction_count"], 9)
        a, b = report["account_controls"]
        self.assertEqual((a["inflow"], a["outflow"], a["computed_closing"]),
                         (D("1180"), D("1002"), D("278")))
        self.assertEqual((b["inflow"], b["outflow"], b["computed_closing"]),
                         (D("1177"), D("395"), D("832")))
        self.assertEqual(a["difference"], 0)
        self.assertEqual(b["difference"], 0)
        self.assertEqual(a["running_balances_checked"] + b["running_balances_checked"], 9)

    def test_customer_refunds_and_optional_vat(self):
        report = reconcile(self.stmt, self.rows, vat_rate=rate("18"))
        c1, c2 = report["customers"]
        self.assertEqual((c1["receipts"], c1["refunds"], c1["net_cash"],
                          c1["illustrative_net_of_vat"], c1["illustrative_vat"]),
                         (D("1180"), D("236"), D("944"), D("800"), D("144")))
        self.assertEqual((c2["net_cash"], c2["illustrative_vat"]), (D("59"), D("9")))
        self.assertNotIn("illustrative_vat", reconcile(self.stmt, self.rows)["customers"][0])

    def test_transfer_pair_not_in_customer_totals(self):
        report = reconcile(self.stmt, self.rows)
        self.assertEqual(len(report["matched_transfers"]), 1)
        self.assertEqual(report["matched_transfers"][0]["amount"], D("1000"))
        self.assertEqual(sum(c["receipts"] for c in report["customers"]), D("1298"))
        self.assertEqual(sum(c["refunds"] for c in report["customers"]), D("295"))
        fees = next(x for x in report["category_bank_movement"] if x["category"] == "bank_fee")
        self.assertEqual(fees["outflow"], D("2"))

    def test_unmatched_transfer_is_not_a_new_customer_receipt(self):
        rows = [x for x in self.rows if x.id != "B001"]
        report = reconcile(self.stmt, rows)
        self.assertIn("unmatched_transfer", [i["code"] for i in report["issues"]])
        self.assertEqual(report["status"], "review_required")
        self.assertFalse(report["matched_transfers"])
        self.assertEqual(sum(c["receipts"] for c in report["customers"]), D("1298"))

    def test_ambiguous_three_legs_never_auto_match(self):
        duplicate = replace(self.rows[3], id="B001-OTHER")
        report = reconcile(self.stmt, self.rows + [duplicate])
        self.assertFalse(report["matched_transfers"])
        self.assertIn("unmatched_transfer", [i["code"] for i in report["issues"]])

    def test_transfer_amount_mismatch(self):
        rows = [replace(t, amount=D("999")) if t.id == "B001" else t for t in self.rows]
        report = reconcile(self.stmt, rows)
        self.assertFalse(report["matched_transfers"])
        self.assertIn("unmatched_transfer", [i["code"] for i in report["issues"]])

    def test_currency_mismatch_not_matched_or_combined(self):
        accounts = dict(self.stmt.accounts)
        accounts["BANK-B"] = replace(accounts["BANK-B"], currency="USD")
        report = reconcile(replace(self.stmt, accounts=accounts), self.rows)
        self.assertFalse(report["matched_transfers"])
        self.assertEqual({c["currency"] for c in report["customers"]}, {"GEL", "USD"})

    def test_duplicate_account_transaction_id_rejected(self):
        with self.assertRaisesRegex(ValidationError, "Duplicate"):
            self.modified_csv(lambda rows: rows.insert(1, dict(rows[0])))

    def test_same_id_on_different_account_allowed(self):
        loaded = self.modified_csv(lambda rows: rows[3].update(transaction_id="A001"))
        self.assertEqual(len(loaded), 9)

    def test_bad_sign_rejected(self):
        with self.assertRaisesRegex(ValidationError, "sign"):
            self.modified_csv(lambda rows: rows[0].update(amount="-1180.00"))

    def test_missing_customer_id_rejected(self):
        with self.assertRaisesRegex(ValidationError, "counterparty_id"):
            self.modified_csv(lambda rows: rows[0].update(counterparty_id=""))

    def test_period_boundary_and_date_order(self):
        with self.assertRaisesRegex(ValidationError, "outside"):
            self.modified_csv(lambda rows: rows[0].update(date="2025-12-31"))
        with self.assertRaisesRegex(ValidationError, "chronological"):
            self.modified_csv(lambda rows: rows[1].update(date="2026-01-02"))

    def test_bad_numbers(self):
        for value in ("NaN", "1e3", "1,000.00", "0.001", "", "Infinity"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                money(value, "amount")
        self.assertEqual(money("-0.01", "amount"), D("-0.01"))

    def test_zero_and_unknown_category(self):
        with self.assertRaisesRegex(ValidationError, "Zero"):
            self.modified_csv(lambda rows: rows[0].update(amount="0"))
        with self.assertRaisesRegex(ValidationError, "Unknown category"):
            self.modified_csv(lambda rows: rows[0].update(category="profit"))

    def test_unclassified_review(self):
        loaded = self.modified_csv(lambda rows: rows[0].update(category="unclassified"))
        report = reconcile(self.stmt, loaded)
        self.assertEqual(report["status"], "review_required")
        self.assertIn("unclassified", [i["code"] for i in report["issues"]])
        self.assertEqual(report["account_controls"][0]["difference"], D("0"))

    def test_running_balance_mismatch_even_if_closing_matches(self):
        rows = [replace(t, balance=t.balance + D("1")) if t.id == "A001" else t for t in self.rows]
        report = reconcile(self.stmt, rows)
        self.assertEqual(report["account_controls"][0]["difference"], 0)
        self.assertEqual(report["account_controls"][0]["running_balance_mismatches"], 1)
        self.assertEqual(report["status"], "review_required")

    def test_negative_customer_net_not_a_negative_vat_invoice(self):
        rows = [t for t in self.rows if t.id != "A001"]
        report = reconcile(self.stmt, rows, vat_rate=rate("18"))
        self.assertLess(report["customers"][0]["net_cash"], 0)
        self.assertNotIn("illustrative_vat", report["customers"][0])
        self.assertIn("net_customer_refund", [i["code"] for i in report["issues"]])

    def test_empty_balanced_statement(self):
        accounts = {"EMPTY": Account("EMPTY", "GEL", D("42"), D("42"))}
        report = reconcile(replace(self.stmt, accounts=accounts), [])
        self.assertEqual(report["status"], "reconciled")
        self.assertEqual(report["account_controls"][0]["row_count"], 0)

    def test_invalid_rates(self):
        for value in ("-1", "101", "NaN", "18%", "18.12345"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                rate(value)
        self.assertEqual(rate("0"), D("0"))

    def test_round_half_up_in_vat(self):
        # 100% illustrative rate: one cent split equally, VAT rounds to one cent.
        row = replace(self.rows[0], amount=D("0.01"))
        report = reconcile(self.stmt, [row], vat_rate=rate("100"))
        self.assertEqual(report["customers"][0]["illustrative_vat"], D("0.01"))

    def test_monthly_movements(self):
        report = reconcile(self.stmt, self.rows)
        jan, feb = report["monthly_bank_movement"]
        self.assertEqual((jan["inflow"], jan["outflow"]), (D("2239"), D("1338")))
        self.assertEqual((feb["inflow"], feb["outflow"]), (D("118"), D("59")))

    def test_html_escaping_and_csv_formula_protection(self):
        rows = [replace(self.rows[0], description="<script>alert(1)</script>")] + self.rows[1:]
        html = render_html(reconcile(self.stmt, rows))
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertEqual(spreadsheet_safe(" =1+1"), "' =1+1")
        self.assertEqual(spreadsheet_safe("-1+2"), "'-1+2")
        self.assertEqual(spreadsheet_safe(D("-1.00")), D("-1.00"))

    def test_unknown_account(self):
        with self.assertRaisesRegex(ValidationError, "Unknown account"):
            self.modified_csv(lambda rows: rows[0].update(account_id="UNKNOWN"))

    def test_duplicate_json_key_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.json"
            path.write_text('{"entity":"A","entity":"B"}', encoding="utf-8")
            with self.assertRaisesRegex(ValidationError, "Duplicate JSON"):
                load_statement(path)

    def test_cli_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "report"
            command = [sys.executable, "-m", "dobinio", "--statement", str(EXAMPLE/"statement.json"),
                       "--transactions", str(EXAMPLE/"transactions.csv"), "--output", str(out),
                       "--illustrative-vat-rate", "18"]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual({p.name for p in out.iterdir()},
                             {"report.json", "report.html", "transactions.csv", "customers.csv"})
            original = (out/"report.json").read_bytes()
            data = json.loads(original)
            self.assertEqual(data["customers"][0]["illustrative_vat"], "144.00")
            second = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(second.returncode, 2)
            self.assertEqual((out/"report.json").read_bytes(), original)

    def test_cli_reports_review_required(self):
        with tempfile.TemporaryDirectory() as temp:
            meta = Path(temp)/"statement.json"
            data = json.loads((EXAMPLE/"statement.json").read_text())
            data["accounts"][0]["closing"] = "279.00"
            meta.write_text(json.dumps(data), encoding="utf-8")
            out = Path(temp)/"review"
            completed = subprocess.run([sys.executable, "-m", "dobinio", "--statement", str(meta),
                                        "--transactions", str(EXAMPLE/"transactions.csv"),
                                        "--output", str(out)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 1)
            self.assertEqual(json.loads((out/"report.json").read_text())["status"], "review_required")

if __name__ == "__main__":
    unittest.main()
