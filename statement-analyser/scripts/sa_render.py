"""Write reports: Markdown, self-contained HTML (inline SVG charts), CSV."""
from __future__ import annotations

import csv
import html
import json
from pathlib import Path

from sa_core import money

DISCLAIMER = ("Figures come only from the statements provided. This is spending analysis, "
              "not financial, tax or investment advice.")
STATUS_WORD = {"good": "Good", "watch": "Watch", "act": "Act", "unknown": "n/a",
               "ok": "On track", "at risk": "At risk", "over": "Over", "on track": "On track",
               "stretch": "Stretch", "off track": "Off track", "reached": "Reached"}


def pct(x) -> str:
    return f"{x:.0%}" if x is not None else "n/a"


# --------------------------------------------------------------- markdown --

def render_markdown(a: dict, problems: list) -> str:
    cur, t = a["currency"], a["totals"]
    m = lambda x: money(x, cur)
    L = ["# Money report\n",
         f"**Accounts:** {', '.join(a['accounts'])}  ",
         f"**Period:** {a['period']['from']} to {a['period']['to']} ({len(a['period']['months'])} month(s))  ",
         f"**Spent:** {m(t['spend'])} across {t['spend_transactions']} payments"
         + (f" (after {m(t['refunds'])} of refunds and cashback)" if t["refunds"] else "") + "  "]
    if t["income"]:
        L.append(f"**Money in:** {m(t['income'])}, so net {m(t['net'])}"
                 + (f" (savings rate {pct(t['savings_rate'])})" if t["savings_rate"] is not None else "") + "  ")
    L.append(f"**Typical month:** spend {m(t['monthly_avg_spend'])}"
             + (f", income {m(t['monthly_avg_income'])}" if t["monthly_avg_income"] else "") + "  ")
    if a["potential_monthly_saving"]:
        L.append(f"**Possible saving:** about {m(a['potential_monthly_saving'])} a month  ")
    if a["other_currencies"]:
        L.append(f"_Also in the ledger: {', '.join(a['other_currencies'])} transactions, reported separately with --currency._  ")

    if a["insights"]:
        L.append("\n## What to do\n")
        for i, s in enumerate(a["insights"], 1):
            est = f" **Saves about {m(s['estimated_monthly_saving'])} a month.**" if s["estimated_monthly_saving"] else ""
            L.append(f"{i}. {s['insight']}{est}")

    L.append("\n## Financial health\n")
    L.append("| Measure | You | Status | Aim |\n| --- | --- | --- | --- |")
    for h in a["health"]:
        L.append(f"| {h['metric']} | {h['display']} | {STATUS_WORD.get(h['status'], h['status'])} | {h['target']} |")

    if a["forecast"]:
        f = a["forecast"]
        L.append("\n## This month so far\n")
        L.append(f"{f['month']}, day {f['days_elapsed']} of {f['days_in_month']}: spent {m(f['spent_so_far'])}, "
                 f"heading for about **{m(f['projected_total'])}** (a usual month is {m(f['usual_month'])}; "
                 f"estimate from the {f['method']}).")

    if a["budgets"]:
        L.append("\n## Budgets\n")
        L.append("| Category | Month | Budget | Spent | Projected | Status |\n| --- | --- | ---: | ---: | ---: | --- |")
        for b in a["budgets"]:
            L.append(f"| {b['category']} | {b['month']} | {m(b['limit'])} | {m(b['spent'])} | {m(b['projected'])} | "
                     f"{STATUS_WORD[b['status']]} |")

    L.append("\n## Where the money went\n")
    L.append("| Category | Spent | Share | Typical month |\n| --- | ---: | ---: | ---: |")
    for c in a["by_category"]:
        L.append(f"| {c['category']} | {m(c['net'])} | {pct(c['share'])} | {m(c['monthly_avg'])} |")

    if len(a["by_month"]) > 1:
        L.append("\n## By month\n")
        L.append("| Month | Spent | Money in | Net |\n| --- | ---: | ---: | ---: |")
        for r in a["by_month"]:
            flag = "" if r["complete"] else " (partial)"
            L.append(f"| {r['month']}{flag} | {m(r['spend'])} | {m(r['income'])} | {m(r['net'])} |")
    mom = a["month_over_month"]
    if mom and mom["changes"]:
        L.append(f"\n**{mom['from']} → {mom['to']}:** spending {m(mom['spend_from'])} → {m(mom['spend_to'])}. Biggest moves: "
                 + "; ".join(f"{c['category']} {'+' if c['change'] > 0 else ''}{m(c['change'])}" for c in mom["changes"][:4]) + ".")

    L.append("\n## Top merchants\n")
    L.append("| Merchant | Category | Times | Total |\n| --- | --- | ---: | ---: |")
    for e in a["top_merchants"]:
        L.append(f"| {e['merchant']} | {e['category']} | {e['count']} | {m(e['total'])} |")

    if a["recurring"]:
        L.append("\n## Recurring payments\n")
        L.append("| Merchant | Category | How often | Usual | Per month | Next expected | Notes |\n"
                 "| --- | --- | --- | ---: | ---: | --- | --- |")
        for r in a["recurring"]:
            notes = []
            if r.get("price_change"):
                pc = r["price_change"]
                notes.append(f"price {m(pc['from'])} → {m(pc['to'])}")
            if r.get("also_on"):
                notes.append("also on " + ", ".join(r["also_on"]))
            if r["status"] != "active":
                notes.append(r["status"])
            L.append(f"| {r['merchant']} | {r['category']} | {r['cadence']} | {m(r['typical_amount'])} | "
                     f"{m(r['monthly_cost'])} | {r['next_expected'] or '—'} | {'; '.join(notes)} |")

    if a["fees"]["items"]:
        L.append(f"\n## Fees and charges: {m(a['fees']['total'])}\n")
        for f in a["fees"]["by_type"]:
            L.append(f"- {f['type']}: {m(f['total'])}")
        L.append("")
        for f in a["fees"]["items"]:
            L.append(f"  - {f['date']} {f['description']} ({m(f['amount'])})")

    debt = a["debt"]
    if debt["cards"] or debt["emi_monthly"] or debt["interest_paid"]:
        L.append("\n## Cards and loans\n")
        for c in debt["cards"]:
            bits = [f"total due {m(c['total_due'])}" if c.get("total_due") is not None else None,
                    f"minimum {m(c['minimum_due'])}" if c.get("minimum_due") is not None else None,
                    f"due {c['due_date']}" if c.get("due_date") else None]
            L.append(f"- {c['account']} (statement to {c['statement_end']}): " + ", ".join(b for b in bits if b))
        if debt["emi_monthly"]:
            L.append(f"- EMIs: about {m(debt['emi_monthly'])} a month"
                     + (f", {pct(debt['emi_to_income'])} of income" if debt["emi_to_income"] is not None else ""))
        if debt["interest_paid"]:
            L.append(f"- Interest paid: {m(debt['interest_paid'])}. Paying only the minimum keeps this going.")
        if debt["late_fees"]:
            L.append(f"- Late fees: {m(debt['late_fees'])}")

    if a["goals"]:
        L.append("\n## Goals\n")
        L.append("| Goal | Target | Saved | By | Needed a month | Status |\n| --- | ---: | ---: | --- | ---: | --- |")
        for g in a["goals"]:
            L.append(f"| {g['name']} | {m(g['target'])} | {m(g['saved'])} | {g['by']} | {m(g['needed_per_month'])} | "
                     f"{STATUS_WORD[g['status']]} |")
        gs = a["goals_summary"]
        L.append(f"\nAll goals need {m(gs['needed_per_month'])} a month; you usually have {m(gs['average_surplus'])} left over. Earlier deadlines are funded first.")

    if a["anomalies"]:
        L.append("\n## Unusual payments\n")
        for x in a["anomalies"]:
            L.append(f"- {x['date']} {x['merchant']} {m(x['amount'])}: {x['reason']}")
    if a["duplicates"]:
        L.append("\n## Possible duplicate charges\n")
        for x in a["duplicates"]:
            L.append(f"- {x['merchant']} {m(x['amount'])} on {' and '.join(x['dates'])} ({x['account']})")

    tax = a.get("tax")
    if tax and tax["items"]:
        L.append(f"\n## Tax checklist ({tax['financial_year']})\n")
        L.append("| Section | What | Paid so far | Note |\n| --- | --- | ---: | --- |")
        for x in tax["items"]:
            L.append(f"| {x['section']} | {x['item']} | {m(x['total'])} | {x['note']} |")
        L.append(f"\n_{tax['caveat']}_")

    if problems:
        L.append("\n## Data checks\n")
        for p in problems:
            L.append(f"- {p}")
    L.append(f"\n---\n_{DISCLAIMER}_")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------- html --

CSS = """
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;--text-secondary:#666666;
--grid:#e4e4e4;--series-1:#257de0;--series-2:#f47230;--good:#008a17;--warn:#b56e00;--bad:#d23c3c;}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
--surface-2:#222222;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333333;--series-1:#338ced;--series-2:#e76624;
--good:#0aac23;--warn:#d28e05;--bad:#eb6263;}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222222;--text-primary:#efefef;
--text-secondary:#9c9c9c;--grid:#333333;--series-1:#338ced;--series-2:#e76624;--good:#0aac23;--warn:#d28e05;--bad:#eb6263;}
body{margin:0}
.viz-root{background:var(--surface-1);color:var(--text-primary);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;
min-height:100vh;padding:32px 20px}
main{max-width:980px;margin:0 auto}
h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:36px 0 12px}
.sub{color:var(--text-secondary);margin:0 0 24px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.tile{background:var(--surface-2);border-radius:10px;padding:14px 16px}
.tile .k{color:var(--text-secondary);font-size:13px}.tile .v{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--grid);vertical-align:top;white-space:nowrap}
td.w{white-space:normal}.scroll{overflow-x:auto}
th{color:var(--text-secondary);font-weight:500;font-size:13px}td.n,th.n{text-align:right}
ol li{margin:0 0 8px}
.badge{display:inline-flex;gap:6px;align-items:center;font-size:13px;font-weight:500}
.badge::before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.s-good,.s-ok,.s-on-track,.s-reached{color:var(--good)}.s-watch,.s-at-risk,.s-stretch{color:var(--warn)}
.s-act,.s-over,.s-off-track{color:var(--bad)}.s-unknown{color:var(--text-secondary)}
svg text{fill:var(--text-primary);font-size:12px}svg .muted{fill:var(--text-secondary)}
svg .grid{stroke:var(--grid)}svg .bar1{fill:var(--series-1)}svg .bar2{fill:var(--series-2)}
svg rect.hit{fill:transparent}svg g.mark:hover rect.bar1,svg g.mark:hover rect.bar2{opacity:.8}
.legend{display:flex;gap:16px;color:var(--text-secondary);font-size:13px;margin:4px 0 8px}
.legend span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.legend .l1::before{background:var(--series-1)}.legend .l2::before{background:var(--series-2)}
details{margin-top:8px}summary{cursor:pointer;color:var(--text-secondary)}
.foot{color:var(--text-secondary);font-size:13px;margin-top:40px}
"""


def _rounded_bar(x, y, w, h, r=4, horizontal=False, cls="bar1"):
    """Rect with 4px rounded data end and square baseline end."""
    if w <= 0 or h <= 0:
        return ""
    r = min(r, w if horizontal else h, (h if horizontal else w) / 2)
    if horizontal:  # baseline at left
        return (f'<path class="{cls}" d="M{x:.1f},{y:.1f} H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} '
                f'V{y + h - r:.1f} Q{x + w:.1f},{y + h:.1f} {x + w - r:.1f},{y + h:.1f} H{x:.1f} Z"/>')
    return (f'<path class="{cls}" d="M{x:.1f},{y + h:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} '
            f'H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} V{y + h:.1f} Z"/>')


def svg_category_bars(cats: list, cur: str) -> str:
    cats = [c for c in cats if c["net"] > 0][:12]
    if not cats:
        return ""
    label_w, val_w, width, row = 150, 120, 900, 30
    plot = width - label_w - val_w
    top = max(c["net"] for c in cats)
    h = row * len(cats) + 8
    out = [f'<svg viewBox="0 0 {width} {h}" width="100%" role="img" aria-label="Spending by category">']
    for i, c in enumerate(cats):
        y = i * row + 4
        w = plot * c["net"] / top
        tip = html.escape(f"{c['category']}: {money(c['net'], cur)} ({c['share']:.0%}), {c['count']} payments")
        out.append(f'<g class="mark"><title>{tip}</title>'
                   f'<rect class="hit" x="0" y="{y}" width="{width}" height="{row}"/>'
                   f'<text x="{label_w - 10}" y="{y + 19}" text-anchor="end">{html.escape(c["category"])}</text>'
                   + _rounded_bar(label_w, y + 5, w, 20, horizontal=True) +
                   f'<text x="{label_w + w + 8:.1f}" y="{y + 19}">{html.escape(money(c["net"], cur))}'
                   f'<tspan class="muted"> {c["share"]:.0%}</tspan></text></g>')
    out.append("</svg>")
    return "".join(out)


def svg_monthly(months: list, cur: str) -> str:
    if len(months) < 2:
        return ""
    width, height, left, bottom, top_pad = 900, 260, 70, 28, 12
    plot_w, plot_h = width - left - 10, height - bottom - top_pad
    vmax = max(max(m["spend"], m["income"]) for m in months) or 1
    step = 10 ** max(len(str(int(vmax / 4))) - 1, 0)
    nice = next(s * step for s in (1, 2, 2.5, 5, 10) if s * step * 4 >= vmax)
    ticks = [nice * i for i in range(5)]
    vmax = ticks[-1]
    band = plot_w / len(months)
    bw = min(24, band / 2 - 4)
    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Spending and money in by month">']
    for tv in ticks:
        y = top_pad + plot_h - plot_h * tv / vmax
        out.append(f'<line class="grid" x1="{left}" x2="{width - 10}" y1="{y:.1f}" y2="{y:.1f}"/>'
                   f'<text class="muted" x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{_short(tv, cur)}</text>')
    for i, m in enumerate(months):
        cx = left + band * i + band / 2
        hs, hi = plot_h * m["spend"] / vmax, plot_h * m["income"] / vmax
        base = top_pad + plot_h
        tip = html.escape(f"{m['month']}{'' if m['complete'] else ' (partial)'}: spent {money(m['spend'], cur)}, "
                          f"money in {money(m['income'], cur)}, net {money(m['net'], cur)}")
        out.append(f'<g class="mark"><title>{tip}</title>'
                   f'<rect class="hit" x="{cx - band / 2:.1f}" y="{top_pad}" width="{band:.1f}" height="{plot_h}"/>'
                   + _rounded_bar(cx - bw - 1, base - hs, bw, hs, cls="bar1")
                   + _rounded_bar(cx + 1, base - hi, bw, hi, cls="bar2")
                   + f'<text class="muted" x="{cx:.1f}" y="{height - 8}" text-anchor="middle">'
                   f'{m["month"]}{"*" if not m["complete"] else ""}</text></g>')
    out.append("</svg>")
    return "".join(out)


def _short(v: float, cur: str = "") -> str:
    units = ((1e7, "Cr"), (1e5, "L"), (1e3, "k")) if cur == "INR" else ((1e6, "M"), (1e3, "k"))
    for div, suf in units:
        if v >= div:
            return f"{v / div:.1f}".rstrip("0").rstrip(".") + suf
    return f"{v:.0f}"


def _badge(status: str) -> str:
    return f'<span class="badge s-{status.replace(" ", "-")}">{STATUS_WORD.get(status, status)}</span>'


WRAP_HEADERS = {"Notes", "Note", "Description", "Aim", "What", "Merchant"}


def _table(headers, rows, numeric=()):
    cls = ["n" if i in numeric else ("w" if h in WRAP_HEADERS else "") for i, h in enumerate(headers)]
    th = "".join(f'<th class="{cls[i]}">{html.escape(h)}</th>' for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(f'<td class="{cls[i]}">{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def render_html(a: dict, problems: list) -> str:
    cur, t = a["currency"], a["totals"]
    m = lambda x: html.escape(money(x, cur))
    e = html.escape
    P = []
    tiles = [("Spent", m(t["spend"])), ("Money in", m(t["income"])), ("Net", m(t["net"])),
             ("Savings rate", pct(t["savings_rate"])), ("Typical month", m(t["monthly_avg_spend"]))]
    if a["potential_monthly_saving"]:
        tiles.append(("Possible saving / month", m(a["potential_monthly_saving"])))
    P.append('<div class="tiles">' + "".join(f'<div class="tile"><div class="k">{k}</div><div class="v">{v}</div></div>'
                                             for k, v in tiles) + "</div>")
    if a["insights"]:
        P.append("<h2>What to do</h2><ol>" + "".join(
            f"<li>{e(i['insight'])}" + (f" <strong>Saves about {m(i['estimated_monthly_saving'])} a month.</strong>"
                                        if i["estimated_monthly_saving"] else "") + "</li>" for i in a["insights"]) + "</ol>")
    P.append("<h2>Financial health</h2>" + _table(["Measure", "You", "Status", "Aim"],
             [[e(h["metric"]), e(h["display"]), _badge(h["status"]), e(h["target"])] for h in a["health"]]))
    if a["forecast"]:
        f = a["forecast"]
        P.append(f"<h2>This month so far</h2><p>{e(f['month'])}, day {f['days_elapsed']} of {f['days_in_month']}: spent "
                 f"{m(f['spent_so_far'])}, heading for about <strong>{m(f['projected_total'])}</strong> "
                 f"(a usual month is {m(f['usual_month'])}).</p>")
    if a["budgets"]:
        P.append("<h2>Budgets</h2>" + _table(["Category", "Month", "Budget", "Spent", "Projected", "Status"],
                 [[e(b["category"]), e(b["month"]), m(b["limit"]), m(b["spent"]), m(b["projected"]), _badge(b["status"])]
                  for b in a["budgets"]], numeric=(2, 3, 4)))
    P.append("<h2>Where the money went</h2>" + svg_category_bars(a["by_category"], cur))
    P.append("<details><summary>Table view</summary>" + _table(["Category", "Spent", "Share", "Typical month"],
             [[e(c["category"]), m(c["net"]), pct(c["share"]), m(c["monthly_avg"])] for c in a["by_category"]],
             numeric=(1, 2, 3)) + "</details>")
    if len(a["by_month"]) > 1:
        P.append('<h2>By month</h2><div class="legend"><span class="l1">Spent</span><span class="l2">Money in</span></div>'
                 + svg_monthly(a["by_month"], cur)
                 + ('<p class="sub">* partial month</p>' if any(not x["complete"] for x in a["by_month"]) else "")
                 + "<details><summary>Table view</summary>" + _table(["Month", "Spent", "Money in", "Net"],
                 [[e(x["month"]), m(x["spend"]), m(x["income"]), m(x["net"])] for x in a["by_month"]], numeric=(1, 2, 3))
                 + "</details>")
    P.append("<h2>Top merchants</h2>" + _table(["Merchant", "Category", "Times", "Total"],
             [[e(x["merchant"]), e(x["category"]), x["count"], m(x["total"])] for x in a["top_merchants"]], numeric=(2, 3)))
    if a["recurring"]:
        rows = []
        for r in a["recurring"]:
            notes = []
            if r.get("price_change"):
                notes.append(f"price {money(r['price_change']['from'], cur)} → {money(r['price_change']['to'], cur)}")
            if r.get("also_on"):
                notes.append("also on " + ", ".join(r["also_on"]))
            if r["status"] != "active":
                notes.append(r["status"])
            rows.append([e(r["merchant"]), e(r["category"]), e(r["cadence"]), m(r["typical_amount"]),
                         m(r["monthly_cost"]), e(r["next_expected"] or "—"), e("; ".join(notes))])
        P.append("<h2>Recurring payments</h2>" + _table(
            ["Merchant", "Category", "How often", "Usual", "Per month", "Next", "Notes"], rows, numeric=(3, 4)))
    if a["fees"]["items"]:
        P.append(f"<h2>Fees and charges: {m(a['fees']['total'])}</h2>" + _table(["Date", "Description", "Type", "Amount"],
                 [[e(f["date"]), e(f["description"]), e(f["type"]), m(f["amount"])] for f in a["fees"]["items"]], numeric=(3,)))
    if a["goals"]:
        P.append("<h2>Goals</h2>" + _table(["Goal", "Target", "Saved", "By", "Needed a month", "Status"],
                 [[e(g["name"]), m(g["target"]), m(g["saved"]), e(g["by"]), m(g["needed_per_month"]), _badge(g["status"])]
                  for g in a["goals"]], numeric=(1, 2, 4))
                 + f'<p class="sub">All goals together need {m(a["goals_summary"]["needed_per_month"])} a month; '
                   f'a typical month leaves {m(a["goals_summary"]["average_surplus"])}. Earlier deadlines are funded first.</p>')
    if a["anomalies"] or a["duplicates"]:
        items = [f"<li>{e(x['date'])} {e(x['merchant'])} {m(x['amount'])}: {e(x['reason'])}</li>" for x in a["anomalies"]]
        items += [f"<li>Possible duplicate: {e(x['merchant'])} {m(x['amount'])} on {e(' and '.join(x['dates']))}</li>"
                  for x in a["duplicates"]]
        P.append("<h2>Worth a look</h2><ul>" + "".join(items) + "</ul>")
    tax = a.get("tax")
    if tax and tax["items"]:
        P.append(f"<h2>Tax checklist ({e(tax['financial_year'])})</h2>" + _table(["Section", "What", "Paid", "Note"],
                 [[e(x["section"]), e(x["item"]), m(x["total"]), e(x["note"])] for x in tax["items"]], numeric=(2,))
                 + f'<p class="sub">{e(tax["caveat"])}</p>')
    if problems:
        P.append("<h2>Data checks</h2><ul>" + "".join(f"<li>{e(p)}</li>" for p in problems) + "</ul>")
    head = (f"<h1>Money report</h1><p class=\"sub\">{e(', '.join(a['accounts']))} · {e(a['period']['from'])} to "
            f"{e(a['period']['to'])}</p>")
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Money report</title>"
            f"<style>{CSS}</style></head><body><div class=\"viz-root\"><main>{head}{''.join(P)}"
            f"<p class=\"foot\">{e(DISCLAIMER)}</p></main></div></body></html>\n")


# -------------------------------------------------------------------- csv --

TXN_FIELDS = ["date", "description", "merchant", "category", "direction", "amount", "currency",
              "account_label", "balance", "category_source", "source_file", "id"]


def write_csv(path: Path, rows: list, fields: list) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def write_outputs(a: dict, txns: list, problems: list, out: Path, formats: set) -> list:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if "md" in formats:
        (out / "report.md").write_text(render_markdown(a, problems), encoding="utf-8")
        written.append(out / "report.md")
    if "html" in formats:
        (out / "report.html").write_text(render_html(a, problems), encoding="utf-8")
        written.append(out / "report.html")
    if "json" in formats:
        data = dict(a, problems=problems, transactions=txns)
        (out / "analysis.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        written.append(out / "analysis.json")
    if "csv" in formats:
        write_csv(out / "transactions.csv", txns, TXN_FIELDS)
        write_csv(out / "categories.csv", a["by_category"], ["category", "net", "gross", "refunds", "count", "share", "monthly_avg"])
        write_csv(out / "months.csv", a["by_month"], ["month", "spend", "income", "net", "complete"])
        write_csv(out / "recurring.csv", a["recurring"], ["merchant", "category", "account", "cadence", "typical_amount",
                                                          "monthly_cost", "annual_cost", "last_seen", "next_expected", "status"])
        written += [out / n for n in ("transactions.csv", "categories.csv", "months.csv", "recurring.csv")]
    return [str(p) for p in written]
