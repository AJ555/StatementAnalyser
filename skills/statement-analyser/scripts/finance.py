#!/usr/bin/env python3
"""StatementAnalyser: a local personal-finance ledger and analyst.

Commands (all output is JSON on stdout unless noted):
  import FILE...     add statements (JSON, CSV, XLSX) to the ledger, skipping duplicates
  check FILE...      validate files without saving anything
  report [FILE...]   write report.md, report.html, analysis.json and CSVs
  ask VIEW ...       answer a question exactly (total, top, list, compare, trend, search, ...)
  rule ...           remember how to categorise a merchant (add | list | remove)
  set ID CATEGORY    fix the category of one transaction
  budget ...         monthly budgets per category (set | list | remove)
  goal ...           savings goals (add | list | update | remove)
  ledger ...         info | export | remove-source FILE | delete --yes
  view [filters]     write the interactive dashboard (finance-ledger/dashboard.html),
                     optionally focused on a question with --title/--note; refreshed
                     automatically after every command that changes the ledger

The ledger lives in ./finance-ledger (override with --ledger or $SA_LEDGER).
Standard library only. Nothing is sent over the network.
"""
from __future__ import annotations

import argparse
import json
import shlex
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sa_analysis import analyse, fy_start_for  # noqa: E402
from sa_core import CATEGORIES, parse_period  # noqa: E402
from sa_ledger import Ledger, default_ledger_dir, normalise, read_statement  # noqa: E402
from sa_query import (ANALYSIS_UNSUPPORTED, ANALYSIS_VIEWS, MERCHANT_GROUPS, account_filter,  # noqa: E402
                      analysis_view, q_categories, q_compare, q_list, q_search, q_top, q_total, q_trend,
                      period_bounds)
from sa_render import write_csv, write_outputs, TXN_FIELDS  # noqa: E402
import sa_view  # noqa: E402


def emit(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def fail(msg: str, code: int = 1) -> int:
    emit({"error": msg})
    return code


def match_category(name: str) -> str:
    low = name.strip().lower()
    for c in CATEGORIES + ["Total"]:
        if c.lower() == low:
            return c
    hits = [c for c in CATEGORIES if c.lower().startswith(low) or low in c.lower()]
    if len(hits) == 1:
        return hits[0]
    raise SystemExit(json.dumps({"error": f"unknown category {name!r}", "categories": CATEGORIES}))


# ------------------------------------------------------------------ import --

def load_files(paths, opts, rules, hints=None):
    """Read and normalise files. Returns list of (meta, txns, problems)."""
    out = []
    for p in paths:
        p = Path(p)
        if not p.exists():
            out.append(({}, [], [f"{p}: file not found"]))
            continue
        meta, rows, problems = read_statement(p, opts)
        if not rows and problems:
            out.append((meta, [], problems))
            continue
        ignored = meta.get("_ignored_lines", 0)
        meta, txns, more = normalise(meta, rows, p.name, rules, opts, hints)
        if ignored:
            meta["ignored_lines"] = ignored
        if not txns:
            more.append(f"{p.name}: no transactions found")
        if hints is not None and meta.get("account"):
            h = hints.setdefault(meta["account"], {})
            for k in ("institution", "currency"):
                if meta.get(k) and not h.get(k):
                    h[k] = meta[k]
        out.append((meta, txns, problems + more))
    return out


def file_opts(args) -> dict:
    return {"type": args.type, "institution": args.institution, "last4": args.last4,
            "currency": args.currency.upper() if args.currency else None,
            "date_order": args.date_order, "sign": args.sign}


def cmd_import(args) -> int:
    led = Ledger(args.ledger)
    results, problems = [], []
    for meta, txns, probs in load_files(args.files, file_opts(args), led.rules, led.account_hints()):
        problems += probs
        if not txns:
            continue
        r = led.add(meta, txns)
        results.append({"file": meta["source_file"], "account": meta["account_label"], "currency": meta["currency"],
                        "period": [meta.get("period_start"), meta.get("period_end")], "rows": len(txns), **r})
    if results:
        led.save(("ledger",))
    by_cat = {}
    for t in led.txns:
        by_cat[t["category_source"]] = by_cat.get(t["category_source"], 0) + 1
    out = {"ledger": str(led.dir), "imported": results, "problems": problems,
           "ledger_transactions": len(led.txns),
           "uncategorised": sum(1 for t in led.txns if t["category"] in {"Other", "Transfers"} and t["direction"] == "debit"),
           "next": "run `report`, `view` for the interactive dashboard, or `ask ...` to answer questions"}
    emit(refreshed(led, out) if results else out)
    return 0 if results else 1


def cmd_check(args) -> int:
    led = Ledger(args.ledger)
    report = []
    for meta, txns, probs in load_files(args.files, file_opts(args), led.rules, led.account_hints()):
        existing = {t["id"] for t in led.txns}
        report.append({"file": meta.get("source_file"), "account": meta.get("account_label"),
                       "valid_transactions": len(txns), "already_in_ledger": sum(1 for t in txns if t["id"] in existing),
                       "period": [meta.get("period_start"), meta.get("period_end")],
                       "reconciliation_gap": meta.get("reconciliation_gap"),
                       "debits": round(sum(t["amount"] for t in txns if t["direction"] == "debit"), 2),
                       "credits": round(sum(t["amount"] for t in txns if t["direction"] == "credit"), 2),
                       "problems": probs})
    emit(report)
    return 0 if any(r["valid_transactions"] for r in report) else 1


# ------------------------------------------------------------------ report --

def dataset(args):
    """Transactions + statements: from files given (not saved) or the ledger."""
    led = Ledger(args.ledger)
    problems = []
    if getattr(args, "files", None):
        txns, stmts, seen = [], [], set()
        for meta, rows, probs in load_files(args.files, file_opts(args), led.rules, led.account_hints()):
            problems += probs
            for t in rows:
                if t["id"] not in seen:
                    seen.add(t["id"])
                    txns.append(t)
            if rows:
                stmts.append(meta)
        return led, sorted(txns, key=lambda t: t["date"]), stmts, problems
    if not led.exists():
        raise SystemExit(json.dumps({"error": f"no ledger at {led.dir}; run `import` first or pass files"}))
    return led, led.txns, led.statements, problems


def run_analysis(args, led, txns, stmts):
    start, end = period_bounds(args)
    fy = parse_period(args.fy)[0] if getattr(args, "fy", None) else None
    return analyse(txns, stmts, budgets=led.budgets, goals=led.goals,
                   currency=args.currency.upper() if args.currency else None,
                   start=start, end=end, fy=fy)


def cmd_report(args) -> int:
    led, txns, stmts, problems = dataset(args)
    if args.account:
        txns, stmts = account_filter(txns, stmts, args.account)
    if not txns:
        return fail("no transactions" + (f" on an account matching {args.account!r}" if args.account else ""), 1)
    try:
        a = run_analysis(args, led, txns, stmts)
    except ValueError as e:
        return fail(str(e))
    start, end = period_bounds(args)
    sel = [t for t in txns if t["currency"] == a["currency"]
           and (not start or t["date"] >= start.isoformat()) and (not end or t["date"] <= end.isoformat())]
    formats = {f.strip() for f in args.format.split(",")}
    written = write_outputs(a, sel, problems, Path(args.out), formats)
    emit({"currency": a["currency"], "period": a["period"], "totals": a["totals"],
          "top_categories": [{k: c[k] for k in ("category", "net", "share")} for c in a["by_category"][:6]],
          "insights": [i["insight"] for i in a["insights"]],
          "potential_monthly_saving": a["potential_monthly_saving"],
          "health": [{k: h[k] for k in ("metric", "display", "status")} for h in a["health"]],
          "forecast": a["forecast"], "problems": problems, "written": written})
    return 0


# --------------------------------------------------------------------- ask --

def cmd_ask(args) -> int:
    led, txns, stmts, problems = dataset(args)
    view = args.view
    if view in ANALYSIS_VIEWS:
        used = [f"--{k}" for k in ANALYSIS_UNSUPPORTED if getattr(args, k, None) not in (None, False, "")]
        if used:
            return fail(f"`ask {view}` can't be filtered by {', '.join(used)}; it takes --account, a period and "
                        f"--currency. For matching rows use `ask list` or `ask total` with those filters "
                        f"(e.g. `ask total --category fees --account 9999`).")
        if args.account:
            txns, stmts = account_filter(txns, stmts, args.account)
            if not txns:
                return fail(f"no account matching {args.account!r}; see `ask accounts`")
        try:
            a = run_analysis(args, led, txns, stmts)
        except ValueError as e:
            return fail(str(e))
        out = analysis_view(a, view)
        if args.account and isinstance(out, dict):
            out = dict(out, accounts_included=sorted({t["account_label"] for t in txns}))
        emit(out)
        return 0
    if view == "accounts":
        emit(sorted({(t["account_label"], t["currency"]) for t in txns}))
        return 0
    fn = {"total": q_total, "top": q_top, "list": q_list, "compare": q_compare, "trend": q_trend,
          "search": q_search, "categories": q_categories}[view]
    if view == "compare" and not (args.a and args.b):
        return fail("compare needs --a PERIOD and --b PERIOD (e.g. --a 2026-10 --b 2026-11)")
    try:
        res = fn(txns, args)
    except ValueError as e:
        return fail(str(e))
    if args.merchant and "@" in args.merchant and isinstance(res, dict):
        res["merchant_groups"] = {g: MERCHANT_GROUPS[g[1:]] for g in
                                  (x.strip().lower() for x in args.merchant.split(",")) if g.startswith("@")}
    emit(res)
    return 0


# ---------------------------------------------------------- rules & fixes --

def cmd_rule(args) -> int:
    led = Ledger(args.ledger)
    if args.action == "list":
        emit(led.rules)
        return 0
    if args.action == "remove":
        before = len(led.rules)
        led.rules = [r for r in led.rules if r["match"].lower() != args.match.lower()]
        if len(led.rules) == before:
            return fail(f"no rule matching {args.match!r}")
    else:
        if not args.match or not args.category:
            return fail("rule add needs --match TEXT --category CATEGORY")
        rule = {"match": args.match.lower(), "category": match_category(args.category)}
        if args.merchant:
            rule["merchant"] = args.merchant
        if args.regex:
            rule["regex"] = True
        if args.direction:
            rule["direction"] = args.direction
        led.rules = [r for r in led.rules if r["match"] != rule["match"]] + [rule]
    changed = led.recategorise()
    led.save(("ledger", "rules"))
    emit(refreshed(led, {"rules": led.rules, "transactions_updated": changed}))
    return 0


def cmd_set(args) -> int:
    led = Ledger(args.ledger)
    cat = match_category(args.category)
    ids = set(args.ids)
    hit = [t for t in led.txns if t["id"] in ids]
    if not hit:
        return fail("no transaction with that id; find ids with `ask list` or `ask search`")
    for t in hit:
        t["category"], t["category_source"] = cat, "user"
        if args.merchant:
            t["merchant"] = args.merchant
    led.save(("ledger",))
    emit(refreshed(led, {"updated": [{"id": t["id"], "date": t["date"], "merchant": t["merchant"], "category": cat}
                                     for t in hit]}))
    return 0


# --------------------------------------------------------- budgets & goals --

def cmd_budget(args) -> int:
    led = Ledger(args.ledger)
    if args.action == "set":
        if args.amount is None:
            return fail("budget set needs CATEGORY AMOUNT")
        led.budgets[match_category(args.category)] = float(args.amount)
    elif args.action == "remove":
        led.budgets.pop(match_category(args.category), None)
    if args.action != "list":
        led.save(("budgets",))
        emit(refreshed(led, {"budgets": led.budgets}))
        return 0
    emit({"budgets": led.budgets})
    return 0


def cmd_goal(args) -> int:
    led = Ledger(args.ledger)
    if args.action in {"add", "update"}:
        if not args.name:
            return fail("goal needs --name")
        g = next((x for x in led.goals if x["name"].lower() == args.name.lower()), None)
        if g is None:
            if args.action == "update":
                return fail(f"no goal called {args.name!r}")
            if args.target is None or not args.by:
                return fail("goal add needs --name, --target and --by YYYY-MM-DD")
            g = {"name": args.name, "saved": 0}
            led.goals.append(g)
        if args.target is not None:
            g["target"] = args.target
        if args.by:
            g["by"] = date.fromisoformat(args.by).isoformat()
        if args.saved is not None:
            g["saved"] = args.saved
        led.save(("goals",))
    elif args.action == "remove":
        led.goals = [x for x in led.goals if x["name"].lower() != (args.name or "").lower()]
        led.save(("goals",))
    if args.action != "list":
        emit(refreshed(led, {"goals": led.goals}))
        return 0
    emit({"goals": led.goals})
    return 0


# ------------------------------------------------------------------ ledger --

def cmd_ledger(args) -> int:
    led = Ledger(args.ledger)
    if args.action == "info":
        accts = {}
        for t in led.txns:
            a = accts.setdefault(t["account_label"], {"currency": t["currency"], "transactions": 0, "from": t["date"], "to": t["date"]})
            a["transactions"] += 1
            a["from"], a["to"] = min(a["from"], t["date"]), max(a["to"], t["date"])
        emit({"ledger": str(led.dir), "exists": led.exists(), "transactions": len(led.txns), "accounts": accts,
              "statements": [{k: s.get(k) for k in ("source_file", "account_label", "period_start", "period_end",
                                                    "added", "duplicates", "imported_at")} for s in led.statements],
              "rules": len(led.rules), "budgets": led.budgets, "goals": len(led.goals)})
    elif args.action == "export":
        out = Path(args.out or "ledger-export.csv")
        write_csv(out, led.txns, TXN_FIELDS)
        emit({"written": str(out), "transactions": len(led.txns)})
    elif args.action == "remove-source":
        if not args.target:
            return fail("remove-source needs the file name as imported")
        n = led.remove_source(args.target)
        led.save(("ledger",))
        emit(refreshed(led, {"removed_transactions": n}))
    elif args.action == "delete":
        if not args.yes:
            return fail("this deletes the ledger (its files, then the folder if empty); repeat with --yes once the user has confirmed")
        if not led.dir.exists():
            emit({"deleted": False, "ledger": str(led.dir), "note": "there is no ledger folder here; nothing was deleted"})
            return 0
        if not led.exists():
            return fail(f"{led.dir} holds no ledger.json, so it isn't a StatementAnalyser ledger; nothing was deleted")
        removed, kept = led.delete_files()
        emit({"deleted": not kept, "ledger": str(led.dir), "files_removed": removed,
              **({"kept": kept, "note": "other files in this folder were left alone"} if kept else {})})
    return 0


# -------------------------------------------------------------------- view --

FOCUS_KEYS = ("month", "period", "from_", "to", "merchant", "category", "account", "text", "direction")


def dashboard_path(led, state) -> Path:
    return Path(state.get("out") or led.dir / sa_view.DEFAULT_NAME)


def focus_figure(txns, filters: dict):
    """The exact figure for a pinned answer, from the filters it was asked with."""
    ns = argparse.Namespace(currency=None, merchant=filters.get("merchant"), text=filters.get("text"),
                            category=filters.get("category"), direction=filters.get("direction"),
                            account=filters.get("account"), min=None, max=None, all=bool(filters.get("all")),
                            by=None, month=filters.get("month"), period=None,
                            from_=None if filters.get("month") else filters.get("from"),
                            to=None if filters.get("month") else filters.get("to"))
    res = q_total(txns, ns)
    return {"readable": res["readable"], "net_spend": res["net_spend"], "money_out": res["money_out"],
            "money_in": res["money_in"], "count": res["count"],
            "detail": (f"{res['count']} transactions, {res['first']} to {res['last']}. {res['scope'][0].upper()}{res['scope'][1:]}."
                       if res["count"] else "No transactions match.")}


def refresh_figures(txns, state) -> None:
    """Recompute pinned answers so they never disagree with the ledger after a fix or a new import."""
    for item in [state.get("focus")] + list(state.get("notes", [])):
        if item and item.get("figure") and item.get("filters"):
            try:
                item["figure"] = focus_figure(txns, item["filters"])
            except ValueError:
                pass


def render_dashboard(led, state):
    if not led.txns:
        return None
    refresh_figures(led.txns, state)
    a = analyse(led.txns, led.statements, budgets=led.budgets, goals=led.goals)
    path = dashboard_path(led, state)
    sa_view.write_page(path, a, led.txns, state, MERCHANT_GROUPS, led.dir)
    return path


def refreshed(led, out: dict) -> dict:
    """Re-render the dashboard after a change, if the user has one."""
    state = sa_view.load_state(led.dir)
    path = dashboard_path(led, state)
    if path.exists():
        try:
            render_dashboard(led, state)
            sa_view.save_state(led.dir, state)
            out["dashboard_refreshed"] = str(path)
        except (ValueError, OSError) as e:
            out["dashboard_error"] = str(e)
    return out


def focus_command(args) -> str:
    parts = ["finance.py", "ask", "total"]
    flags = {"month": "--month", "period": "--period", "from_": "--from", "to": "--to", "merchant": "--merchant",
             "category": "--category", "account": "--account", "text": "--text", "direction": "--direction"}
    for k, flag in flags.items():
        v = getattr(args, k, None)
        if v:
            parts += [flag, shlex.quote(str(v))]
    if args.all:
        parts.append("--all")
    return " ".join(parts)


def cmd_view(args) -> int:
    led = Ledger(args.ledger)
    if not led.exists() or not led.txns:
        return fail(f"no ledger at {led.dir}; import a statement first")
    state = sa_view.load_state(led.dir)
    state.setdefault("notes", [])
    if args.out:
        state["out"] = str(Path(args.out).resolve())
    if args.clear_notes:
        state["notes"] = []
    filtered = any(getattr(args, k, None) for k in FOCUS_KEYS) or args.all
    if filtered or args.title or args.note or args.highlight:
        try:
            start, end = period_bounds(args)
        except ValueError as e:
            return fail(str(e))
        filters = {"merchant": args.merchant, "category": args.category, "account": args.account,
                   "text": args.text, "direction": args.direction, "all": bool(args.all),
                   "from": start.isoformat() if start else None, "to": end.isoformat() if end else None}
        if args.month:
            filters["month"] = args.month
        focus = {"stamp": datetime.now().strftime("%Y%m%d%H%M%S%f"),
                 "at": datetime.now().isoformat(timespec="seconds"),
                 "title": sa_view.clean_note(args.title), "note": sa_view.clean_note(args.note),
                 "filters": {k: v for k, v in filters.items() if v},
                 "figure": None,
                 "command": focus_command(args) if filtered else None,
                 "highlight": [i.strip() for i in (args.highlight or "").split(",") if i.strip()]}
        if filtered:
            try:
                focus["figure"] = focus_figure(led.txns, focus["filters"])
            except ValueError as e:
                return fail(str(e))
        state["focus"] = focus
        if (args.title or args.note) and not args.no_pin:
            state["notes"] = (state["notes"] + [focus])[-sa_view.MAX_NOTES:]
    elif args.reset:
        state["focus"] = None
    try:
        path = render_dashboard(led, state)
    except ValueError as e:
        return fail(str(e))
    sa_view.save_state(led.dir, state)
    focus = state.get("focus")
    emit({"written": str(path), "open": path.resolve().as_uri(),
          "focus": {k: focus.get(k) for k in ("title", "figure", "command")} if focus else None,
          "pinned_answers": len(state["notes"]),
          "tip": "Open the file in a browser. It refreshes itself on disk after import, rule, set, budget and goal; "
                 "the viewer reloads the page to see changes."})
    return 0


# --------------------------------------------------------------------- cli --

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger", type=Path, default=default_ledger_dir(), help="ledger folder (default ./finance-ledger)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_file_opts(p):
        p.add_argument("--type", choices=["bank", "credit_card"], help="statement type for CSV/XLSX (default bank)")
        p.add_argument("--institution", help="bank or card issuer name")
        p.add_argument("--last4", help="last 4 digits of the account or card")
        p.add_argument("--currency", help="ISO code, e.g. INR, USD (default INR)")
        p.add_argument("--date-order", choices=["dmy", "mdy"], help="for numeric dates if ambiguous")
        p.add_argument("--sign", choices=["negative-debit", "negative-credit"],
                       help="meaning of negative amounts in a single amount column")

    def add_period(p):
        p.add_argument("--month", help="YYYY-MM")
        p.add_argument("--period", help="YYYY, YYYY-MM, FY2026-27 or START:END")
        p.add_argument("--from", dest="from_", help="start date or month")
        p.add_argument("--to", help="end date or month")

    p = sub.add_parser("import", help="add statements to the ledger")
    p.add_argument("files", nargs="+")
    add_file_opts(p)
    p.set_defaults(fn=cmd_import)

    p = sub.add_parser("check", help="validate files, save nothing")
    p.add_argument("files", nargs="+")
    add_file_opts(p)
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("report", help="write the report")
    p.add_argument("files", nargs="*", help="analyse these files without saving them (default: the ledger)")
    add_file_opts(p)
    add_period(p)
    p.add_argument("--fy", help="Indian financial year for the tax checklist, e.g. FY2026-27")
    p.add_argument("--account", help="only accounts whose label contains this, e.g. 9999")
    p.add_argument("--out", default="statement-report")
    p.add_argument("--format", default="md,html,json,csv")
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("ask", help="answer a question")
    p.add_argument("view", choices=sorted(["total", "top", "list", "compare", "trend", "search", "categories",
                                           "accounts"] + list(ANALYSIS_VIEWS)))
    p.add_argument("words", nargs="*", help="search words (for `search`)")
    p.add_argument("--files", nargs="*", help="query these files instead of the ledger")
    add_file_opts(p)
    add_period(p)
    p.add_argument("--fy")
    p.add_argument("--merchant", help="text in merchant or description; comma for several; "
                                      "@food-delivery, @quick-commerce, @ride-hailing, @streaming, @online-shopping")
    p.add_argument("--category", help="category name(s), comma separated")
    p.add_argument("--text", help="text in the description")
    p.add_argument("--account", help="text in the account label, e.g. 9999")
    p.add_argument("--direction", choices=["debit", "credit"])
    p.add_argument("--min", type=float)
    p.add_argument("--max", type=float)
    p.add_argument("--all", action="store_true", help="include non-spending rows (income, card payments, investments)")
    p.add_argument("--by", choices=["merchant", "category", "month", "year", "account", "weekday", "day", "transaction"])
    p.add_argument("--a", help="first period for compare")
    p.add_argument("--b", help="second period for compare")
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--sort", choices=["date", "amount", "recent"], default="date")
    p.set_defaults(fn=cmd_ask)

    p = sub.add_parser("rule", help="categorisation rules")
    p.add_argument("action", choices=["add", "list", "remove"])
    p.add_argument("--match", help="text to look for in description or merchant")
    p.add_argument("--category")
    p.add_argument("--merchant", help="clean merchant name to show")
    p.add_argument("--direction", choices=["debit", "credit"])
    p.add_argument("--regex", action="store_true")
    p.set_defaults(fn=cmd_rule)

    p = sub.add_parser("set", help="set the category of transactions by id")
    p.add_argument("ids", nargs="+")
    p.add_argument("--category", required=True)
    p.add_argument("--merchant")
    p.set_defaults(fn=cmd_set)

    p = sub.add_parser("budget", help="monthly budgets")
    p.add_argument("action", choices=["set", "list", "remove"])
    p.add_argument("category", nargs="?", help="category name or Total")
    p.add_argument("amount", nargs="?", type=float)
    p.set_defaults(fn=cmd_budget)

    p = sub.add_parser("goal", help="savings goals")
    p.add_argument("action", choices=["add", "list", "update", "remove"])
    p.add_argument("--name")
    p.add_argument("--target", type=float)
    p.add_argument("--by", help="YYYY-MM-DD")
    p.add_argument("--saved", type=float)
    p.set_defaults(fn=cmd_goal)

    p = sub.add_parser("view", help="write the interactive dashboard, optionally focused on a question")
    add_period(p)
    p.add_argument("--merchant", help="as for ask; @groups allowed")
    p.add_argument("--category")
    p.add_argument("--account")
    p.add_argument("--text")
    p.add_argument("--direction", choices=["debit", "credit"])
    p.add_argument("--all", action="store_true")
    p.add_argument("--currency")
    p.add_argument("--title", help="the question being answered, shown at the top")
    p.add_argument("--note", help="your short answer, shown under the figure and pinned to Chat answers")
    p.add_argument("--highlight", help="transaction ids to highlight, comma separated")
    p.add_argument("--no-pin", action="store_true", help="show the focus without adding it to Chat answers")
    p.add_argument("--reset", action="store_true", help="drop the current focus")
    p.add_argument("--clear-notes", action="store_true", help="remove all pinned answers")
    p.add_argument("--out", help="where to write it (default <ledger>/dashboard.html)")
    p.set_defaults(fn=cmd_view)

    p = sub.add_parser("ledger", help="ledger housekeeping")
    p.add_argument("action", choices=["info", "export", "remove-source", "delete"])
    p.add_argument("target", nargs="?")
    p.add_argument("--out")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(fn=cmd_ledger)
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd in {"budget"} and args.action != "list" and not args.category:
        return fail("give a category")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
