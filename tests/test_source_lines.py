"""Regressions with fictional transaction identifiers and amounts only."""
import csv
from datetime import date
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import unittest

from dobinio.core import Account, FIELDS, Statement, ValidationError, load_transactions, reconcile
from dobinio.normalize import normalize

D = Decimal
EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
HEADER = ','.join(FIELDS)
RECEIPT = 'A,TX1,2026-01-01,12.00,customer_receipt,C,Example Buyer,,12.00,"first\nsecond"'
REFUND = 'A,TX2,2026-01-02,-2.00,customer_refund,C,Example Buyer,,10.00,return'


class SourceLineTests(unittest.TestCase):
    def setUp(self):
        self.stmt = Statement('DEMO', date(2026, 1, 1), date(2026, 1, 31),
                              {'A': Account('A', 'GEL', D('0.00'), D('10.00'))})
        self.mapping = json.loads((EXAMPLES / 'generic-mapping.json').read_text(encoding='utf-8'))

    def load(self, text):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'source.csv'
            p.write_bytes(text.encode('utf-8'))
            return load_transactions(p, self.stmt)

    def convert(self, text, mapping=None):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'source.csv'
            p.write_bytes(text.encode('utf-8'))
            return normalize(p, self.mapping if mapping is None else mapping)

    def test_blank_and_multiline_physical_positions(self):
        for newline in ('\n', '\r\n'):
            with self.subTest(newline=repr(newline)):
                content = (HEADER + '\n\n' + RECEIPT + '\n\n' + REFUND + '\n').replace('\n', newline)
                tx = self.load(content)
                self.assertEqual([t.source_row for t in tx], [3, 6])
                self.assertEqual(tx[0].description, 'first' + newline + 'second')
                self.assertEqual([t.amount for t in tx], [D('12.00'), D('-2.00')])
                report = reconcile(self.stmt, tx)
                self.assertEqual(report['status'], 'reconciled')
                self.assertEqual(report['account_controls'][0]['difference'], D('0.00'))

    def test_no_spacer_control(self):
        tx = self.load(HEADER + '\n' + RECEIPT + '\n' + REFUND + '\n')
        self.assertEqual([t.source_row for t in tx], [2, 4])

    def test_whitespace_and_delimiter_only_not_silently_skipped(self):
        for line in ('   ', ',' * (len(FIELDS) - 1)):
            with self.subTest(line=line), self.assertRaisesRegex(ValidationError, 'CSV line 3:'):
                self.load(HEADER + '\n\n' + line + '\n' + RECEIPT + '\n' + REFUND + '\n')

    def test_converter_invalid_amount_after_spacer(self):
        lines = (EXAMPLES / 'generic-bank.csv').read_text(encoding='utf-8').splitlines()
        text = lines[0] + '\n\n' + lines[1].replace('118,00', 'notmoney', 1) + '\n'
        with self.assertRaisesRegex(ValidationError, 'Source CSV line 3: Credit:'):
            self.convert(text)

    def test_converter_multiline_and_blank_rows_preserve_content(self):
        lines = (EXAMPLES / 'generic-bank.csv').read_text(encoding='utf-8').splitlines()
        content = lines[0] + '\n\n' + lines[1].replace('Synthetic receipt', '"first\nsecond"') + '\n\n' + lines[2] + '\n'
        rows = list(csv.DictReader(io.StringIO(self.convert(content))))
        self.assertEqual([r['transaction_id'] for r in rows], ['X01', 'X02'])
        self.assertEqual(rows[0]['description'], 'first\nsecond')
        self.assertEqual([r['amount'] for r in rows], ['118.00', '-18.00'])

    def test_shared_group_reference_is_not_unique_posting(self):
        mapping = {'columns': {'transaction_id': 'Operation', 'date': 'Booked',
                               'amount': 'Amount', 'category': 'Type',
                               'counterparty_id': 'Party', 'balance': 'Balance'},
                   'constants': {'account_id': 'A'}}
        raw = ('Operation,Ref,Booked,Amount,Type,Party,Balance\n'
               'OP1,GROUP1,2026-01-01,200.00,customer_receipt,C,200.00\n'
               'OP2,GROUP1,2026-01-01,-2.00,bank_fee,,198.00\n')
        st = Statement('DEMO', date(2026, 1, 1), date(2026, 1, 31),
                       {'A': Account('A', 'GEL', D('0.00'), D('198.00'))})
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'normalized.csv'
            p.write_bytes(self.convert(raw, mapping).encode('utf-8'))
            tx = load_transactions(p, st)
            self.assertEqual([t.id for t in tx], ['OP1', 'OP2'])
            self.assertEqual(len(tx), 2)
            self.assertEqual(reconcile(st, tx)['account_controls'][0]['difference'], D('0.00'))
            mapping['columns']['transaction_id'] = 'Ref'
            p.write_bytes(self.convert(raw, mapping).encode('utf-8'))
            with self.assertRaisesRegex(ValidationError, 'Duplicate account / transaction ID'):
                load_transactions(p, st)


if __name__ == '__main__':
    unittest.main()
