"""Exact answers to questions about the ledger ("how much on Swiggy in
October?", "compare September and October", "biggest purchases this year")."""
from __future__ import annotations

from collections import defaultdict
from sa_analysis import d, is_refund, is_spend, signed_spend, spend_cat
from sa_core import NON_SPEND, money, parse_period


# Themes that cut across categories ("food delivery" is part of Food & Dining,
# "quick commerce" part of Groceries). Use as --merchant @food-delivery.
MERCHANT_GROUPS = {
    "food-delivery": ["swiggy", "zomato", "uber eats", "doordash", "deliveroo", "grubhub", "talabat",
                      "foodpanda", "grabfood", "eatsure", "box8", "faasos", "just eat"],
    "quick-commerce": ["blinkit", "zepto", "instamart", "bbnow", "bb now", "dunzo", "getir", "gopuff", "flink"],
    "ride-hailing": ["uber", "ola", "rapido", "lyft", "bolt", "careem", "grab", "blusmart", "indrive"],
    "streaming": ["netflix", "prime video", "hotstar", "jiocinema", "spotify", "youtube premium", "zee5",
                  "sonyliv", "disney", "apple.com/bill", "apple music", "hbo", "max.com", "audible"],
    "online-shopping": ["amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "tatacliq", "ebay", "etsy"],
}


def merchant_terms(spec):
    """Split a --merchant value into lower-case terms, expanding @groups."""
    terms = []
    for part in (spec or "").split(","):
        part = part.strip().lower()
        if not part:
            continue
        if part.startswith("@"):
            key = part[1:].replace(" ", "-")
            if key not in MERCHANT_GROUPS:
                raise ValueError(f"unknown merchant group {part!r}; groups: "
                                 + ", ".join("@" + g for g in sorted(MERCHANT_GROUPS)))
            terms += MERCHANT_GROUPS[key]
        else:
            terms.append(part)
    return terms


def period_bounds(args):
    start = end = None
    if getattr(args, "period", None):
        start, end = parse_period(args.period)
    if getattr(args, "month", None):
        start, end = parse_period(args.month)
    if getattr(args, "from_", None):
        start = parse_period(args.from_)[0]
    if getattr(args, "to", None):
        end = parse_period(args.to)[1]
    return start, end


def filter_txns(txns: list, args, start=None, end=None) -> list:
    if start is None and end is None:
        start, end = period_bounds(args)
    cats = [c.strip().lower() for c in (args.category or "").split(",") if c.strip()]
    explicit = is_explicit(args)
    terms = merchant_terms(args.merchant)
    out = []
    for t in txns:
        if args.currency and t["currency"] != args.currency.upper():
            continue
        if start and d(t) < start or end and d(t) > end:
            continue
        hay = f"{t['merchant']} {t['description']}".lower()
        if terms and not any(m in hay for m in terms):
            continue
        if args.text and args.text.lower() not in t["description"].lower():
            continue
        if cats and not any(t["category"].lower() == c or t["category"].lower().startswith(c) for c in cats):
            continue
        if args.direction and t["direction"] != args.direction:
            continue
        if args.account and args.account.lower() not in t["account_label"].lower():
            continue
        if args.min is not None and t["amount"] < args.min or args.max is not None and t["amount"] > args.max:
            continue
        if not explicit and not (is_spend(t) or is_refund(t)):
            continue  # default scope: spending and refunds against it
        out.append(t)
    return out


def _sum(rows) -> dict:
    out_ = sum(t["amount"] for t in rows if t["direction"] == "debit")
    in_ = sum(t["amount"] for t in rows if t["direction"] == "credit")
    spend = sum(signed_spend(t) for t in rows)
    n_debits = sum(1 for t in rows if t["direction"] == "debit")
    return {"count": len(rows), "money_out": round(out_, 2), "money_in": round(in_, 2),
            "net_spend": round(spend, 2), "net_flow": round(in_ - out_, 2),
            "average_payment": round(out_ / n_debits, 2) if n_debits else None,
            "first": rows[0]["date"] if rows else None, "last": rows[-1]["date"] if rows else None}


def _cur(rows, args) -> str:
    if args.currency:
        return args.currency.upper()
    return rows[0]["currency"] if rows else "INR"


def is_explicit(args) -> bool:
    """All directions only when asked: --direction, --all, or a category that isn't spending
    (Income, Investments, Card Payment, Self Transfer). A spending category stays net spend."""
    if args.direction or args.all:
        return True
    cats = [c.strip().lower() for c in (args.category or "").split(",") if c.strip()]
    return any(n.lower() == c or n.lower().startswith(c) for c in cats for n in NON_SPEND)


def scope_note(args) -> str:
    if is_explicit(args):
        return ("rows matching the filters, all directions; net_flow is money in minus money out, "
                "net_spend counts only the spending rows among them (debits that are spending, minus refunds)")
    return "spending only (debits that are spending, minus refunds); card bill payments, transfers to self, investments and income are left out"


def q_total(txns, args) -> dict:
    rows = filter_txns(txns, args)
    res = _sum(rows)
    cur = _cur(rows, args)
    explicit = is_explicit(args)
    readable = (f"money out {money(res['money_out'], cur)}, money in {money(res['money_in'], cur)}"
                if explicit else money(res["net_spend"], cur))
    res.update(currency=cur, scope=scope_note(args), readable=readable)
    if args.by:
        res["breakdown"] = group(rows, args.by, cur)
    return res


def group(rows, by: str, cur: str, n: int = 50) -> list:
    keyf = {"merchant": lambda t: t["merchant"], "category": spend_cat,
            "month": lambda t: t["date"][:7], "year": lambda t: t["date"][:4],
            "account": lambda t: t["account_label"],
            "weekday": lambda t: d(t).strftime("%A"), "day": lambda t: t["date"]}[by]
    # total: net spending for spending rows (refunds already taken off), plain
    # money out for other debits. money_in: every credit, refunds included.
    acc = defaultdict(lambda: {"total": 0.0, "count": 0, "money_in": 0.0, "refunds": 0.0})
    for t in rows:
        k = keyf(t)
        if is_spend(t) or is_refund(t):
            acc[k]["total"] += signed_spend(t)
        elif t["direction"] == "debit":
            acc[k]["total"] += t["amount"]
        if t["direction"] == "credit":
            acc[k]["money_in"] += t["amount"]
            if is_refund(t):
                acc[k]["refunds"] += t["amount"]
        acc[k]["count"] += 1
    items = []
    for k, v in acc.items():
        item = {by: k, "total": round(v["total"], 2), "money_in": round(v["money_in"], 2), "count": v["count"],
                "readable": money(v["total"], cur)}
        if v["refunds"]:
            item["refunds"] = round(v["refunds"], 2)
            item["readable"] += f" after {money(v['refunds'], cur)} of refunds"
        items.append(item)
    if by in {"month", "year", "day"}:
        items.sort(key=lambda x: x[by])
    else:
        items.sort(key=lambda x: -x["total"])
    return items[:n]


def q_top(txns, args) -> dict:
    rows = filter_txns(txns, args)
    cur = _cur(rows, args)
    if args.by == "transaction" or not args.by:
        big = sorted([t for t in rows if t["direction"] == "debit"], key=lambda t: -t["amount"])[: args.n]
        return {"currency": cur, "scope": scope_note(args), "top": [_row(t) for t in big]}
    return {"currency": cur, "scope": scope_note(args), "top": group(rows, args.by, cur, args.n)}


def _row(t) -> dict:
    return {k: t.get(k) for k in ("id", "date", "merchant", "category", "direction", "amount", "account_label", "description")}


def q_list(txns, args) -> dict:
    rows = filter_txns(txns, args)
    if args.sort == "amount":
        rows = sorted(rows, key=lambda t: -t["amount"])
    elif args.sort == "recent":
        rows = sorted(rows, key=lambda t: t["date"], reverse=True)
    return {"count": len(rows), "showing": min(len(rows), args.limit), "summary": _sum(rows),
            "rows": [_row(t) for t in rows[: args.limit]]}


def q_compare(txns, args) -> dict:
    a0, a1 = parse_period(args.a)
    b0, b1 = parse_period(args.b)
    ra, rb = filter_txns(txns, args, a0, a1), filter_txns(txns, args, b0, b1)
    cur = _cur(ra or rb, args)
    by = args.by or "category"
    ga = {x[by]: x["total"] for x in group(ra, by, cur, 1000)}
    gb = {x[by]: x["total"] for x in group(rb, by, cur, 1000)}
    rows = []
    for k in set(ga) | set(gb):
        va, vb = ga.get(k, 0.0), gb.get(k, 0.0)
        rows.append({by: k, args.a: va, args.b: vb, "change": round(vb - va, 2),
                     "change_pct": round((vb - va) / va, 4) if va else None})
    rows.sort(key=lambda r: -abs(r["change"]))
    sa, sb = _sum(ra)["net_spend"], _sum(rb)["net_spend"]
    return {"currency": cur, "scope": scope_note(args), "a": args.a, "b": args.b, "total_a": sa, "total_b": sb,
            "change": round(sb - sa, 2), "change_pct": round((sb - sa) / sa, 4) if sa else None,
            "readable": f"{money(sa, cur)} → {money(sb, cur)}", "by": rows[: args.n]}


def q_trend(txns, args) -> dict:
    rows = filter_txns(txns, args)
    cur = _cur(rows, args)
    series = group(rows, "month", cur, 1000)
    vals = [s["total"] for s in series]
    return {"currency": cur, "scope": scope_note(args), "series": series,
            "average": round(sum(vals) / len(vals), 2) if vals else None,
            "highest": max(series, key=lambda s: s["total"]) if series else None,
            "lowest": min(series, key=lambda s: s["total"]) if series else None}


def q_search(txns, args) -> dict:
    args.all = True
    words = [w.lower() for w in args.words]
    rows = [t for t in filter_txns(txns, args)
            if all(w in f"{t['merchant']} {t['description']} {t['category']}".lower() for w in words)]
    return {"count": len(rows), "summary": _sum(rows), "rows": [_row(t) for t in rows[: args.limit]]}


def q_categories(txns, args) -> dict:
    args.by = "category"
    return q_total(txns, args)


ANALYSIS_VIEWS = {"recurring", "fees", "budgets", "goals", "debt", "tax", "anomalies", "duplicates",
                  "health", "forecast", "summary", "insights"}


# Filters that analysis views honour (they also take period and currency).
# Others would silently change nothing, so they are refused with a pointer.
ANALYSIS_UNSUPPORTED = ("merchant", "category", "text", "direction", "min", "max")


def account_filter(txns: list, statements: list, account: str):
    """Rows and statements of the accounts whose label contains `account`."""
    low = account.lower()
    rows = [t for t in txns if low in t["account_label"].lower()]
    keys = {t["account"] for t in rows}
    stmts = [s for s in statements if s.get("account") in keys]
    return rows, stmts


def analysis_view(a: dict, view: str):
    if view == "summary":
        return _merge(a)
    if view == "budgets":
        return a["budgets"]
    if view == "goals":
        return {"goals": a["goals"], "summary": a["goals_summary"]}
    return a[view]


def _merge(a):
    out = {k: a[k] for k in ("currency", "accounts", "period", "totals", "potential_monthly_saving")}
    out["top_categories"] = a["by_category"][:6]
    out["insights"] = [i["insight"] for i in a["insights"][:5]]
    return out
