import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from dobinio.core import ValidationError
from dobinio.normalize import normalize

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples"

class NormalizeTests(unittest.TestCase):
    def setUp(self):
        self.mapping = json.loads((EXAMPLE/"generic-mapping.json").read_text())

    def test_generic_signed_amounts_and_dates(self):
        result = normalize(EXAMPLE/"generic-bank.csv", self.mapping)
        rows = list(csv.DictReader(io.StringIO(result)))
        self.assertEqual([r["amount"] for r in rows], ["118.00", "-18.00"])
        self.assertEqual(rows[0]["date"], "2026-01-10")
        self.assertEqual(rows[1]["category"], "customer_refund")
        self.assertEqual(rows[1]["balance"], "100.00")

    def test_unknown_type_safe_default(self):
        self.mapping["category_map"] = {"Receipt": "customer_receipt"}
        rows = list(csv.DictReader(io.StringIO(normalize(EXAMPLE/"generic-bank.csv", self.mapping))))
        self.assertEqual(rows[1]["category"], "unclassified")

    def test_missing_header_rejected(self):
        self.mapping["columns"]["date"] = "NONEXISTENT"
        with self.assertRaisesRegex(ValidationError, "Missing mapped headers"):
            normalize(EXAMPLE/"generic-bank.csv", self.mapping)

    def test_two_sides_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/"bad.csv"
            source.write_text((EXAMPLE/"generic-bank.csv").read_text().replace("118,00;;", "118,00;1,00;"))
            with self.assertRaisesRegex(ValidationError, "Exactly one"):
                normalize(source, self.mapping)

    def test_no_amount_mapping_rejected(self):
        del self.mapping["credit_column"]
        with self.assertRaises(ValidationError):
            normalize(EXAMPLE/"generic-bank.csv", self.mapping)

    def test_identical_date_and_amount_distinct_refs_survive(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/"two.csv"
            txt = (EXAMPLE/"generic-bank.csv").read_text().splitlines()
            source.write_text("\n".join([txt[0], txt[1], txt[1].replace("X01", "X03")]) + "\n")
            rows = list(csv.DictReader(io.StringIO(normalize(source, self.mapping))))
            self.assertEqual([r["transaction_id"] for r in rows], ["X01", "X03"])
            self.assertEqual([r["amount"] for r in rows], ["118.00", "118.00"])

    def test_cli_conversion_and_reconciliation(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/"normal.csv"
            report = Path(temp)/"report"
            meta = EXAMPLE/"generic-statement.json"
            convert = [sys.executable, "-m", "dobinio.normalize", "--input", str(EXAMPLE/"generic-bank.csv"),
                       "--mapping", str(EXAMPLE/"generic-mapping.json"), "--statement", str(meta),
                       "--output", str(out)]
            result = subprocess.run(convert, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            run = subprocess.run([sys.executable, "-m", "dobinio", "--statement", str(meta),
                                  "--transactions", str(out), "--output", str(report)],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            data = json.loads((report/"report.json").read_text())
            self.assertEqual(data["account_controls"][0]["difference"], "0.00")
            self.assertEqual(data["customers"][0]["net_cash"], "100.00")
            original = out.read_bytes()
            self.assertEqual(subprocess.run(convert, cwd=ROOT, capture_output=True).returncode, 2)
            self.assertEqual(out.read_bytes(), original)

if __name__ == "__main__":
    unittest.main()
