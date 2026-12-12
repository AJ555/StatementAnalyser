"""Tests for the statement-analyser skill. Standard library only.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "statement-analyser"
sys.path.insert(0, str(ROOT / "scripts"))

import finance  # noqa: E402
from sa_core import categorise, derive_merchant, mask_digits, parse_date, parse_number  # noqa: E402

ASSETS = ROOT / "assets"
BANK = ASSETS / "sample_bank_statement.json"
CARD = ASSETS / "sample_card_statement.json"
CSV = ASSETS / "sample_bank_export.csv"


def run(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = finance.main([str(a) for a in args])
    out = buf.getvalue()
    return code, (json.loads(out) if out.strip() else None)


class TempLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ledger = self.tmp / "ledger"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args):
        return run("--ledger", self.ledger, *args)


class CoreTests(unittest.TestCase):
    def test_categorise_regressions(self):
        cases = {
            "UPI-BHARAT AIRTEL RECHARGE": "Utilities",       # 'recharge' is not a fee
            "SCHOOL FEE TERM 2": "Education",               # 'fee' is not always Fees
            "SOCIETY MAINTENANCE CHARGES": "Housing",
            "LATE PAYMENT FEE": "Fees & Charges",
            "IGST ON MARKUP FEE": "Fees & Charges",
            "CREDIT CARD PAYMENT HDFC CARD": "Card Payment",
            "TRANSFER TO SELF": "Self Transfer",
            "DOORDASH*SUSHI": "Food & Dining",
            "TESCO STORES 2231": "Groceries",
            "MASTERCARD CONSULTANT": "Other",               # no 'aster'/'ulta' false hits
        }
        for desc, cat in cases.items():
            self.assertEqual(categorise(desc, derive_merchant(desc), "debit"), cat, desc)
        self.assertEqual(categorise("PAYMENT RECEIVED - THANK YOU", "", "credit"), "Card Payment")
        self.assertEqual(categorise("SALARY ACME", "", "credit"), "Income")

    def test_parsing_and_masking(self):
        self.assertEqual(parse_number("1,04,430.53 Cr"), (104430.53, "credit"))
        self.assertEqual(parse_number("(45.00)"), (-45.0, None))
        self.assertEqual(str(parse_date("03 Oct 2026")), "2026-10-03")
        self.assertEqual(str(parse_date("10/03/2026", "mdy")), "2026-10-03")
        self.assertEqual(mask_digits("card 4111 1111 1111 1234"), "card XXXX1234")
        self.assertEqual(derive_merchant("LIC PREMIUM POLICY"), "LIC Premium Policy")


class ImportTests(TempLedger):
    def test_bank_json_totals(self):
        code, out = self.cli("report", BANK, "--out", self.tmp / "r", "--format", "json")
        self.assertEqual(code, 0)
        t = out["totals"]
        self.assertAlmostEqual(t["spend"], 85233.70, places=2)
        self.assertAlmostEqual(t["refunds"], 899.0, places=2)
        self.assertAlmostEqual(t["income"], 240000.0, places=2)
        self.assertFalse(self.ledger.exists(), "report on files must not create a ledger")

    def test_card_json_totals(self):
        self.cli("import", CARD)
        code, a = self.cli("ask", "summary")
        self.assertAlmostEqual(a["totals"]["gross_spend"], 18236.05, places=2)
        self.assertAlmostEqual(a["totals"]["spend"], 17337.05, places=2)
        _, fees = self.cli("ask", "fees")
        self.assertAlmostEqual(fees["total"], 1319.05, places=2)
        _, debt = self.cli("ask", "debt")
        self.assertTrue(debt["carrying_balance"])
        self.assertEqual(debt["cards"][0]["minimum_due"], 911.8)

    def test_csv_detection_and_dedupe(self):
        _, out = self.cli("import", BANK)
        self.assertEqual(out["imported"][0]["added"], 37)
        _, out = self.cli("import", CSV)
        imp = out["imported"][0]
        self.assertEqual((imp["rows"], imp["added"], imp["duplicates"]), (15, 13, 2))
        self.assertEqual(imp["account"], "Example Bank ••0000")  # last4 from preamble, name inherited
        self.assertEqual(out["problems"], [])                     # opening/closing reconcile
        _, again = self.cli("import", CSV, BANK)
        self.assertEqual(sum(i["added"] for i in again["imported"]), 0)
        _, info = self.cli("ledger", "info")
        self.assertEqual(info["transactions"], 50)

    def test_missing_row_is_detected(self):
        data = json.loads(BANK.read_text())
        del data["transactions"][5]
        f = self.tmp / "broken.json"
        f.write_text(json.dumps(data))
        _, out = self.cli("check", f)
        probs = " ".join(out[0]["problems"])
        self.assertIn("closing balance", probs)
        self.assertIn("running balance", probs)

    def test_xlsx_import(self):
        f = self.tmp / "card.xlsx"
        make_xlsx(f, [["Card statement", "", ""], ["Card number: XXXX XXXX XXXX 4321", "", ""],
                      ["Transaction Date", "Details", "Amount"],
                      [46315, "NETFLIX.COM", 15.49], [46317, "WHOLE FOODS MARKET", 82.10],
                      [46320, "PAYMENT THANK YOU", -500], [46322, "AMAZON REFUND", -20]])
        _, out = self.cli("import", f, "--type", "credit_card", "--currency", "USD", "--institution", "Example")
        imp = out["imported"][0]
        self.assertEqual(imp["rows"], 4)
        self.assertEqual(imp["account"], "Example ••4321")
        _, a = self.cli("ask", "summary")
        self.assertAlmostEqual(a["totals"]["spend"], 15.49 + 82.10 - 20, places=2)
        self.assertEqual(a["currency"], "USD")
        _, tax = self.cli("ask", "tax")
        self.assertIsNone(tax)  # tax checklist is India only

    def test_us_csv_signed_amounts(self):
        f = self.tmp / "us.csv"
        f.write_text("Posting Date,Description,Amount,Balance\n"
                     "10/13/2026,PAYROLL ACME,3000.00,4000.00\n"
                     "10/14/2026,TRADER JOE'S #552,-64.20,3935.80\n"
                     "10/15/2026,ZELLE TO SAM,-40.00,3895.80\n")
        _, out = self.cli("import", f, "--currency", "USD", "--last4", "7777")
        self.assertEqual(out["imported"][0]["period"], ["2026-10-13", "2026-10-15"])
        _, rows = self.cli("ask", "list", "--all")
        cats = {r["merchant"]: (r["category"], r["direction"]) for r in rows["rows"]}
        self.assertEqual(cats["Trader Joe's"], ("Groceries", "debit"))


class AnalysisTests(TempLedger):
    def setUp(self):
        super().setUp()
        code, _ = self.cli("import", BANK, CARD, CSV)
        assert code == 0

    def test_query_totals(self):
        _, out = self.cli("ask", "total", "--merchant", "swiggy", "--month", "2026-10")
        self.assertAlmostEqual(out["net_spend"], 412 + 538 + 820, places=2)
        _, cmp_ = self.cli("ask", "compare", "--a", "2026-10", "--b", "2026-11")
        self.assertAlmostEqual(cmp_["total_a"], 51543.70, places=2)
        _, inc = self.cli("ask", "total", "--category", "income", "--direction", "credit")
        self.assertGreaterEqual(inc["money_in"], 360000)
        _, top = self.cli("ask", "top", "--n", "1")
        self.assertEqual(top["top"][0]["amount"], 28000)

    def test_recurring_duplicates_anomalies(self):
        _, rec = self.cli("ask", "recurring")
        netflix = [r for r in rec if r["merchant"] == "Netflix" and r["cadence"] == "monthly"][0]
        self.assertEqual(netflix["price_change"]["to"], 799)
        self.assertEqual(netflix["monthly_cost"], 799)
        self.assertIn("Example Card ••9999", netflix["also_on"])
        _, dups = self.cli("ask", "duplicates")
        self.assertEqual(dups[0]["amount"], 1260)
        _, fc = self.cli("ask", "forecast")
        self.assertEqual(fc["month"], "2026-12")
        self.assertGreater(fc["projected_total"], fc["spent_so_far"])

    def test_rules_budgets_goals(self):
        _, out = self.cli("rule", "add", "--match", "landlord", "--category", "housing", "--merchant", "Rent")
        self.assertEqual(out["transactions_updated"], 3)
        _, top = self.cli("ask", "top", "--by", "merchant", "--n", "1")
        self.assertEqual(top["top"][0]["merchant"], "Rent")
        self.cli("budget", "set", "food", "3000")
        _, b = self.cli("ask", "budgets")
        self.assertEqual(b[0]["category"], "Food & Dining")
        self.assertEqual(b[0]["status"], "over")
        self.cli("goal", "add", "--name", "Trip", "--target", "250000", "--by", "2027-04-30")
        self.cli("goal", "add", "--name", "Fund", "--target", "300000", "--saved", "192465", "--by", "2027-06-30")
        _, g = self.cli("ask", "goals")
        self.assertEqual([x["status"] for x in g["goals"]], ["on track", "stretch"])

    def test_tax_hints(self):
        _, tax = self.cli("ask", "tax")
        sections = {i["section"] for i in tax["items"]}
        self.assertTrue({"80C", "80D", "HRA / 80GG"} <= sections)
        self.assertIn("old tax regime", tax["caveat"])

    def test_report_outputs(self):
        out_dir = self.tmp / "report"
        code, out = self.cli("report", "--out", out_dir)
        self.assertEqual(code, 0)
        for name in ("report.md", "report.html", "analysis.json", "transactions.csv", "categories.csv"):
            self.assertTrue((out_dir / name).exists(), name)
        html_text = (out_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn("<svg", html_text)
        self.assertIn("not financial", (out_dir / "report.md").read_text(encoding="utf-8"))
        self.assertTrue(out["insights"])
        self.assertLess(out["potential_monthly_saving"], out["totals"]["monthly_avg_spend"])

    def test_no_full_numbers_leak(self):
        f = self.tmp / "leak.json"
        f.write_text(json.dumps({"statement": {"type": "bank", "currency": "INR", "account_last4": "123456789012"},
                                 "transactions": [{"date": "2026-10-01", "amount": 10, "direction": "debit",
                                                   "description": "NEFT TO 50100123456789 RAMESH"}]}))
        self.cli("import", f)
        text = (self.ledger / "ledger.json").read_text()
        self.assertNotIn("50100123456789", text)
        self.assertNotIn("123456789012", text)
        self.assertIn("XXXX6789", text)
        self.assertEqual((self.ledger / ".gitignore").read_text().strip(), "*")


def make_xlsx(path: Path, rows):
    """Write a minimal one-sheet .xlsx using inline strings."""
    def cell(ref, v):
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    body = "".join(f'<row r="{i}">' + "".join(cell(f"{chr(65 + j)}{i}", v) for j, v in enumerate(r) if v != "") + "</row>"
                   for i, r in enumerate(rows, 1))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rns}><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")


if __name__ == "__main__":
    unittest.main()
