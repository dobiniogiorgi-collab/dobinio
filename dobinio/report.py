"""Local, print-friendly report. Always escape untrusted text."""
from decimal import Decimal
from html import escape


def spreadsheet_safe(value):
    # Mitigate spreadsheet formula injection from user text in exported CSV.
    # Numeric Decimal objects remain numeric, including negative amounts.
    if value is None:
        return ""
    if isinstance(value, str) and (
        value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return escape(f"{value:,.2f}")
    if isinstance(value, list):
        return escape(", ".join(map(str, value)))
    return escape(str(value), quote=True)


def _table(rows, columns):
    head = "".join(f"<th>{escape(label)}</th>" for key, label in columns)
    if not rows:
        return "<p class='empty'>None / არ არის</p>"
    body = "".join("<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, label in columns)
                   + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_html(report):
    """Self-contained HTML; no scripts, links, external fonts, or analytics."""
    sections = [
        ("საბანკო კონტროლი / Bank controls", "control", report["account_controls"],
         [("account_id", "Account"), ("currency", "CCY"), ("opening", "Opening"),
          ("inflow", "In"), ("outflow", "Out"), ("reported_closing", "Reported close"),
          ("computed_closing", "Computed close"), ("difference", "Difference"),
          ("running_balance_mismatches", "Row errors")]),
        ("კონტრაგენტები / Customer cash", "customer", report["customers"],
         [("currency", "CCY"), ("counterparty_id", "Customer"), ("receipts", "Received"),
          ("refunds", "Returned"), ("net_cash", "Net cash"),
          ("illustrative_net_of_vat", "Illustrative base"), ("illustrative_vat", "Illustrative VAT")]),
        ("შიდა გადატანები / Matched internal transfers", "transfer", report["matched_transfers"],
         [("transfer_id", "ID"), ("currency", "CCY"), ("from_account", "From"),
          ("to_account", "To"), ("amount", "Amount"), ("outgoing_date", "Out date"),
          ("incoming_date", "In date"), ("outgoing_transaction", "Out ref"),
          ("incoming_transaction", "In ref")]),
        ("თვიური მოძრაობა / Monthly bank movement", "control", report["monthly_bank_movement"],
         [("month", "Month"), ("currency", "CCY"), ("inflow", "In"),
          ("outflow", "Out"), ("count", "Count")]),
        ("კატეგორიები / Categories", "customer", report["category_bank_movement"],
         [("currency", "CCY"), ("category", "Category"), ("inflow", "In"),
          ("outflow", "Out"), ("count", "Count")]),
        ("დასაზუსტებელი / Review items", "review", report["issues"],
         [("code", "Issue"), ("account_id", "Account"), ("transaction_id", "Transaction"),
          ("transfer_id", "Transfer"), ("source_row", "Source row"), ("source_rows", "Source rows"),
          ("currency", "CCY"), ("counterparty_id", "Customer"), ("difference", "Difference")]),
        ("ოპერაციები / Transactions", "control", report["transactions"],
         [("source_row", "Row"), ("date", "Date"), ("account_id", "Account"),
          ("transaction_id", "Reference"), ("currency", "CCY"), ("amount", "Amount"),
          ("category", "Category"), ("counterparty_id", "Customer"), ("description", "Memo")]),
    ]
    content = "".join(f"<section class='{style}'><h2>{escape(title)}</h2>{_table(rows, cols)}</section>"
                      for title, style, rows, cols in sections)
    return """<!doctype html><html lang="ka"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DOBINIO Bank Reconciliation</title><style>
@page { size: A4 landscape; margin: 12mm; }
body { font-family: system-ui, sans-serif; margin: 2rem auto; color: #25362d; max-width: 1200px; padding: 0 1rem; background: #fffdfa; }
h1 { font-size: 1.8rem; margin-bottom: .4rem; } h2 { margin: 0 0 .8rem; font-size: 1.13rem; }
section { margin: 1.1rem 0; border-radius: 9px; padding: 1rem; background: white; border-top: 5px solid #769787; }
.customer { border-color: #bd9662; } .transfer { border-color: #aa91b5; } .review { border-color: #c27b69; }
table { width: 100%; border-collapse: collapse; font-size: .82rem; }
th, td { padding: .45em; border-bottom: 1px solid #dce3da; text-align: left; overflow-wrap: anywhere; }
th { background: #edf2e9; } .customer th { background: #f5ead7; } .transfer th { background: #eee7f3; } .review th { background: #fae9e1; }
tr { break-inside: avoid; } thead { display: table-header-group; }
.note { font-size: .87rem; } .empty { color: #555; }
@media print { body { margin: 0; padding: 0; font-size: 10pt; } section { padding: .55rem; } h2 { break-after: avoid; } }
</style></head><body><h1>DOBINIO · Bank reconciliation</h1>""" + (
        f"<p>{_cell(report['entity'])} · {_cell(report['start'])} – {_cell(report['end'])} · "
        f"Status: <strong>{_cell(report['status'])}</strong> · {_cell(report['transaction_count'])} transactions</p>"
        f"<p class='note'>{_cell(report['vat_note'])} VAT rate: {_cell(report['vat_rate_percent']) or 'not requested'}.</p>"
        + content + "</body></html>\n")
