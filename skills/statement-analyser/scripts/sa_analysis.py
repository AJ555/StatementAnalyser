"""Analysis over ledger transactions. Pure functions, standard library only."""
from __future__ import annotations

import calendar
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

from sa_core import NON_SPEND, REFUND, money, norm_key, refund_category, region

DISCRETIONARY = {"Food & Dining", "Shopping", "Entertainment", "Travel", "Personal Care"}
VARIABLE_BILLS = {"Utilities", "Housing", "Insurance", "EMI & Loans", "Education", "Subscriptions"}
CADENCES = [  # (name, min days, max days, charges per month)
    ("weekly", 5, 9, 52 / 12), ("fortnightly", 12, 17, 26 / 12), ("monthly", 25, 35, 1.0),
    ("every 2 months", 55, 70, 0.5), ("quarterly", 80, 100, 1 / 3),
    ("half-yearly", 170, 200, 1 / 6), ("yearly", 330, 400, 1 / 12),
]


# ------------------------------------------------------------ row helpers --

def d(t) -> date:
    return date.fromisoformat(t["date"])


def is_spend(t) -> bool:
    return t["direction"] == "debit" and t["category"] not in NON_SPEND


def is_refund(t) -> bool:
    if t["direction"] != "credit":
        return False
    if t["category"] not in NON_SPEND:
        return True  # a credit labelled with a spending category is money back
    return t["category"] == "Income" and bool(REFUND.search(t["description"]))


def refund_cat(t) -> str:
    return t["category"] if t["category"] not in NON_SPEND else refund_category(t["description"], t["merchant"])


def is_income(t) -> bool:
    return t["direction"] == "credit" and t["category"] == "Income" and not is_refund(t)


def signed_spend(t) -> float:
    """Contribution to net spending: debits add, refunds subtract."""
    if is_spend(t):
        return t["amount"]
    if is_refund(t):
        return -t["amount"]
    return 0.0


def spend_cat(t) -> str:
    return refund_cat(t) if is_refund(t) else t["category"]


def r2(x) -> float:
    return round(x + 0.0, 2)


# --------------------------------------------------------------- coverage --

def month_coverage(statements: list, txns: list) -> dict:
    """Days of each month covered by at least one statement period."""
    covered = defaultdict(set)
    spans = []
    for s in statements:
        try:
            spans.append((date.fromisoformat(s["period_start"]), date.fromisoformat(s["period_end"])))
        except (KeyError, TypeError, ValueError):
            continue
    if not spans and txns:
        spans = [(min(d(t) for t in txns), max(d(t) for t in txns))]
    for a, b in spans:
        day = a
        while day <= b:
            covered[day.strftime("%Y-%m")].add(day.day)
            day += timedelta(days=1)
    return covered


def complete_months(statements, txns) -> set:
    out = set()
    for m, days in month_coverage(statements, txns).items():
        y, mo = map(int, m.split("-"))
        if len(days) >= calendar.monthrange(y, mo)[1] - 2:
            out.add(m)
    return out


# --------------------------------------------------------------- recurring --

MONTH_STEPS = {"monthly": 1, "every 2 months": 2, "quarterly": 3, "half-yearly": 6, "yearly": 12}


def next_date(last: date, cadence: str, interval: float) -> date:
    """Next charge: calendar months for monthly-style cadences (2 Nov -> 2 Dec), days otherwise."""
    step = MONTH_STEPS.get(cadence)
    if not step:
        return last + timedelta(days=int(round(interval)))
    m = last.month - 1 + step
    y, m = last.year + m // 12, m % 12 + 1
    return date(y, m, min(last.day, calendar.monthrange(y, m)[1]))


def find_recurring(rows: list, as_of: date) -> list:
    """rows: spend debits across all history in one currency."""
    groups = defaultdict(list)
    for t in rows:
        groups[(norm_key(t["merchant"]), t["account"])].append(t)
    out = []
    for (key, _acct), g in groups.items():
        g.sort(key=lambda t: t["date"])
        amts = [t["amount"] for t in g]
        cat = Counter(t["category"] for t in g).most_common(1)[0][0]
        tol = 0.25 if cat in VARIABLE_BILLS else 0.10
        entry = None
        if len(g) >= 2:
            gaps = [(d(b) - d(a)).days for a, b in zip(g, g[1:])]
            med = statistics.median(gaps)
            spread = (max(amts) - min(amts)) / max(amts) if max(amts) else 0
            cadence = next((c for c in CADENCES if c[1] <= med <= c[2]), None)
            months = {t["date"][:7] for t in g}
            if cadence and spread <= tol and (len(months) >= 2 or cadence[0] in {"weekly", "fortnightly"}):
                typical = statistics.median(amts)
                entry = {"cadence": cadence[0], "per_month": cadence[3], "typical": typical,
                         "interval": med}
            elif cat == "Subscriptions":
                entry = {"cadence": "irregular", "per_month": len(g) / max(len(months), 1),
                         "typical": statistics.median(amts), "interval": med}
        elif cat == "Subscriptions":
            entry = {"cadence": "seen once", "per_month": 1.0, "typical": amts[0], "interval": 30}
        if not entry:
            continue
        last = g[-1]
        if len(g) >= 2 and entry["cadence"] not in {"irregular"} and g[-2]["amount"] and \
                abs(last["amount"] - g[-2]["amount"]) / g[-2]["amount"] > 0.05 and cat not in {"Utilities"}:
            entry["typical"] = last["amount"]  # price changed: cost going forward
        rec = {
            "merchant": last["merchant"], "category": cat, "account": last["account_label"],
            "cadence": entry["cadence"], "occurrences": len(g),
            "first_seen": g[0]["date"], "last_seen": last["date"],
            "typical_amount": r2(entry["typical"]), "last_amount": last["amount"],
            "monthly_cost": r2(entry["typical"] * entry["per_month"]),
            "annual_cost": r2(entry["typical"] * entry["per_month"] * 12),
            "next_expected": next_date(d(last), entry["cadence"], entry["interval"]).isoformat()
            if entry["cadence"] not in {"seen once", "irregular"} else None,
            "status": "active",
        }
        if len(g) >= 2 and cat != "Utilities":  # metered bills vary every month; that isn't a price change
            prev = g[-2]["amount"]
            if prev and abs(last["amount"] - prev) / prev > 0.05:
                rec["price_change"] = {"from": prev, "to": last["amount"],
                                       "pct": round((last["amount"] - prev) / prev, 4)}
        if entry["cadence"] not in {"seen once", "irregular"} and \
                (as_of - d(last)).days > 1.6 * entry["interval"] + 3:
            rec["status"] = "maybe stopped"
        out.append(rec)
    # Same merchant billed on more than one account.
    by_name = defaultdict(list)
    for r in out:
        by_name[norm_key(r["merchant"])].append(r)
    for rs in by_name.values():
        if len(rs) > 1:
            for r in rs:
                r["also_on"] = sorted({x["account"] for x in rs if x is not r})
    out.sort(key=lambda r: (r["status"] != "active", -r["monthly_cost"]))
    return out


# ------------------------------------------------------ anomalies & dups --

def find_anomalies(period_rows: list, history: list, avg_month: float, recurring_keys: set) -> list:
    by_cat = defaultdict(list)
    for t in history:
        by_cat[t["category"]].append(t)
    first_seen = {}
    for t in sorted(history, key=lambda t: t["date"]):
        first_seen.setdefault(norm_key(t["merchant"]), t["date"])
    hist_start = min((t["date"] for t in history), default=None)
    settle = (date.fromisoformat(hist_start) + timedelta(days=31)).isoformat() if hist_start else None
    out = []
    floor = max(avg_month * 0.02, 1)
    for t in period_rows:
        if t["category"] in {"Housing", "EMI & Loans", "Insurance"} or norm_key(t["merchant"]) in recurring_keys:
            continue
        others = [x["amount"] for x in by_cat[t["category"]] if x is not t]
        reason = None
        if len(others) >= 3:
            med = statistics.median(others)
            if t["amount"] > 3 * med and t["amount"] >= floor:
                reason = f"{t['amount'] / med:.1f}× your usual {t['category']} payment"
        if not reason and avg_month and t["amount"] >= 0.08 * avg_month \
                and first_seen.get(norm_key(t["merchant"])) == t["date"] \
                and settle and t["date"] >= settle:
            reason = "large payment to a new merchant"
        if reason:
            out.append({"date": t["date"], "merchant": t["merchant"], "category": t["category"],
                        "amount": t["amount"], "account": t["account_label"], "reason": reason, "id": t["id"]})
    out.sort(key=lambda a: -a["amount"])
    return out[:10]


def find_duplicates(rows: list) -> list:
    rows = sorted([t for t in rows if t["category"] not in {"Cash", "Transfers"}], key=lambda t: t["date"])
    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if (d(b) - d(a)).days > 2:
                break
            if a["account"] == b["account"] and a["amount"] == b["amount"] and \
                    norm_key(a["merchant"]) == norm_key(b["merchant"]):
                out.append({"merchant": a["merchant"], "amount": a["amount"],
                            "dates": [a["date"], b["date"]], "account": a["account_label"],
                            "ids": [a["id"], b["id"]]})
    return out


# -------------------------------------------------------------------- fees --

FEE_TYPES = [
    ("Interest & finance charges", r"finance charge|interest|\bovd\b|overdraft"),
    ("Late payment fees", r"late"),
    ("Forex markup", r"markup|foreign|forex|cross ?currency|fx fee"),
    ("Minimum balance penalty", r"min(imum)? ?bal|non[- ]maint"),
    ("Annual & joining fees", r"annual|joining|renewal|membership fee"),
    ("Bounce & return charges", r"bounce|return|dishono"),
    ("Tax on fees", r"\b(i|c|s)?gst\b|service tax|vat"),
    ("SMS & card charges", r"sms|debit card|atm|card fee|replacement"),
]


def fee_type(desc: str) -> str:
    low = desc.lower()
    for name, pat in FEE_TYPES:
        if re.search(pat, low):
            return name
    return "Other bank charges"


# --------------------------------------------------------------------- tax --

TAX_RULES = [  # India, old tax regime deductions. (section, label, pattern, limit note)
    ("80C", "Life insurance premium", r"\blic\b|life insurance|term (plan|insurance)|max life|hdfc life|icici pru|sbi life", "80C limit ₹1.5 lakh in total"),
    ("80C", "PPF / ELSS / NSC / SSY", r"\bppf\b|\belss\b|tax ?saver|\bnsc\b|sukanya|\bssy\b", "80C limit ₹1.5 lakh in total"),
    ("80C", "Children's tuition fees", r"tuition|school fee|school", "80C, tuition part only, up to 2 children"),
    ("80CCD(1B)", "NPS contribution", r"\bnps\b|national pension", "extra ₹50,000 over 80C"),
    ("80D", "Health insurance premium", r"health insurance|mediclaim|star health|niva bupa|care health|hdfc ergo|aditya birla health|manipal cigna|health premium", "₹25,000 (₹50,000 for senior citizens); more for parents"),
    ("80D", "Preventive health check-up", r"health ?check|full body|preventive", "up to ₹5,000 within the 80D limit"),
    ("24(b)", "Home loan EMI (interest part)", r"home loan|housing loan|hdfc ltd|lic housing|pnb housing", "interest up to ₹2 lakh for a self-occupied home; principal counts under 80C"),
    ("HRA / 80GG", "Rent paid", r"\brent\b|landlord|nobroker|house rent", "HRA exemption if salaried with HRA, else 80GG; keep rent receipts, landlord PAN if rent > ₹1 lakh a year"),
    ("80E", "Education loan", r"education loan|student loan|credila|avanse", "interest is deductible, no upper limit, 8 years"),
    ("80G", "Donations", r"donation|charity|pm ?cares|relief fund|\bngo\b|foundation|\bcry\b|giveindia|ketto|milaap", "50% or 100% depending on the charity; cash over ₹2,000 not allowed"),
]
INTEREST_INCOME = re.compile(r"interest (credit|paid)|\bint\.? ?pd|savings interest|sb int", re.I)


def tax_hints(txns: list, fy_start: date) -> dict:
    fy_end = date(fy_start.year + 1, 3, 31)
    rows = [t for t in txns if fy_start <= d(t) <= fy_end]
    found = []
    for section, label, pat, note in TAX_RULES:
        hits = [t for t in rows if t["direction"] == "debit" and re.search(pat, f"{t['description']} {t['merchant']}".lower())]
        if hits:
            found.append({"section": section, "item": label, "total": r2(sum(t["amount"] for t in hits)),
                          "count": len(hits), "note": note,
                          "examples": [{"date": t["date"], "description": t["description"], "amount": t["amount"]} for t in hits[:5]]})
    interest = [t for t in rows if t["direction"] == "credit" and INTEREST_INCOME.search(t["description"])]
    if interest:
        found.append({"section": "80TTA / 80TTB", "item": "Savings account interest received",
                      "total": r2(sum(t["amount"] for t in interest)), "count": len(interest),
                      "note": "deduction up to ₹10,000 (₹50,000 for senior citizens); it is still taxable income to declare",
                      "examples": []})
    return {"financial_year": f"FY{fy_start.year}-{str(fy_start.year + 1)[2:]}",
            "items": found,
            "caveat": ("Most of these deductions apply only under the old tax regime. Limits shown are as last "
                       "known and change with each budget. This is a checklist to discuss with a tax "
                       "professional, not tax advice.")}


def fy_start_for(day: date) -> date:
    return date(day.year if day.month >= 4 else day.year - 1, 4, 1)


# ----------------------------------------------------------------- main --

def analyse(txns: list, statements: list, budgets=None, goals=None, currency=None,
            start=None, end=None, as_of=None, fy=None) -> dict:
    budgets, goals = budgets or {}, goals or []
    if not txns:
        raise ValueError("no transactions to analyse")
    counts = Counter(t["currency"] for t in txns)
    cur = currency or counts.most_common(1)[0][0]
    hist = sorted([t for t in txns if t["currency"] == cur], key=lambda t: t["date"])
    if not hist:
        raise ValueError(f"no transactions in {cur}")
    stmts = [s for s in statements if s.get("currency", cur) == cur]
    as_of = as_of or d(hist[-1])
    sel = [t for t in hist if (not start or d(t) >= start) and (not end or d(t) <= end)]
    if not sel:
        raise ValueError("no transactions in the chosen period")
    reg = region(cur)
    complete = complete_months(stmts, hist)

    # ---- monthly table over full history (for baselines)
    months_all = sorted({t["date"][:7] for t in hist})
    monthly = {m: {"spend": 0.0, "gross": 0.0, "refunds": 0.0, "income": 0.0} for m in months_all}
    cat_month = defaultdict(lambda: defaultdict(float))
    for t in hist:
        m = monthly[t["date"][:7]]
        if is_spend(t):
            m["gross"] += t["amount"]
        elif is_refund(t):
            m["refunds"] += t["amount"]
        elif is_income(t):
            m["income"] += t["amount"]
        if is_spend(t) or is_refund(t):
            cat_month[t["date"][:7]][spend_cat(t)] += signed_spend(t)
    for m in monthly.values():
        m["spend"] = m["gross"] - m["refunds"]
    base_months = [m for m in months_all if m in complete][-6:] or months_all[-6:]
    avg = lambda key: statistics.mean(monthly[m][key] for m in base_months) if base_months else 0.0
    avg_spend, avg_income = avg("spend"), avg("income")
    avg_surplus = avg_income - avg_spend
    avg_by_cat = defaultdict(float)
    for m in base_months:
        for c, v in cat_month[m].items():
            avg_by_cat[c] += v / len(base_months)

    # ---- selected period totals
    spend_rows = [t for t in sel if is_spend(t)]
    refunds = [t for t in sel if is_refund(t)]
    income_rows = [t for t in sel if is_income(t)]
    gross = sum(t["amount"] for t in spend_rows)
    total_refunds = sum(t["amount"] for t in refunds)
    spend = gross - total_refunds
    income = sum(t["amount"] for t in income_rows)
    sel_months = sorted({t["date"][:7] for t in sel})
    n_months = max(len(sel_months), 1)

    cats = defaultdict(lambda: {"gross": 0.0, "refunds": 0.0, "count": 0})
    for t in spend_rows:
        cats[t["category"]]["gross"] += t["amount"]
        cats[t["category"]]["count"] += 1
    for t in refunds:
        cats[refund_cat(t)]["refunds"] += t["amount"]
    by_category = []
    for c, v in cats.items():
        net = v["gross"] - v["refunds"]
        by_category.append({"category": c, "net": r2(net), "gross": r2(v["gross"]), "refunds": r2(v["refunds"]),
                            "count": v["count"], "share": round(net / spend, 4) if spend else 0,
                            "monthly_avg": r2(avg_by_cat.get(c, 0))})
    by_category.sort(key=lambda c: -c["net"])

    merchants = {}
    for t in spend_rows:
        e = merchants.setdefault(norm_key(t["merchant"]), {"merchant": t["merchant"], "category": t["category"], "total": 0.0, "count": 0})
        e["total"] += t["amount"]
        e["count"] += 1
    top_merchants = sorted(merchants.values(), key=lambda e: -e["total"])[:12]
    for e in top_merchants:
        e["total"] = r2(e["total"])

    by_month = [{"month": m, "spend": r2(monthly[m]["spend"]), "income": r2(monthly[m]["income"]),
                 "net": r2(monthly[m]["income"] - monthly[m]["spend"]), "complete": m in complete}
                for m in sel_months]

    # ---- month over month (last two complete months in the selection, else last two)
    mom = None
    cmp_months = [m for m in sel_months if m in complete][-2:]
    if len(cmp_months) < 2:
        cmp_months = sel_months[-2:]
    if len(cmp_months) == 2:
        a, b = cmp_months
        changes = []
        for c in set(cat_month[a]) | set(cat_month[b]):
            va, vb = cat_month[a].get(c, 0.0), cat_month[b].get(c, 0.0)
            if abs(vb - va) >= 1:
                changes.append({"category": c, "from": r2(va), "to": r2(vb), "change": r2(vb - va)})
        changes.sort(key=lambda x: -abs(x["change"]))
        mom = {"from": a, "to": b, "spend_from": r2(monthly[a]["spend"]), "spend_to": r2(monthly[b]["spend"]),
               "changes": changes[:8]}

    # ---- recurring, anomalies, duplicates, fees
    hist_spend = [t for t in hist if is_spend(t)]
    recurring = find_recurring(hist_spend, as_of)
    rec_keys = {norm_key(r["merchant"]) for r in recurring if r["cadence"] not in {"seen once"}}
    anomalies = find_anomalies(spend_rows, hist_spend, avg_spend, rec_keys)
    duplicates = find_duplicates(spend_rows)
    fee_rows = [t for t in spend_rows if t["category"] == "Fees & Charges"]
    fee_by_type = defaultdict(float)
    for t in fee_rows:
        fee_by_type[fee_type(t["description"])] += t["amount"]
    fees = {"total": r2(sum(t["amount"] for t in fee_rows)),
            "monthly_avg": r2(sum(t["amount"] for t in fee_rows) / n_months),
            "by_type": [{"type": k, "total": r2(v)} for k, v in sorted(fee_by_type.items(), key=lambda kv: -kv[1])],
            "items": [{"date": t["date"], "description": t["description"], "amount": t["amount"],
                       "type": fee_type(t["description"]), "account": t["account_label"]} for t in fee_rows]}

    # ---- debt & EMIs
    card_stmts = {}
    for s in stmts:
        if s.get("type") == "credit_card":
            k = s.get("account")
            if k not in card_stmts or str(s.get("period_end")) > str(card_stmts[k].get("period_end")):
                card_stmts[k] = s
    interest_paid = fee_by_type.get("Interest & finance charges", 0.0)
    late_fees = fee_by_type.get("Late payment fees", 0.0)
    emi_avg = avg_by_cat.get("EMI & Loans", 0.0)
    debt = {
        "cards": [{"account": s.get("account_label"), "statement_end": s.get("period_end"),
                   "total_due": s.get("total_due"), "minimum_due": s.get("minimum_due"),
                   "due_date": s.get("due_date")} for s in card_stmts.values()],
        "interest_paid": r2(interest_paid), "late_fees": r2(late_fees),
        "emi_monthly": r2(emi_avg),
        "emi_to_income": round(emi_avg / avg_income, 4) if avg_income else None,
        "card_payments": r2(sum(t["amount"] for t in sel if t["category"] == "Card Payment" and t["direction"] == "debit")),
        "carrying_balance": interest_paid > 0,
    }

    # ---- forecast for the latest month
    last_month = months_all[-1]
    forecast = None
    if last_month not in complete:
        so_far = monthly[last_month]["spend"]
        day = as_of.day
        dim = calendar.monthrange(as_of.year, as_of.month)[1]
        rest = []  # what previous full months spent after this day of the month
        for m in [x for x in months_all if x in complete][-6:]:
            upto = sum(signed_spend(t) for t in hist if t["date"][:7] == m and d(t).day <= day)
            rest.append(monthly[m]["spend"] - upto)
        if rest:
            projected, method = so_far + max(statistics.median(rest), 0), "rest-of-month spending in previous months"
        else:
            projected, method = so_far / max(day, 1) * dim, "straight-line pace"
        forecast = {"month": last_month, "as_of": as_of.isoformat(), "spent_so_far": r2(so_far),
                    "projected_total": r2(projected), "usual_month": r2(avg_spend),
                    "days_elapsed": day, "days_in_month": dim, "method": method}

    # ---- budgets
    budget_rows = []
    if budgets:
        target_month = sel_months[-1]
        proj_factor = (forecast["projected_total"] / forecast["spent_so_far"]
                       if forecast and forecast["month"] == target_month and forecast["spent_so_far"] else 1.0)
        for c, limit in budgets.items():
            try:
                limit = float(limit)
            except (TypeError, ValueError):
                continue
            spent = monthly[target_month]["spend"] if c == "Total" else cat_month[target_month].get(c, 0.0)
            projected = spent * proj_factor
            in_progress = target_month not in complete
            if spent > limit:
                status = "over"
            elif in_progress and (projected > limit or spent >= 0.8 * limit):
                status = "at risk"  # only a month still running can still go over
            else:
                status = "ok"
            history_over = sum(1 for m in base_months
                               if (monthly[m]["spend"] if c == "Total" else cat_month[m].get(c, 0.0)) > limit)
            budget_rows.append({"category": c, "month": target_month, "limit": r2(limit), "spent": r2(spent),
                                "projected": r2(projected), "left": r2(limit - spent), "status": status,
                                "used": round(spent / limit, 4) if limit else None,
                                "month_complete": not in_progress,
                                "months_over_recently": history_over, "months_checked": len(base_months)})
        budget_rows.sort(key=lambda b: (-(b["used"] or 0)))

    # ---- balances, runway, goals
    balance = 0.0
    have_balance = False
    for acct in {t["account"] for t in hist if t["account_type"] == "bank"}:
        rows = [t for t in hist if t["account"] == acct and t.get("balance") is not None]
        if rows:
            balance += rows[-1]["balance"]
            have_balance = True
    runway = r2(balance / avg_spend) if have_balance and avg_spend else None
    goal_rows = []
    pool = max(avg_surplus, 0.0)  # surplus goes to the nearest deadline first
    for g in sorted(goals, key=lambda g: str(g.get("by", ""))):
        try:
            target = float(g["target"])
            saved = float(g.get("saved") or 0)
            by = date.fromisoformat(str(g["by"]))
        except (KeyError, TypeError, ValueError):
            continue
        months_left = max((by - as_of).days / 30.44, 0.0)
        need = max(target - saved, 0.0)
        per_month = need / months_left if months_left > 0 else need
        ratio = (pool / per_month) if per_month else float("inf")
        pool = max(pool - min(per_month, pool), 0.0)
        status = "reached" if need == 0 else ("on track" if ratio >= 1 else ("stretch" if ratio >= 0.6 else "off track"))
        goal_rows.append({"name": g.get("name", "Goal"), "target": r2(target), "saved": r2(saved), "by": by.isoformat(),
                          "months_left": round(months_left, 1), "needed_per_month": r2(per_month),
                          "progress": round(saved / target, 4) if target else None, "status": status})
    if goal_rows:
        total_need = sum(g["needed_per_month"] for g in goal_rows if g["status"] != "reached")
        spare = avg_surplus - total_need
        goals_summary = {"needed_per_month": r2(total_need), "average_surplus": r2(avg_surplus),
                         "left_after_goals": r2(max(spare, 0.0)), "shortfall": r2(max(-spare, 0.0)),
                         "readable": (f"goals need {money(total_need, cur)} a month; a typical month leaves "
                                      f"{money(avg_surplus, cur)}, so "
                                      + (f"{money(spare, cur)} is left after funding them" if spare >= 0
                                         else f"you are {money(-spare, cur)} a month short"))}
    else:
        goals_summary = None

    # ---- health indicators
    def status(v, good, watch, higher_is_better=True):
        if v is None:
            return "unknown"
        if higher_is_better:
            return "good" if v >= good else ("watch" if v >= watch else "act")
        return "good" if v <= good else ("watch" if v <= watch else "act")
    savings_rate = (avg_income - avg_spend) / avg_income if avg_income else None
    # A subscription seen only once isn't confirmed as recurring yet, so it stays out of the monthly total.
    subs_monthly = sum(r["monthly_cost"] for r in recurring if r["category"] == "Subscriptions"
                       and r["status"] == "active" and r["cadence"] != "seen once")
    disc = sum(avg_by_cat.get(c, 0) for c in DISCRETIONARY)
    fee_share = fees["total"] / gross if gross else 0
    health = [
        {"metric": "Savings rate (typical month)", "value": savings_rate, "display": f"{savings_rate:.0%}" if savings_rate is not None else "n/a",
         "status": status(savings_rate, 0.2, 0.1), "target": "20% or more of income"},
        {"metric": "EMIs as share of income", "value": debt["emi_to_income"],
         "display": f"{debt['emi_to_income']:.0%}" if debt["emi_to_income"] is not None else "n/a",
         "status": status(debt["emi_to_income"], 0.3, 0.4, False) if debt["emi_to_income"] is not None else "unknown",
         "target": "under 30%"},
        {"metric": "Emergency fund", "value": runway, "display": f"{runway:.1f} months of spending" if runway is not None else "n/a",
         "status": status(runway, 6, 3), "target": "6 months of spending in the bank"},
        {"metric": "Fees as share of spending", "value": round(fee_share, 4), "display": f"{fee_share:.1%}",
         "status": status(fee_share, 0.002, 0.01, False), "target": "close to zero"},
        {"metric": "Discretionary share", "value": round(disc / avg_spend, 4) if avg_spend else None,
         "display": f"{disc / avg_spend:.0%}" if avg_spend else "n/a",
         "status": status(disc / avg_spend if avg_spend else None, 0.3, 0.45, False), "target": "under 30% of spending"},
    ]
    if debt["carrying_balance"]:
        health.append({"metric": "Credit card balance", "value": debt["interest_paid"],
                       "display": f"{money(debt['interest_paid'], cur)} interest paid", "status": "act",
                       "target": "pay the full bill every month"})

    tax = None
    if cur == "INR":
        tax = tax_hints(hist, fy if fy else fy_start_for(as_of))

    result = {
        "currency": cur, "region": reg, "other_currencies": sorted(c for c in counts if c != cur),
        "as_of": as_of.isoformat(),
        "accounts": sorted({t["account_label"] for t in sel}),
        "period": {"from": sel[0]["date"], "to": sel[-1]["date"], "months": sel_months},
        "totals": {"spend": r2(spend), "gross_spend": r2(gross), "refunds": r2(total_refunds),
                   "income": r2(income), "net": r2(income - spend),
                   "savings_rate": round((income - spend) / income, 4) if income else None,
                   "transactions": len(sel), "spend_transactions": len(spend_rows),
                   "monthly_avg_spend": r2(avg_spend), "monthly_avg_income": r2(avg_income),
                   "baseline_months": base_months},
        "by_category": by_category, "by_month": by_month, "month_over_month": mom,
        "top_merchants": top_merchants, "recurring": recurring, "anomalies": anomalies,
        "duplicates": duplicates, "fees": fees, "debt": debt, "forecast": forecast,
        "budgets": budget_rows, "balance": r2(balance) if have_balance else None,
        "runway_months": runway, "goals": goal_rows, "goals_summary": goals_summary,
        "health": health, "tax": tax,
    }
    result["insights"] = build_insights(result)
    result["potential_monthly_saving"] = r2(sum(i["estimated_monthly_saving"] for i in result["insights"]))
    return result


# ---------------------------------------------------------------- insights --

def build_insights(a: dict) -> list:
    cur, reg = a["currency"], a["region"]
    t = a["totals"]
    months = max(len(a["period"]["months"]), 1)
    spend = t["spend"] or 0
    cats = {c["category"]: c["net"] for c in a["by_category"]}
    ins = []

    def add(kind, text, est=0.0, priority=0, headline="", figure=""):
        """headline: a short title for cards; figure: the amount to show big."""
        ins.append({"type": kind, "insight": text, "estimated_monthly_saving": r2(max(est, 0)), "priority": priority,
                    "headline": headline, "figure": figure})

    debt = a["debt"]
    if debt["carrying_balance"]:
        apr = "about 36–45% a year on Indian cards" if reg == "IN" else "often 20–30% a year"
        add("card_interest", f"You paid {money(debt['interest_paid'], cur)} in card interest. Card interest runs {apr}, "
            "so paying the full bill (not the minimum) is the highest-return move available. If you can't, "
            "move the balance to a cheaper personal loan or a 0% balance transfer.",
            debt["interest_paid"] / months, 10, "Card interest charged", money(debt["interest_paid"], cur))
    fees = a["fees"]
    other_fees = fees["total"] - debt["interest_paid"]
    if other_fees > 0:
        tips = []
        types = {f["type"] for f in fees["by_type"]}
        if "Late payment fees" in types:
            tips.append("set autopay for the full card bill")
        if "Forex markup" in types:
            tips.append("use a zero-forex card for foreign spends" if reg == "IN" else "use a no-foreign-fee card abroad")
        if "Minimum balance penalty" in types:
            tips.append("keep the average minimum balance or switch to a zero-balance account")
        if "SMS & card charges" in types or "Annual & joining fees" in types:
            tips.append("ask the bank to waive card and SMS fees, or move to a fee-free account")
        kinds = [f["type"].lower() for f in fees["by_type"] if f["type"] != "Interest & finance charges"][:3]
        add("fees", f"{money(other_fees, cur)} went on avoidable fees ({', '.join(kinds)}). "
            + ("Fix: " + "; ".join(tips) + "." if tips else "Most can be waived by asking the bank."),
            other_fees / months, 9, "Avoidable fees and charges", money(other_fees, cur))
    for dup in a["duplicates"][:3]:
        when = f"on {dup['dates'][0]}" if dup["dates"][0] == dup["dates"][1] else f"({' and '.join(dup['dates'])})"
        add("duplicate", f"{dup['merchant']} charged {money(dup['amount'], cur)} twice {when} on "
            f"{dup['account']}. If it wasn't two purchases, raise a dispute with the {'bank' if reg != 'IN' else 'bank or card issuer'}.",
            0, 8, f"{dup['merchant']} charged you twice {when}", money(dup["amount"], cur))
    active_subs = [r for r in a["recurring"] if r["category"] == "Subscriptions" and r["status"] == "active"]
    # Charges seen only once aren't confirmed subscriptions: name them, but keep them out of the total.
    subs = [r for r in active_subs if r["cadence"] != "seen once"]
    once = [r for r in active_subs if r["cadence"] == "seen once"]
    if subs:
        total = sum(r["monthly_cost"] for r in subs)
        uniq = list(dict.fromkeys(r["merchant"] for r in subs))
        names = ", ".join(uniq)
        extra = (" Review UPI AutoPay mandates in your UPI app and card standing instructions to stop the ones you don't use."
                 if reg == "IN" else " Check your card's or app store's subscription list for ones you've forgotten.")
        maybe = ""
        if once:
            once_names = ", ".join(dict.fromkeys(f"{r['merchant']} on {r['account']}" for r in once))
            maybe = f" Seen only once so far, not counted: {once_names}."
        add("subscriptions", f"{len(uniq)} subscriptions cost about {money(total, cur)} a month "
            f"({money(total * 12, cur)} a year): {names}.{extra} Annual or family plans are usually 15–40% cheaper.{maybe}",
            total * 0.3, 6, f"{len(uniq)} subscriptions running", money(total, cur) + "/mo")
    elif once:  # e.g. a single month of statements: nothing has repeated yet
        total = sum(r["monthly_cost"] for r in once)
        once_names = ", ".join(dict.fromkeys(r["merchant"] for r in once))
        add("subscriptions", f"{len(once)} charges look like subscriptions but have been seen only once so far: "
            f"{once_names}. If they repeat every month they come to about {money(total, cur)} a month. "
            "Add next month's statement to confirm.",
            0, 4, f"{len(once)} possible subscriptions", money(total, cur) + "/mo if monthly")
    double = [r for r in a["recurring"] if r.get("also_on")]
    if double:
        names = sorted({r["merchant"] for r in double})
        add("double_billed", f"{', '.join(names)} {'is' if len(names) == 1 else 'are'} billed on more than one account. "
            "If that's the same service twice, cancel one.",
            sum(r["monthly_cost"] for r in double) / 2, 7, f"{' and '.join(names)} billed on two accounts",
            money(sum(r["monthly_cost"] for r in double) / 2, cur) + "/mo")
    for r in a["recurring"]:
        if r.get("price_change") and r["price_change"]["pct"] > 0:
            pc = r["price_change"]
            add("price_rise", f"{r['merchant']} went up from {money(pc['from'], cur)} to {money(pc['to'], cur)} "
                f"({pc['pct']:.0%}). Worth checking whether the plan changed or a cheaper tier fits.", 0, 4,
                f"{r['merchant']} got {pc['pct']:.0%} pricier", f"{money(pc['from'], cur)} → {money(pc['to'], cur)}")
    food = cats.get("Food & Dining", 0)
    if spend and food / spend > 0.12:
        delivery = " Delivery apps add platform, packaging and surge fees on top of menu prices." if reg == "IN" else ""
        add("food", f"Eating out and delivery is {food / spend:.0%} of spending ({money(food / months, cur)} a month)."
            f"{delivery} Cutting a quarter of orders saves about {money(food * 0.25 / months, cur)} a month.",
            food * 0.25 / months, 5, "Eating out and delivery", money(food / months, cur) + "/mo")
    shop = cats.get("Shopping", 0)
    if spend and shop / spend > 0.15:
        add("shopping", f"Shopping is {shop / spend:.0%} of spending. A 48-hour wait before non-essential buys "
            "and removing saved cards from shopping apps typically trims 10–20%.", shop * 0.15 / months, 5,
            "Shopping adds up", money(shop / months, cur) + "/mo")
    trans = cats.get("Transport", 0)
    if spend and trans / spend > 0.12:
        add("transport", f"Transport is {trans / spend:.0%} of spending ({money(trans / months, cur)} a month). "
            "A monthly pass, pooling or fewer short cab rides could help.", trans * 0.15 / months, 3,
            "Getting around", money(trans / months, cur) + "/mo")
    cash = cats.get("Cash", 0)
    if spend and cash / spend > 0.1:
        alt = "UPI or card" if reg == "IN" else "card"
        add("cash", f"{money(cash, cur)} went out as cash, which can't be tracked. Paying by {alt} shows where it goes.", 0, 2,
            "Cash you can't trace", money(cash, cur))
    unc = cats.get("Other", 0) + cats.get("Transfers", 0)
    if spend and unc / spend > 0.2:
        add("uncategorised", f"{unc / spend:.0%} of spending is transfers or uncategorised. Telling me what the large "
            "ones are (rent, family support, splits) makes the advice sharper; I'll remember it as a rule.", 0, 2,
            "Spending without a label", f"{unc / spend:.0%}")
    for b in a["budgets"]:
        if b["status"] in {"over", "at risk"}:
            add("budget", f"{b['category']} budget for {b['month']}: {money(b['spent'], cur)} of {money(b['limit'], cur)} used"
                + (f", heading for {money(b['projected'], cur)}" if b["projected"] > b["spent"] else "") + ".",
                0, 6, f"{b['category']} budget {'blown' if b['status'] == 'over' else 'at risk'}",
                f"{money(b['spent'], cur)} of {money(b['limit'], cur)}")
    for an in a["anomalies"][:2]:
        add("unusual", f"Unusual: {an['merchant']} {money(an['amount'], cur)} on {an['date']} ({an['reason']}). "
            "Check it was expected.", 0, 3, f"Unusual payment to {an['merchant']}", money(an["amount"], cur))
    for r in a["recurring"]:
        if r["status"] == "maybe stopped" and r["category"] == "Subscriptions":
            add("stopped", f"{r['merchant']} hasn't charged since {r['last_seen']}. If you cancelled it, good; if not, it may have moved to another card.", 0, 1,
                f"{r['merchant']} went quiet", r["last_seen"])
    runway = a["runway_months"]
    if runway is not None and runway < 3:
        add("emergency", f"The bank balance covers about {runway:.1f} months of spending. Building towards 3–6 months "
            "gives a buffer before investing more.", 0, 7, "A thin safety net", f"{runway:.1f} months")
    elif runway is not None and runway > 12 and reg == "IN":
        add("idle_cash", f"The bank balance covers {runway:.0f} months of spending. Cash beyond 6 months could earn more "
            "in a sweep FD or liquid fund. This is general information, not investment advice.", 0, 2,
            "Cash sitting idle", f"{runway:.0f} months")
    ins.sort(key=lambda i: (-i["priority"], -i["estimated_monthly_saving"]))
    for i in ins:
        i.pop("priority")
    return ins
