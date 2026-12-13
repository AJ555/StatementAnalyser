"""Write reports: Markdown, self-contained HTML (inline SVG charts), CSV."""
from __future__ import annotations

import csv
import html
import json
import os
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
    from datetime import datetime
    now = datetime.now()
    L.append(f"\n---\n_Snapshot made {now.day} {now.strftime('%b %Y, %H:%M')}; fixes and new statements show up on the "
             f"live dashboard, or run the report again. {DISCLAIMER}_")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------- html --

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


def _short(v: float, cur: str = "") -> str:
    units = ((1e7, "Cr"), (1e5, "L"), (1e3, "k")) if cur == "INR" else ((1e6, "M"), (1e3, "k"))
    for div, suf in units:
        if v >= div:
            return f"{v / div:.1f}".rstrip("0").rstrip(".") + suf
    return f"{v:.0f}"


DETAIL_CSS = r"""
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg)}
.page{max-width:1040px;margin:0 auto;padding:28px 22px 80px;display:flex;flex-direction:column;gap:76px}
.topbar{display:flex;flex-wrap:wrap;gap:10px 16px;justify-content:space-between;align-items:center;margin-bottom:-48px}
.snap{font-size:12.5px;color:var(--muted);max-width:620px}
.story .bars{display:flex;flex-direction:column;gap:4px}
.story details.cat{border-radius:12px}
.story details.cat[open]{background:var(--surface)}
.story details.cat summary{list-style:none;display:grid;grid-template-columns:minmax(110px,170px) minmax(60px,1fr) 8.5em 3em;gap:14px;align-items:center;
 padding:10px 12px;border-radius:12px;cursor:pointer;min-height:44px}
.story details.cat summary::-webkit-details-marker{display:none}
.story details.cat summary:hover{background:var(--surface-2)}
.story .track{height:14px;background:var(--c0);border-radius:4px;overflow:hidden}
.story .fill{display:block;height:100%;background:var(--accent-fill);border-radius:0 4px 4px 0}
.story .num{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.story .pct{color:var(--muted);min-width:42px}
.story details.cat ul{list-style:none;margin:0;padding:4px 12px 14px;display:flex;flex-direction:column;gap:6px}
.story details.cat li{display:flex;justify-content:space-between;gap:12px;color:var(--text-2);font-size:15px}
.story .grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:20px}
.story .card{border:1px solid var(--line);background:var(--surface);border-radius:18px;padding:20px;display:flex;flex-direction:column;gap:12px;min-width:0}
.story .card h3{margin:0;font-size:17px}
.story .card.wide{grid-column:1/-1}
/* scroll boxes show a shadow on the side that has more to see */
.story .scroll{overflow-x:auto;background:linear-gradient(to right,var(--surface) 30%,transparent) left/28px 100% no-repeat local,
 linear-gradient(to left,var(--surface) 30%,transparent) right/28px 100% no-repeat local,
 radial-gradient(farthest-side at 0 50%,rgba(0,0,0,.28),transparent) left/12px 100% no-repeat scroll,
 radial-gradient(farthest-side at 100% 50%,rgba(0,0,0,.28),transparent) right/12px 100% no-repeat scroll}
.story table{width:100%;border-collapse:separate;border-spacing:0;font-size:15px}
.story th{font-weight:500;color:var(--muted);font-size:12.5px;text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
.story td{padding:10px;border-bottom:1px solid var(--line-2);vertical-align:top}
.story td.num,.story td.nw{white-space:nowrap}
.story tbody tr:last-child td{border-bottom:0}
.story .tag{font-size:12.5px;font-weight:600;white-space:nowrap}
.story .t-good,.story .t-ok,.story .t-on-track,.story .t-reached{color:var(--good)}
.story .t-watch,.story .t-at-risk,.story .t-stretch{color:var(--warn)}
.story .t-act,.story .t-over,.story .t-off-track{color:var(--bad)}
.story .t-unknown{color:var(--muted)}
.story .mbars svg text{fill:var(--muted);font-size:12px}
.story .mbars .mchart-narrow text{font-size:15px}.story .mchart-narrow{display:none}
.story .mbars .grid{stroke:var(--line)}.story .mbars .b1{fill:var(--accent-fill)}.story .mbars .b2{fill:var(--in)}
.story .key{display:flex;gap:16px;font-size:13px;color:var(--muted)}
.story .key span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}
.story .key .k1::before{background:var(--accent-fill)}.story .key .k2::before{background:var(--in)}
.story .note{font-size:13px;color:var(--muted);margin:0}
.story footer{font-size:13px;color:var(--muted);border-top:1px solid var(--line);padding-top:18px}
@media (max-width:600px){
 .page{gap:60px;padding-top:20px}.topbar{margin-bottom:-36px}
 .story details.cat summary{grid-template-columns:1fr 8.5em 3em;row-gap:6px}
 .story details.cat summary .track{grid-column:1/-1;grid-row:2}
 .story .mchart-wide{display:none}.story .mchart-narrow{display:block}
 .story .scroll table{min-width:560px}
 .story .card.wide .scroll table{min-width:720px}
}
"""


def _tag(status: str) -> str:
    return f'<span class="tag t-{status.replace(" ", "-")}">{STATUS_WORD.get(status, status)}</span>'


def _rows(headers, rows, numeric=(), nowrap=()):
    cls = lambda i: " class=num" if i in numeric else (" class=nw" if i in nowrap else "")
    th = "".join(f'<th scope="col"{" class=num" if i in numeric else ""}>{html.escape(h)}</th>' for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(f'<td{cls(i)}>{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def _mon(ym: str) -> str:
    """'2026-10' -> 'Oct 26'."""
    y, mo = ym.split("-")
    return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][int(mo) - 1] + " " + y[2:]


def _month_svg(months: list, cur: str, W: int = 640, H: int = 230, cls: str = "mchart-wide") -> str:
    """Grouped bars. The narrow variant (W=360) is drawn for phones rather than shrinking the wide one."""
    if len(months) < 2:
        return ""
    left, bottom, top = (56, 26, 10) if W >= 500 else (46, 30, 12)
    every = max(1, -(-len(months) // (12 if W >= 500 else 6)))  # thin out month labels when crowded
    pw, ph = W - left - 8, H - bottom - top
    vmax = max(max(m["spend"], m["income"]) for m in months) or 1
    step = 10 ** max(len(str(int(vmax / 4))) - 1, 0)
    nice = next(s * step for s in (1, 2, 2.5, 5, 10) if s * step * 4 >= vmax)
    band = pw / len(months)
    bw = min(22, band / 2 - 4)
    lakh = cur == "INR" and nice * 4 >= 1e5  # once the axis reaches 1L, every tick is in lakh (0.5L, not 50k)
    tick = (lambda v: "0" if not v else f"{v / 1e5:.2f}".rstrip("0").rstrip(".") + "L") if lakh else (lambda v: _short(v, cur))
    out = [f'<svg class="{cls}" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Spending and money in by month">']
    for i in range(5):
        y = top + ph - ph * i / 4
        out.append(f'<line class="grid" x1="{left}" x2="{W - 8}" y1="{y:.1f}" y2="{y:.1f}"/>'
                   f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{tick(nice * i)}</text>')
    for i, m in enumerate(months):
        cx = left + band * i + band / 2
        hs, hi = ph * max(m["spend"], 0) / (nice * 4), ph * m["income"] / (nice * 4)
        base = top + ph
        tip = html.escape(f"{m['month']}{'' if m['complete'] else ' (partial)'}: spent {money(m['spend'], cur)}, "
                          f"money in {money(m['income'], cur)}")
        out.append(f'<g><title>{tip}</title>'
                   + _rounded_bar(cx - bw - 1, base - hs, bw, hs, cls="b1")
                   + _rounded_bar(cx + 1, base - hi, bw, hi, cls="b2")
                   + (f'<text x="{cx:.1f}" y="{H - 8}" text-anchor="middle">{_mon(m["month"])}{"" if m["complete"] else "*"}</text>'
                      if i % every == 0 else "") + '</g>')
    out.append("</svg>")
    return "".join(out)


def render_html(a: dict, problems: list, txns=None) -> str:
    from sa_analysis import is_refund, is_spend, signed_spend, spend_cat
    from sa_story import (STORY_CSS, STORY_HTML, STORY_JS, THEME_HEAD_JS, THEME_TOGGLE_HTML, THEME_TOGGLE_JS,
                          story_json)

    cur, e = a["currency"], html.escape
    from datetime import datetime
    now = datetime.now()
    made = f"{now.day} {now.strftime('%b %Y, %H:%M')}"
    m = lambda x: e(money(x, cur))
    txns = [t for t in (txns or []) if t["currency"] == cur]
    by_cat_merchant = {}
    for t in txns:
        if is_spend(t) or is_refund(t):
            d = by_cat_merchant.setdefault(spend_cat(t), {})
            d[t["merchant"]] = d.get(t["merchant"], 0.0) + signed_spend(t)
    D = []
    cats = [c for c in a["by_category"] if c["net"] > 0]
    top = cats[0]["net"] if cats else 1
    rows = []
    for c in cats:
        merchants = sorted(by_cat_merchant.get(c["category"], {}).items(), key=lambda kv: -kv[1])[:6]
        inner = "".join(f"<li><span>{e(k)}</span><span class=num>{m(v)}</span></li>" for k, v in merchants)
        rows.append(f'<details class="cat"><summary><span>{e(c["category"])}</span>'
                    f'<span class="track"><span class="fill" style="width:{c["net"] / top * 100:.1f}%"></span></span>'
                    f'<span class="num">{m(c["net"])}</span><span class="num pct">{c["share"]:.0%}</span></summary>'
                    f'<ul>{inner or "<li>Details in transactions.csv</li>"}</ul></details>')
    D.append('<section aria-labelledby="d-cat"><h2 id="d-cat">Where it went</h2>'
             '<p class="sub">Tap a category to see who you paid.</p><div class="bars">' + "".join(rows) + "</div></section>")
    if len(a["by_month"]) > 1:
        mom = a.get("month_over_month")
        moves = ""
        if mom and mom["changes"]:
            moves = (f'<p class="note">{e(mom["from"])} → {e(mom["to"])}: '
                     + "; ".join(f'{e(c["category"])} {"+" if c["change"] > 0 else ""}{m(c["change"])}' for c in mom["changes"][:4]) + ".</p>")
        D.append('<section aria-labelledby="d-mon"><h2 id="d-mon">Month by month</h2><div class="card mbars">'
                 '<div class="key"><span class="k1">Spent</span><span class="k2">Money in</span></div>'
                 + _month_svg(a["by_month"], cur) + _month_svg(a["by_month"], cur, 360, 250, "mchart-narrow")
                 + ('<p class="note">* partial month</p>' if any(not x["complete"] for x in a["by_month"]) else "")
                 + moves + "</div></section>")
    cards = []
    if a["recurring"]:
        rr = [[e(r["merchant"]), e(r["cadence"]), m(r["monthly_cost"]), e(r["next_expected"] or "—"),
               e("; ".join(filter(None, [f"was {money(r['price_change']['from'], cur)}" if r.get("price_change") else "",
                                         "also on " + ", ".join(r["also_on"]) if r.get("also_on") else "",
                                         r["status"] if r["status"] != "active" else ""])))] for r in a["recurring"]]
        cards.append('<div class="card wide"><h3>Recurring payments</h3>'
                     + _rows(["Merchant", "How often", "Per month", "Next", "Notes"], rr, numeric=(2,), nowrap=(1, 3)) + "</div>")
    if a["budgets"]:
        cards.append('<div class="card"><h3>Budgets</h3>' + _rows(["Category", "Spent", "Budget", "Status"],
                     [[e(b["category"]), m(b["spent"]), m(b["limit"]), _tag(b["status"])] for b in a["budgets"]], numeric=(1, 2)) + "</div>")
    cards.append('<div class="card"><h3>Financial health</h3>' + _rows(["Measure", "You", "Status"],
                 [[e(h["metric"]), e(h["display"]), _tag(h["status"])] for h in a["health"]]) + "</div>")
    if a["fees"]["items"]:
        cards.append(f'<div class="card wide"><h3>Fees and charges: {m(a["fees"]["total"])}</h3>' + _rows(["Date", "What", "Amount"],
                     [[e(f["date"]), e(f["description"]), m(f["amount"])] for f in a["fees"]["items"]], numeric=(2,), nowrap=(0,)) + "</div>")
    debt = a["debt"]
    if debt["cards"]:
        cards.append('<div class="card"><h3>Cards</h3>' + _rows(["Card", "Total due", "Minimum", "Due"],
                     [[e(c["account"] or ""), m(c["total_due"]) if c.get("total_due") is not None else "—",
                       m(c["minimum_due"]) if c.get("minimum_due") is not None else "—", e(c.get("due_date") or "—")]
                      for c in debt["cards"]], numeric=(1, 2), nowrap=(0, 3)) + "</div>")
    tax = a.get("tax")
    if tax and tax["items"]:
        cards.append(f'<div class="card"><h3>Tax checklist ({e(tax["financial_year"])})</h3>' + _rows(["Section", "What", "Paid"],
                     [[e(x["section"]), e(x["item"]), m(x["total"])] for x in tax["items"]], numeric=(2,))
                     + f'<p class="note">{e(tax["caveat"])}</p></div>')
    D.append('<section aria-labelledby="d-det"><h2 id="d-det">The details</h2><div class="grid2">' + "".join(cards) + "</div></section>")
    if problems:
        D.append('<section aria-labelledby="d-chk"><h2 id="d-chk">Data checks</h2><ul class="more">'
                 + "".join(f"<li>{e(p)}</li>" for p in problems) + "</ul></section>")
    details = '<div class="story">' + "".join(D) + f'<footer>{e(DISCLAIMER)} Everything on this page stays on your computer.</footer></div>'
    money_js = ("function(x){const S={INR:'₹',USD:'$',EUR:'€',GBP:'£',AED:'AED ',SGD:'S$',AUD:'A$',CAD:'C$',JPY:'¥'};"
                "const c=" + json.dumps(cur) + ";const s=x<0?'-':'';x=Math.abs(x||0);const y=S[c]??(c+' ');"
                "if(c==='INR'){let[w,f]=x.toFixed(2).split('.');const t=w.slice(-3);let h=w.slice(0,-3);"
                "if(h)h=h.replace(/\\B(?=(\\d{2})+(?!\\d))/g,',')+',';return s+y+h+t+'.'+f;}"
                "return s+y+x.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});}")
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><meta name=\"color-scheme\" content=\"dark light\">"
            f"<script>{THEME_HEAD_JS}</script>"
            f"<title>Money report · {e(a['period']['from'])} to {e(a['period']['to'])}</title>"
            f"<style>{STORY_CSS}{DETAIL_CSS}</style></head><body><main class=\"page\">"
            f"<div class=\"topbar\"><p class=\"snap\">Snapshot made {e(made)} from {len(txns)} transactions. "
            "Fixes and new statements show up on the live dashboard, or run the report again.</p>"
            f"{THEME_TOGGLE_HTML}</div>"
            f"<noscript><p style=\"color:var(--text)\">Turn on JavaScript to see the calendar and what-if tools; the details below work without it.</p></noscript>"
            f"{STORY_HTML}{details}</main>"
            f"<script id=\"story-data\" type=\"application/json\">{story_json(a, txns)}</script>"
            f"<script>{THEME_TOGGLE_JS}{STORY_JS}\nrenderStory(JSON.parse(document.getElementById('story-data').textContent),{money_js});</script>"
            "</body></html>\n")


# -------------------------------------------------------------------- csv --

TXN_FIELDS = ["date", "description", "merchant", "category", "direction", "amount", "currency",
              "account_label", "balance", "category_source", "source_file", "id"]


def write_csv(path: Path, rows: list, fields: list) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _private(paths: list) -> None:
    """Reports hold transactions, so keep them readable by the owner only, like the ledger."""
    for p in paths:
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass


def write_outputs(a: dict, txns: list, problems: list, out: Path, formats: set) -> list:
    out.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(out, 0o700)
    except OSError:
        pass
    old_umask = os.umask(0o077)  # new files are created owner-only
    try:
        written = _write_all(a, txns, problems, out, formats)
    finally:
        os.umask(old_umask)
    _private(written)  # files from an earlier run keep their old mode, so set it again
    return [str(p) for p in written]


def _write_all(a: dict, txns: list, problems: list, out: Path, formats: set) -> list:
    written = []
    if "md" in formats:
        (out / "report.md").write_text(render_markdown(a, problems), encoding="utf-8")
        written.append(out / "report.md")
    if "html" in formats:
        (out / "report.html").write_text(render_html(a, problems, txns), encoding="utf-8")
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
    return written
