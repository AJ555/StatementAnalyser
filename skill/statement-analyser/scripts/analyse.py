#!/usr/bin/env python3
"""StatementAnalyser: categorise statement transactions and find savings.

Reads transactions JSON (see references/schema.md), validates it, fills in
missing merchants and categories, and writes:

  <out>/analysis.json   machine-readable totals, recurring charges, fees, insights
  <out>/report.md       a readable summary for the user

Standard library only. Nothing is sent over the network.

Usage:
  python3 analyse.py transactions.json [more.json ...] --out ./statement-report
  python3 analyse.py transactions.json --check      # validate only
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

CATEGORIES = [
    "Food & Dining", "Groceries", "Shopping", "Transport", "Travel", "Utilities",
    "Subscriptions", "Housing", "Health", "Education", "Entertainment",
    "Personal Care", "Insurance", "EMI & Loans", "Investments", "Transfers",
    "Cash", "Fees & Charges", "Income", "Card Payment", "Other",
]
# Not counted as spending.
NON_SPEND = {"Income", "Card Payment", "Investments"}

# Order matters: first match wins. Patterns are matched against the
# lower-cased description + merchant.
KEYWORDS: list[tuple[str, list[str]]] = [
    ("Card Payment", [r"payment received", r"thank you for (your )?payment",
                      r"credit card payment", r"\bcc payment", r"autopay.*card",
                      r"card bill", r"bbps.*card"]),
    ("Fees & Charges", [r"\bfee\b", r"\bfees\b", r"charges?\b", r"\bgst\b", r"\bigst\b",
                        r"late payment", r"finance charge", r"interest debit",
                        r"\binterest charged", r"markup", r"surcharge", r"penalty",
                        r"min(imum)? bal", r"\bsms alert"]),
    ("Subscriptions", [r"netflix", r"spotify", r"prime ?video", r"amazon prime",
                       r"hotstar", r"jiocinema", r"youtube ?premium", r"google ?one",
                       r"icloud", r"apple\.com", r"itunes", r"openai", r"chatgpt",
                       r"anthropic", r"claude\.ai", r"adobe", r"microsoft ?365",
                       r"linkedin premium", r"\bgym\b", r"cult\.?fit", r"zee5",
                       r"sonyliv", r"audible", r"kindle unlimited", r"github",
                       r"notion", r"dropbox", r"canva"]),
    ("Food & Dining", [r"swiggy", r"zomato", r"restaurant", r"\bcafe\b", r"coffee",
                       r"starbucks", r"mcdonald", r"domino", r"pizza", r"kfc",
                       r"burger", r"bakery", r"eatery", r"dining", r"chaayos",
                       r"haldiram", r"eatsure"]),
    ("Groceries", [r"bigbasket", r"blinkit", r"zepto", r"instamart", r"dmart",
                   r"reliance (fresh|smart|retail)", r"more retail", r"spencer",
                   r"supermarket", r"grocer", r"walmart", r"tesco", r"costco",
                   r"kirana", r"nature'?s basket", r"jiomart"]),
    ("Transport", [r"\buber\b", r"\bola\b", r"rapido", r"metro", r"\bfuel",
                   r"petrol", r"diesel", r"hpcl", r"bpcl", r"iocl", r"indian oil",
                   r"shell", r"parking", r"fastag", r"\btoll", r"namma yatri"]),
    ("Travel", [r"indigo", r"air ?india", r"vistara", r"akasa", r"spicejet",
                r"airlines?", r"makemytrip", r"goibibo", r"cleartrip", r"yatra",
                r"booking\.com", r"airbnb", r"\bhotel", r"\boyo\b", r"irctc",
                r"redbus", r"expedia", r"agoda"]),
    ("Utilities", [r"electricity", r"bescom", r"tneb", r"msedcl", r"bses",
                   r"water (board|bill)", r"\bgas\b", r"broadband", r"airtel",
                   r"\bjio\b", r"vodafone", r"\bvi\b", r"recharge", r"\bdth\b",
                   r"tata ?play", r"act fibernet", r"bsnl", r"postpaid"]),
    ("Housing", [r"\brent\b", r"maintenance", r"society", r"nobroker",
                 r"home loan", r"property tax", r"mygate"]),
    ("Health", [r"pharma", r"apollo", r"\b1mg\b", r"pharmeasy", r"netmeds",
                r"hospital", r"clinic", r"diagnostic", r"medical", r"chemist",
                r"practo", r"\blab\b"]),
    ("Education", [r"school", r"college", r"universit", r"udemy", r"coursera",
                   r"tuition", r"byju", r"unacademy", r"\bbooks?\b", r"exam fee"]),
    ("Entertainment", [r"bookmyshow", r"\bpvr\b", r"inox", r"cinema", r"steam",
                       r"playstation", r"xbox", r"district"]),
    ("Personal Care", [r"salon", r"\bspa\b", r"urban ?company", r"parlour"]),
    ("Insurance", [r"\blic\b", r"insurance", r"policy ?bazaar", r"premium"]),
    ("EMI & Loans", [r"\bemi\b", r"loan", r"bajaj fin", r"\bnach\b.*(fin|loan)"]),
    ("Investments", [r"\bsip\b", r"mutual fund", r"zerodha", r"groww", r"upstox",
                     r"\bkuvera\b", r"\bnps\b", r"\bppf\b", r"fixed deposit",
                     r"\bfd\b", r"\brd\b", r"indian clearing corp"]),
    ("Shopping", [r"amazon", r"flipkart", r"myntra", r"ajio", r"nykaa",
                  r"meesho", r"tata ?cliq", r"croma", r"reliance digital",
                  r"decathlon", r"ikea", r"\bh&m\b", r"zara", r"lifestyle",
                  r"shoppers stop", r"pantaloons", r"westside"]),
    ("Cash", [r"\batm\b", r"cash withdrawal", r"\bnwd\b", r"\bawd\b"]),
    ("Transfers", [r"\bupi\b", r"\bneft\b", r"\bimps\b", r"\brtgs\b",
                   r"transfer", r"paytm", r"phonepe", r"gpay", r"google pay"]),
]
CREDIT_INCOME = [r"salary", r"\bsal\b", r"payroll", r"interest (credit|paid)",
                 r"\bint\.? ?pd", r"dividend", r"refund", r"reversal", r"cashback",
                 r"rev\b"]

REFUND = re.compile(r"refund|reversal|reversed|cashback|cash back|\brev\b|chargeback", re.I)

GENERIC_TOKENS = {
    "upi", "neft", "imps", "rtgs", "pos", "ecom", "pur", "purchase", "txn",
    "payment", "pay", "debit", "credit", "card", "visa", "mastercard", "rupay",
    "ach", "nach", "bil", "bill", "onl", "online", "ref", "to", "from", "by",
    "the", "ltd", "pvt", "private", "limited", "india", "in", "www", "com",
    "co", "inc", "llc", "mb", "ib", "si", "autopay", "mandate", "xxxx",
    "subscription", "bill", "purchase", "trip", "tickets", "internet",
    "membership", "order", "charges", "withdrawal", "payments", "services",
    "bangalore", "bengaluru", "mumbai", "delhi", "new", "chennai", "hyderabad",
    "pune", "kolkata", "gurgaon", "gurugram", "noida",
}


# ---------------------------------------------------------------- helpers --

def mask_digits(text: str) -> str:
    """Mask runs of 8+ digits to XXXX + last 4 (account, card, UPI refs)."""
    return re.sub(r"\d{8,}", lambda m: "XXXX" + m.group(0)[-4:], text)


def parse_amount(value) -> float:
    if isinstance(value, (int, float)):
        return abs(float(value))
    s = str(value).strip()
    s = re.sub(r"(?i)\b(cr|dr|inr|rs\.?|usd|eur|gbp)\b", "", s)
    s = re.sub(r"[^\d.\-]", "", s)
    if not s or s in {"-", "."}:
        raise ValueError(f"not a number: {value!r}")
    return abs(float(s))


DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y",
                "%d %b %Y", "%d %b %y", "%d-%b-%Y", "%d-%b-%y", "%b %d, %Y",
                "%d.%m.%Y", "%m/%d/%Y"]


def parse_date(value: str) -> date:
    s = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date: {value!r}")


def derive_merchant(description: str) -> str:
    text = re.sub(r"(?i)\.(com|in|co|net|org)\b", "", mask_digits(description))
    # UPI narrations: UPI-<NAME>-<vpa>@<bank>-... take the name part.
    m = re.match(r"(?i)\s*upi[-/ ]+([^-/@]+)", text)
    if m and not re.fullmatch(r"[\dX ]+", m.group(1)):
        cand = m.group(1)
    else:
        cand = text
    tokens = re.split(r"[\s\-/*_|:,#@]+", cand)
    keep = []
    for t in tokens:
        tl = t.lower().strip(".")
        if not tl or tl in GENERIC_TOKENS or re.search(r"\d", tl) or len(tl) < 2:
            continue
        keep.append(t.strip("."))
        if len(keep) == 3:
            break
    name = " ".join(keep) or description[:24]
    return name.title() if name.isupper() or name.islower() else name


def norm_key(merchant: str) -> str:
    return re.sub(r"[^a-z]", "", merchant.lower())[:20] or merchant.lower()


def categorise(desc: str, merchant: str, direction: str) -> str:
    hay = f"{desc} {merchant}".lower()
    if direction == "credit":
        if any(re.search(p, hay) for p in CREDIT_INCOME):
            return "Income"
        for pat in dict(KEYWORDS)["Card Payment"]:
            if re.search(pat, hay):
                return "Card Payment"
        return "Income"
    for cat, pats in KEYWORDS:
        if any(re.search(p, hay) for p in pats):
            return cat
    return "Other"


def money(x: float, cur: str) -> str:
    sym = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(cur, cur + " ")
    sign = "-" if x < 0 else ""
    x = abs(x)
    if cur == "INR":  # Indian grouping: 1,23,456.78
        whole, frac = f"{x:.2f}".split(".")
        head, tail = whole[:-3], whole[-3:]
        if head:
            head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
            whole = f"{head},{tail}"
        return f"{sign}{sym}{whole}.{frac}"
    return f"{sign}{sym}{x:,.2f}"


# ------------------------------------------------------------- validation --

def load_and_validate(paths: list[Path]) -> tuple[dict, list[dict], list[str]]:
    """Load one or more transaction files. Returns (meta, txns, problems)."""
    problems: list[str] = []
    txns: list[dict] = []
    metas: list[dict] = []
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            problems.append(f"{path.name}: cannot read JSON ({e})")
            continue
        meta = dict(data.get("statement") or {})
        if meta.get("type") not in {"bank", "credit_card"}:
            problems.append(f"{path.name}: statement.type should be 'bank' or 'credit_card' (got {meta.get('type')!r}); assuming 'bank'")
            meta["type"] = "bank"
        if not meta.get("currency"):
            problems.append(f"{path.name}: statement.currency missing; assuming INR")
            meta["currency"] = "INR"
        if meta.get("account_last4"):
            meta["account_last4"] = re.sub(r"\D", "", str(meta["account_last4"]))[-4:]
        meta["source_file"] = path.name
        metas.append(meta)
        rows = data.get("transactions")
        if not isinstance(rows, list) or not rows:
            problems.append(f"{path.name}: no transactions found")
            continue
        for i, row in enumerate(rows, 1):
            try:
                d = parse_date(row["date"])
                amt = parse_amount(row["amount"])
                direction = str(row["direction"]).lower().strip()
                if direction in {"dr", "withdrawal", "out"}:
                    direction = "debit"
                if direction in {"cr", "deposit", "in"}:
                    direction = "credit"
                if direction not in {"debit", "credit"}:
                    raise ValueError(f"direction must be debit or credit, got {row['direction']!r}")
                desc = mask_digits(str(row.get("description") or "").strip())
                if not desc:
                    raise ValueError("empty description")
            except (KeyError, ValueError, TypeError) as e:
                problems.append(f"{path.name} row {i}: skipped ({e})")
                continue
            merchant = str(row.get("merchant") or "").strip() or derive_merchant(desc)
            cat = row.get("category")
            if cat not in CATEGORIES:
                if cat:
                    problems.append(f"{path.name} row {i}: unknown category {cat!r}, recategorised")
                cat = categorise(desc, merchant, direction)
            txns.append({
                "date": d.isoformat(), "description": desc, "merchant": mask_digits(merchant),
                "amount": round(amt, 2), "direction": direction, "category": cat,
                "balance": row.get("balance"), "currency": meta["currency"],
                "statement_type": meta["type"], "source_file": path.name,
            })
    currencies = {m["currency"] for m in metas}
    if len(currencies) > 1:
        problems.append(f"statements use different currencies {sorted(currencies)}; totals are per currency only for the first one")
    meta = {
        "statements": metas,
        "currency": metas[0]["currency"] if metas else "INR",
    }
    # Reconciliation per bank statement.
    for m in metas:
        ob, cb = m.get("opening_balance"), m.get("closing_balance")
        if m["type"] == "bank" and ob is not None and cb is not None:
            rows = [t for t in txns if t["source_file"] == m["source_file"]]
            net = sum(t["amount"] if t["direction"] == "credit" else -t["amount"] for t in rows)
            try:
                ob_f = float(str(ob).replace(",", ""))
                cb_f = float(str(cb).replace(",", ""))
            except ValueError:
                continue
            diff = round(ob_f + net - cb_f, 2)
            m["reconciliation_gap"] = diff
            if abs(diff) > 1:
                problems.append(f"{m['source_file']}: opening + credits - debits differs from closing balance by {diff:,.2f}; some rows may be missing or misread")
    txns.sort(key=lambda t: t["date"])
    return meta, txns, problems


# --------------------------------------------------------------- analysis --

def find_recurring(debits: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in debits:
        groups[norm_key(t["merchant"])].append(t)
    out = []
    for key, rows in groups.items():
        months = sorted({r["date"][:7] for r in rows})
        amts = [r["amount"] for r in rows]
        is_sub_cat = rows[0]["category"] == "Subscriptions"
        similar = len(amts) >= 2 and (max(amts) - min(amts)) <= 0.1 * max(amts)
        if (len(months) >= 2 and similar) or is_sub_cat:
            typical = statistics.median(amts)
            out.append({
                "merchant": rows[0]["merchant"], "category": rows[0]["category"],
                "occurrences": len(rows), "months_seen": months,
                "typical_amount": round(typical, 2),
                "estimated_monthly": round(typical * (len(rows) / max(len(months), 1)), 2),
            })
    out.sort(key=lambda r: -r["estimated_monthly"])
    return out


def build_insights(by_cat: dict, recurring: list, fees: list, total_spend: float,
                   months: int, cur: str, debits: list[dict]) -> list[dict]:
    ins = []
    def add(kind, text, est):
        ins.append({"type": kind, "insight": text, "estimated_monthly_saving": round(est, 2)})

    fee_total = sum(f["amount"] for f in fees)
    if fee_total:
        add("fees", f"You paid {money(fee_total, cur)} in fees, charges or interest. "
                     "Most bank and card fees can be avoided (autopay the full card bill, keep the minimum balance) "
                     "or waived by asking the bank.", fee_total / months)
    subs = [r for r in recurring if r["category"] == "Subscriptions"]
    if subs:
        sub_total = sum(r["estimated_monthly"] for r in subs)
        names = ", ".join(r["merchant"] for r in subs[:6])
        add("subscriptions", f"{len(subs)} subscription(s) cost about {money(sub_total, cur)} a month ({names}). "
                              "Cancel any you no longer use, or switch to annual or family plans.", sub_total * 0.3)
    food = by_cat.get("Food & Dining", 0)
    if total_spend and food / total_spend > 0.15:
        add("food", f"Food delivery and dining is {food / total_spend:.0%} of spending "
                    f"({money(food / months, cur)} a month). Cutting a quarter of orders would save about "
                    f"{money(food * 0.25 / months, cur)} a month.", food * 0.25 / months)
    shop = by_cat.get("Shopping", 0)
    if total_spend and shop / total_spend > 0.2:
        add("shopping", f"Shopping is {shop / total_spend:.0%} of spending. A 48-hour wait before non-essential "
                        "purchases typically trims 10–20%.", shop * 0.15 / months)
    trans = by_cat.get("Transport", 0)
    if total_spend and trans / total_spend > 0.12:
        add("transport", f"Transport is {trans / total_spend:.0%} of spending ({money(trans / months, cur)} a month). "
                         "Check whether a monthly pass, pooling or fewer short cab rides would help.", trans * 0.15 / months)
    cash = by_cat.get("Cash", 0)
    if total_spend and cash / total_spend > 0.1:
        add("cash", f"{money(cash, cur)} went out as cash, which can't be tracked. Paying by card or UPI shows where it goes.", 0)
    other = by_cat.get("Other", 0) + by_cat.get("Transfers", 0)
    if total_spend and other / total_spend > 0.25:
        add("uncategorised", f"{other / total_spend:.0%} of spending is transfers or uncategorised. "
                             "Labelling the large ones (rent, help, splits) will make the advice sharper.", 0)
    big = sorted(debits, key=lambda t: -t["amount"])[:3]
    if big and total_spend and big[0]["amount"] > 0.2 * total_spend and big[0]["category"] not in {"Housing", "EMI & Loans"}:
        add("large", f"One payment, {big[0]['merchant']} for {money(big[0]['amount'], cur)} on {big[0]['date']}, "
                     f"is {big[0]['amount'] / total_spend:.0%} of spending. Check it was expected.", 0)
    ins.sort(key=lambda i: -i["estimated_monthly_saving"])
    return ins


def analyse(meta: dict, txns: list[dict]) -> dict:
    cur = meta["currency"]
    txns = [t for t in txns if t["currency"] == cur]
    debits = [t for t in txns if t["direction"] == "debit" and t["category"] not in NON_SPEND]
    credits = [t for t in txns if t["direction"] == "credit"]
    refunds = [t for t in credits if t["category"] == "Income" and REFUND.search(t["description"])]
    gross_spend = sum(t["amount"] for t in debits)
    total_refunds = sum(t["amount"] for t in refunds)
    total_spend = gross_spend - total_refunds  # refunds and cashback reduce spending, not income
    total_in = sum(t["amount"] for t in credits if t["category"] == "Income" and t not in refunds)
    month_keys = sorted({t["date"][:7] for t in txns}) or ["n/a"]
    months = max(len(month_keys), 1)

    by_cat: dict[str, float] = defaultdict(float)
    for t in debits:
        by_cat[t["category"]] += t["amount"]
    by_month: dict[str, dict] = {m: {"spend": 0.0, "income": 0.0} for m in month_keys}
    for t in txns:
        m = t["date"][:7]
        if t in debits:
            by_month[m]["spend"] += t["amount"]
        elif t in refunds:
            by_month[m]["spend"] -= t["amount"]
        elif t["direction"] == "credit" and t["category"] == "Income":
            by_month[m]["income"] += t["amount"]
    by_merchant: dict[str, dict] = {}
    for t in debits:
        k = norm_key(t["merchant"])
        e = by_merchant.setdefault(k, {"merchant": t["merchant"], "total": 0.0, "count": 0, "category": t["category"]})
        e["total"] += t["amount"]
        e["count"] += 1
    top_merchants = sorted(by_merchant.values(), key=lambda e: -e["total"])[:10]
    fees = [t for t in debits if t["category"] == "Fees & Charges"]
    recurring = find_recurring(debits)
    insights = build_insights(by_cat, recurring, fees, total_spend, months, cur, debits)

    return {
        "currency": cur,
        "statements": meta["statements"],
        "period": {"from": txns[0]["date"] if txns else None, "to": txns[-1]["date"] if txns else None,
                   "months": month_keys},
        "totals": {
            "spend": round(total_spend, 2), "gross_spend": round(gross_spend, 2),
            "refunds": round(total_refunds, 2), "income": round(total_in, 2),
            "net": round(total_in - total_spend, 2),
            "savings_rate": round((total_in - total_spend) / total_in, 4) if total_in else None,
            "transactions": len(txns), "spend_transactions": len(debits),
        },
        "by_category": [{"category": c, "total": round(v, 2), "share": round(v / gross_spend, 4) if gross_spend else 0}
                        for c, v in sorted(by_cat.items(), key=lambda kv: -kv[1])],
        "by_month": [{"month": m, "spend": round(v["spend"], 2), "income": round(v["income"], 2)} for m, v in by_month.items()],
        "top_merchants": [dict(e, total=round(e["total"], 2)) for e in top_merchants],
        "recurring": recurring,
        "fees": [{"date": f["date"], "description": f["description"], "amount": f["amount"]} for f in fees],
        "insights": insights,
        "potential_monthly_saving": round(sum(i["estimated_monthly_saving"] for i in insights), 2),
        "transactions": txns,
    }


def render_report(a: dict, problems: list[str]) -> str:
    cur = a["currency"]
    t = a["totals"]
    L = []
    srcs = ", ".join(
        f"{s.get('institution') or s['type'].replace('_', ' ')}"
        + (f" ••{s['account_last4']}" if s.get("account_last4") else "")
        for s in a["statements"])
    L.append("# Statement analysis\n")
    L.append(f"**Statements:** {srcs}  ")
    L.append(f"**Period:** {a['period']['from']} to {a['period']['to']}  ")
    L.append(f"**Spent:** {money(t['spend'], cur)} across {t['spend_transactions']} transactions  ")
    if t.get("refunds"):
        L.append(f"**Refunds and cashback:** {money(t['refunds'], cur)} (already taken off spending)  ")
    if t["income"]:
        rate = f" (savings rate {t['savings_rate']:.0%})" if t["savings_rate"] is not None else ""
        L.append(f"**Money in:** {money(t['income'], cur)}, net {money(t['net'], cur)}{rate}  ")
    if a["potential_monthly_saving"]:
        L.append(f"**Possible saving:** about {money(a['potential_monthly_saving'], cur)} a month\n")
    L.append("\n## Where the money went (before refunds)\n")
    L.append("| Category | Amount | Share |\n| --- | ---: | ---: |")
    for c in a["by_category"]:
        L.append(f"| {c['category']} | {money(c['total'], cur)} | {c['share']:.0%} |")
    if len(a["by_month"]) > 1:
        L.append("\n## By month\n")
        L.append("| Month | Spent | Money in |\n| --- | ---: | ---: |")
        for m in a["by_month"]:
            L.append(f"| {m['month']} | {money(m['spend'], cur)} | {money(m['income'], cur)} |")
    L.append("\n## Top merchants\n")
    L.append("| Merchant | Category | Times | Total |\n| --- | --- | ---: | ---: |")
    for m in a["top_merchants"]:
        L.append(f"| {m['merchant']} | {m['category']} | {m['count']} | {money(m['total'], cur)} |")
    if a["recurring"]:
        L.append("\n## Recurring charges\n")
        L.append("| Merchant | Category | Typical | Per month |\n| --- | --- | ---: | ---: |")
        for r in a["recurring"]:
            L.append(f"| {r['merchant']} | {r['category']} | {money(r['typical_amount'], cur)} | {money(r['estimated_monthly'], cur)} |")
    if a["fees"]:
        L.append("\n## Fees and charges\n")
        for f in a["fees"]:
            L.append(f"- {f['date']}: {f['description']} ({money(f['amount'], cur)})")
    if a["insights"]:
        L.append("\n## Ways to save\n")
        for i, s in enumerate(a["insights"], 1):
            est = f" Saves about {money(s['estimated_monthly_saving'], cur)} a month." if s["estimated_monthly_saving"] else ""
            L.append(f"{i}. {s['insight']}{est}")
    if problems:
        L.append("\n## Data checks\n")
        for p in problems:
            L.append(f"- {p}")
    L.append("\n---\n_Estimates are based only on these statements and are not financial advice._")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", type=Path, help="transactions JSON file(s)")
    ap.add_argument("--out", type=Path, default=Path("statement-report"), help="output folder")
    ap.add_argument("--check", action="store_true", help="validate only, print problems")
    args = ap.parse_args(argv)

    meta, txns, problems = load_and_validate(args.inputs)
    if args.check or not txns:
        print(json.dumps({"valid_transactions": len(txns), "problems": problems}, indent=2, ensure_ascii=False))
        return 0 if txns else 1
    result = analyse(meta, txns)
    result["problems"] = problems
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "analysis.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    (args.out / "report.md").write_text(render_report(result, problems), encoding="utf-8")
    summary = {k: result[k] for k in ("currency", "period", "totals", "potential_monthly_saving")}
    summary["top_categories"] = result["by_category"][:5]
    summary["insights"] = [i["insight"] for i in result["insights"]]
    summary["problems"] = problems
    summary["written"] = [str(args.out / "analysis.json"), str(args.out / "report.md")]
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
