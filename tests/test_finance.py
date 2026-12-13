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

ROOT = Path(__file__).resolve().parents[1] / "skills" / "statement-analyser"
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
        self.assertEqual(derive_merchant("AMAZON REFUND REVERSAL"), "Amazon")  # refunds fold into the merchant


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


class FixTests(TempLedger):
    """Regressions from the v2.0 sandbox test run."""
    def setUp(self):
        super().setUp()
        code, _ = self.cli("import", BANK, CARD, CSV)
        assert code == 0

    def test_refunds_are_not_income(self):
        self.assertEqual(categorise("AMAZON REFUND", "", "credit"), "Shopping")
        self.assertEqual(categorise("SALARY CREDIT ACME", "", "credit"), "Income")
        _, out = self.cli("ask", "search", "refund")
        self.assertTrue(out["rows"])
        self.assertTrue(all(r["category"] != "Income" for r in out["rows"]))
        _, rep = self.cli("report", "--out", self.tmp / "r")
        self.assertAlmostEqual(rep["totals"]["spend"], 170121.75, places=2)
        self.assertAlmostEqual(rep["totals"]["income"], 360000, places=2)

    def test_analysis_views_take_account(self):
        _, fees = self.cli("ask", "fees", "--account", "9999")
        self.assertAlmostEqual(fees["total"], 1319.05, places=2)
        self.assertEqual(fees["accounts_included"], ["Example Card ••9999"])
        code, err = self.cli("ask", "fees", "--merchant", "late")
        self.assertEqual(code, 1)
        self.assertIn("ask total", err["error"])
        _, rep = self.cli("report", "--account", "9999", "--out", self.tmp / "card")
        self.assertAlmostEqual(rep["totals"]["spend"], 17337.05, places=2)
        self.assertAlmostEqual(rep["totals"]["gross_spend"], 18236.05, places=2)

    def test_all_scope_and_breakdown_refunds(self):
        _, out = self.cli("ask", "categories", "--all", "--month", "2026-11")
        self.assertAlmostEqual(out["net_flow"], out["money_in"] - out["money_out"], places=2)
        self.assertIn("net_flow", out["scope"])
        shop = next(b for b in out["breakdown"] if b["category"] == "Shopping")
        self.assertEqual(shop["refunds"], 1798.0)
        self.assertEqual(shop["money_in"], 1798.0)

    def test_merchant_groups(self):
        _, out = self.cli("ask", "total", "--merchant", "@food-delivery", "--month", "2026-10", "--by", "merchant")
        self.assertAlmostEqual(out["net_spend"], 3145.0, places=2)
        self.assertIn("swiggy", out["merchant_groups"]["@food-delivery"])
        code, err = self.cli("ask", "total", "--merchant", "@nope")
        self.assertEqual(code, 1)
        self.assertIn("@food-delivery", err["error"])

    def test_budget_status_for_finished_month(self):
        self.cli("budget", "set", "food", "3000")
        _, b = self.cli("ask", "budgets", "--period", "2026-10-01:2026-11-30")
        self.assertEqual(b[0]["month"], "2026-11")
        self.assertTrue(b[0]["month_complete"])
        self.assertEqual(b[0]["status"], "ok")      # ₹2,406 of ₹3,000 in a finished month
        _, b = self.cli("ask", "budgets")
        self.assertEqual(b[0]["status"], "over")    # December, still running

    def test_goal_summary_wording(self):
        self.cli("goal", "add", "--name", "Trip", "--target", "250000", "--by", "2027-04-30")
        _, g = self.cli("ask", "goals")
        s = g["summary"]
        self.assertNotIn("gap", s)
        self.assertAlmostEqual(s["left_after_goals"], s["average_surplus"] - s["needed_per_month"], places=1)
        self.assertEqual(s["shortfall"], 0)
        self.assertIn("left after funding", s["readable"])

    def test_delete_missing_ledger(self):
        code, out = run("--ledger", self.tmp / "nothing-here", "ledger", "delete", "--yes")
        self.assertEqual(code, 0)
        self.assertFalse(out["deleted"])
        code, out = self.cli("ledger", "delete", "--yes")
        self.assertTrue(out["deleted"])
        self.assertFalse(self.ledger.exists())


class ViewTests(TempLedger):
    def setUp(self):
        super().setUp()
        self.cli("import", BANK, CARD)

    def page_data(self):
        text = (self.ledger / "dashboard.html").read_text(encoding="utf-8")
        blob = text.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
        return text, json.loads(blob.replace("<\\/", "</"))

    def test_view_writes_dashboard_with_focus_and_notes(self):
        code, out = self.cli("view", "--merchant", "swiggy", "--month", "2026-10",
                             "--title", "Swiggy in October?", "--note", "Card 4111111111111111 had 1 order")
        self.assertEqual(code, 0)
        self.assertTrue(out["open"].startswith("file://"))
        self.assertEqual(out["focus"]["figure"]["readable"], "₹1,770.00")
        self.assertEqual(out["focus"]["command"], "finance.py ask total --month 2026-10 --merchant swiggy")
        text, data = self.page_data()
        self.assertNotIn("4111111111111111", text)          # notes are masked
        self.assertEqual(data["focus"]["filters"]["month"], "2026-10")
        self.assertEqual(len(data["notes"]), 1)
        spend = sum(t["s"] for t in data["txns"])
        self.assertAlmostEqual(spend, 102570.75, places=2)    # page's per-row figures add up like the CLI
        self.assertIn("not financial", text)
        self.assertNotIn("<script src", text)                # self-contained, no network

    def test_dashboard_refreshes_after_changes(self):
        self.cli("view")
        _, out = self.cli("import", CSV)
        self.assertIn("dashboard_refreshed", out)
        _, data = self.page_data()
        self.assertEqual(len(data["txns"]), 65)
        _, out = self.cli("rule", "add", "--match", "landlord", "--category", "housing", "--merchant", "Rent")
        self.assertIn("dashboard_refreshed", out)
        _, data = self.page_data()
        self.assertIn("Rent", {t["m"] for t in data["txns"]})
        _, out = self.cli("budget", "set", "food", "3000")
        self.assertIn("dashboard_refreshed", out)
        _, data = self.page_data()
        self.assertEqual(data["analysis"]["budgets"][0]["limit"], 3000)

    def test_no_dashboard_until_asked(self):
        _, out = self.cli("budget", "set", "food", "3000")
        self.assertNotIn("dashboard_refreshed", out)
        self.assertFalse((self.ledger / "dashboard.html").exists())

    def test_pins_reset_and_clear(self):
        self.cli("view", "--category", "fees", "--title", "Fees")
        self.cli("view", "--merchant", "netflix", "--note", "Price went up", "--no-pin")
        _, data = self.page_data()
        self.assertEqual(len(data["notes"]), 1)
        self.assertEqual(data["focus"]["note"], "Price went up")
        self.cli("view", "--reset", "--clear-notes")
        _, data = self.page_data()
        self.assertIsNone(data["focus"])
        self.assertEqual(data["notes"], [])


class StoryTests(TempLedger):
    """The Story view behind report.html and the dashboard's Story tab."""

    def setUp(self):
        super().setUp()
        self.cli("import", BANK, CARD, CSV)
        self.cli("goal", "add", "--name", "Trip", "--target", "250000", "--by", "2027-04-30")

    def data(self):
        import sa_analysis
        import sa_story
        from sa_ledger import Ledger
        led = Ledger(self.ledger)
        a = sa_analysis.analyse(led.txns, led.statements, budgets=led.budgets, goals=led.goals)
        return sa_story.story_data(a, led.txns)

    def test_story_data(self):
        sd = self.data()
        self.assertEqual(sd["out"], "₹1.7 lakh")
        self.assertEqual(sd["in"], "₹3.6 lakh")
        self.assertIn("53 paise of every rupee", sd["lines"][0])
        self.assertIn("December", " ".join(sd["lines"]))       # the odd month out
        self.assertEqual(sd["cal"]["focus"], "2026-12-09")       # biggest non-rent day of the latest month
        self.assertEqual(sd["days"]["2026-12-07"]["t"], 2520)    # both Swiggy charges
        self.assertEqual(len(sd["leaks"]), 3)
        self.assertTrue(all(l["h"] and l["fig"] for l in sd["leaks"]))
        self.assertNotRegex(" ".join(l["h"] for l in sd["leaks"]), r"\d{4}-\d{2}-\d{2}")
        self.assertEqual(sd["whatif"]["sliders"][0]["id"], "Food & Dining")
        self.assertEqual(sd["whatif"]["target"]["name"], "Trip")
        self.assertTrue(any(t["id"] == "double_billed" for t in sd["whatif"]["toggles"]))
        self.assertEqual(sd["rings"][0]["name"], "Trip")

    def test_report_html_is_the_story(self):
        out_dir = self.tmp / "r"
        self.cli("report", "--out", out_dir, "--format", "html")
        page = (out_dir / "report.html").read_text(encoding="utf-8")
        for needle in ('id="story-data"', "renderStory(", 'id="st-cal"', "Where it went", "The details", "not financial"):
            self.assertIn(needle, page)
        self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))  # offline: no external fetches
        self.assertNotIn("https://", page)

    def test_dashboard_has_story_tab(self):
        self.cli("view")
        page = (self.ledger / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn('id="tab-story"', page)
        self.assertIn('["story","Story"]', page)
        self.assertIn("renderStory(D.story,money)", page)

    def test_round_two_fixes(self):
        sd = self.data()
        self.assertIn("₹80,083", " ".join(sd["lines"]))          # rounded, not cut off at ₹80,082
        _, rec = self.cli("ask", "recurring")
        bescom = [r for r in rec if r["category"] == "Utilities" and "Bescom" in r["merchant"].title()]
        self.assertTrue(bescom and all("price_change" not in r for r in bescom))  # metered bills aren't price changes
        _, food = self.cli("ask", "total", "--category", "food", "--month", "2026-12")
        self.assertEqual(food["readable"], "₹3,585.00")          # a spending category stays a spending figure
        _, inc = self.cli("ask", "total", "--category", "income")
        self.assertTrue(inc["readable"].startswith("money out"))  # a non-spending category shows both directions

    def test_theme_toggle_on_both_pages(self):
        out_dir = self.tmp / "r"
        self.cli("report", "--out", out_dir, "--format", "html")
        self.cli("view")
        for page in ((out_dir / "report.html"), (self.ledger / "dashboard.html")):
            text = page.read_text(encoding="utf-8")
            for needle in ('id="theme-toggle"', 'localStorage.getItem("sa-theme")', ':root[data-theme="light"]',
                           ':root[data-theme="dark"]'):
                self.assertIn(needle, text, f"{page.name}: {needle}")
        dash = (self.ledger / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("tab(startTab)", dash)      # opens on Story unless the viewer was elsewhere
        self.assertIn("function flushQ()", dash)  # search isn't lost when another filter changes

    def test_round_three_fixes(self):
        from datetime import date
        import sa_analysis
        self.assertEqual(sa_analysis.next_date(date(2026, 12, 2), "monthly", 31), date(2027, 1, 2))
        self.assertEqual(sa_analysis.next_date(date(2027, 1, 31), "monthly", 30), date(2027, 2, 28))
        self.assertEqual(sa_analysis.next_date(date(2026, 11, 20), "yearly", 365), date(2027, 11, 20))
        # a pinned answer follows the ledger after a fix
        self.cli("view", "--category", "food", "--month", "2026-12", "--title", "Am I on budget?", "--note", "t")
        _, rows = self.cli("ask", "search", "zomato", "--month", "2026-12")
        self.cli("set", rows["rows"][0]["id"], "--category", "Personal Care")
        state = json.loads((self.ledger / "view-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["focus"]["figure"]["readable"], "₹2,975.00")
        self.assertEqual(state["notes"][-1]["figure"]["readable"], "₹2,975.00")
        # phone chart and keyboard calendar
        out_dir = self.tmp / "r"
        self.cli("report", "--out", out_dir, "--format", "html")
        page = (out_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn('class="mchart-narrow"', page)
        self.assertIn('{ArrowUp:-1,ArrowDown:1,ArrowLeft:-7,ArrowRight:7}', page)
        # round four: snapshot line, one unit on the axis, theme-neutral caption, rows scroll into view
        self.assertIn("Snapshot made", page)
        self.assertIn(">0.5L<", page)
        self.assertNotIn(">50k<", page)
        self.assertIn("Stronger colour means a bigger spending day", page)
        self.cli("report", "--out", self.tmp / "r2", "--format", "md")
        self.assertIn("Snapshot made", (self.tmp / "r2" / "report.md").read_text(encoding="utf-8"))
        self.assertIn("function showRows()", (self.ledger / "dashboard.html").read_text(encoding="utf-8"))


    def test_v233_fixes(self):
        import os
        import stat
        out_dir = self.tmp / "rep"
        self.cli("report", "--out", out_dir)
        data = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
        subs = [i for i in data["insights"] if i["type"] == "subscriptions"][0]
        # a card charge seen only once is named but kept out of the monthly total
        self.assertIn("Seen only once so far, not counted", subs["insight"])
        self.assertNotIn("₹3,384", subs["insight"])
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(out_dir).st_mode), 0o700)
            for f in out_dir.iterdir():
                self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600, f.name)
            # a file left from an earlier run is tightened too
            os.chmod(out_dir / "report.md", 0o644)
            self.cli("report", "--out", out_dir, "--format", "md")
            self.assertEqual(stat.S_IMODE((out_dir / "report.md").stat().st_mode), 0o600)

    def test_security_review_fixes(self):
        from sa_core import safe_cell, script_json
        evil = self.tmp / "evil.json"
        evil.write_text(json.dumps({
            "statement": {"type": "bank", "account_last4": "4321", "currency": "inr</script><img onerror=x>",
                          "customer_id": "CUST99887766", "address": "1 Secret Street", "card_no": "4111111111111111"},
            "transactions": [
                {"date": "2026-11-02", "description": "</script><img src=x onerror=alert(2)> <!--<script>",
                 "amount": 100, "direction": "debit"},
                {"date": "2026-11-03", "description": "=HYPERLINK(1) card 4111-1111-1111-1111 on 2026-11-03",
                 "amount": 200, "direction": "debit"}]}), encoding="utf-8")
        ledger = self.tmp / "evil-ledger"
        _, out = run("--ledger", ledger, "import", evil)
        self.assertTrue(any("3-letter code" in p for p in out["problems"]))
        data = json.loads((ledger / "ledger.json").read_text(encoding="utf-8"))
        stmt = data["statements"][0]
        for k in ("customer_id", "address", "card_no"):
            self.assertNotIn(k, stmt)
        self.assertEqual(stmt["currency"], "INR")
        descs = [t["description"] for t in data["transactions"]]
        self.assertIn("card XXXX1111 on 2026-11-03", descs[1])  # dashed card masked, date kept
        rep = self.tmp / "evil-report"
        run("--ledger", ledger, "report", "--out", rep)
        run("--ledger", ledger, "view")
        for page in (rep / "report.html", ledger / "dashboard.html"):
            text = page.read_text(encoding="utf-8")
            self.assertNotIn("<img", text, page.name)
            self.assertNotIn("<!--<script>", text, page.name)
        self.assertNotIn("<", (rep / "report.md").read_text(encoding="utf-8"))
        csv_text = (rep / "transactions.csv").read_text(encoding="utf-8-sig")
        self.assertIn("'=HYPERLINK", csv_text)
        self.assertEqual(script_json("</script>\u2028&"), '"\\u003c/script\\u003e\\u2028\\u0026"')
        self.assertEqual([safe_cell(v) for v in ("-12.50", "+SUM(A1)", "@x", "ok")], ["-12.50", "'+SUM(A1)", "'@x", "ok"])
        # delete refuses a folder that isn't a ledger, and leaves other files alone
        other = self.tmp / "not-a-ledger"
        other.mkdir()
        (other / "keep.txt").write_text("x", encoding="utf-8")
        code, _ = run("--ledger", other, "ledger", "delete", "--yes")
        self.assertNotEqual(code, 0)
        self.assertTrue((other / "keep.txt").exists())
        (ledger / "mine.txt").write_text("x", encoding="utf-8")
        _, gone = run("--ledger", ledger, "ledger", "delete", "--yes")
        self.assertEqual(gone["kept"], ["mine.txt"])
        self.assertFalse((ledger / "ledger.json").exists())

    def test_xlsx_limits(self):
        import sa_ledger
        wide = self.tmp / "wide.xlsx"
        make_xlsx(wide, [["Date", "Narration", "Amount"], ["2026-11-01", "Tea", 50]])
        with zipfile.ZipFile(wide) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        sheet = parts["xl/worksheets/sheet1.xml"].decode()
        parts["xl/worksheets/sheet1.xml"] = sheet.replace(
            "</row>", '<c r="ZZZZZZZ1" t="inlineStr"><is><t>far</t></is></c></row>', 1).encode()
        with zipfile.ZipFile(wide, "w") as z:  # a far-right cell used to build a giant row
            for n, b in parts.items():
                z.writestr(n, b)
        rows = sa_ledger.xlsx_rows(wide)
        self.assertLess(len(rows[0]), 10)
        self.assertEqual(rows[1][1], "Tea")
        broken = self.tmp / "broken.xlsx"
        broken.write_bytes(b"PK\x03\x04 not really a zip")
        code, out = run("--ledger", self.tmp / "l2", "import", broken)
        self.assertTrue(any("could not read this .xlsx" in p for p in out["problems"]), out)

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
