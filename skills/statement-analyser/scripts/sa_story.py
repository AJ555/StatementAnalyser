"""The "Story" view: a narrative, interactive summary used by report.html and the
dashboard. Python builds a data blob from the analysis; STORY_JS renders it.

Sections: hero (headline + narrative), daily spending calendar (click a day),
leaks (expand for the fix), what-if levers (sliders and toggles that move a goal
date), and goal rings. Self-contained: no network, no external fonts or scripts.
"""
from __future__ import annotations

import calendar as _cal
import json
import re
from collections import defaultdict
from datetime import date, timedelta

from sa_analysis import DISCRETIONARY, is_refund, is_spend, signed_spend, spend_cat
from sa_core import money

LEVER_LABELS = {"Food & Dining": "ordered and ate out", "Shopping": "shopped", "Entertainment": "spent on going out",
                "Travel": "spent on travel", "Personal Care": "spent on personal care"}
TOGGLE_TYPES = {"double_billed", "subscriptions", "fees", "card_interest"}
MAX_WEEKS = 26


def _month_name(m: str) -> str:
    y, mo = map(int, m.split("-"))
    return f"{_cal.month_name[mo]} {y}"


def _short(x: float, cur: str) -> str:
    """Headline amounts: ₹1.7 lakh / ₹2.35 crore for INR, whole units elsewhere."""
    sym = money(0, cur).split("0")[0]
    if cur == "INR" and abs(x) >= 1e5:
        val, unit = (x / 1e7, "crore") if abs(x) >= 1e7 else (x / 1e5, "lakh")
        return f"{sym}{val:.2f}".rstrip("0").rstrip(".") + " " + unit
    return _whole(x, cur)


def _whole(x: float, cur: str) -> str:
    """Rounded to whole units: ₹80,082.88 -> ₹80,083."""
    return money(round(x), cur).split(".")[0]


def story_data(a: dict, txns: list) -> dict:
    cur = a["currency"]
    t = a["totals"]
    rows = sorted([x for x in txns if x["currency"] == cur], key=lambda x: x["date"])
    start, end = date.fromisoformat(a["period"]["from"]), date.fromisoformat(a["period"]["to"])

    # ---- days: totals and what was paid
    days = defaultdict(lambda: {"t": 0.0, "items": []})
    for x in rows:
        if not (is_spend(x) or is_refund(x)):
            continue
        dd = days[x["date"]]
        dd["t"] += signed_spend(x)
        dd["items"].append([x["merchant"], round(signed_spend(x), 2), spend_cat(x)])
    for dd in days.values():
        dd["t"] = round(dd["t"], 2)
        dd["items"].sort(key=lambda i: -abs(i[1]))
        dd["items"] = dd["items"][:6]
    cal_start = max(start, end - timedelta(weeks=MAX_WEEKS) + timedelta(days=1))
    cal_start -= timedelta(days=cal_start.weekday())  # back to Monday
    positives = sorted(v["t"] for k, v in days.items() if v["t"] > 0 and k >= cal_start.isoformat())
    q = lambda p: positives[min(int(len(positives) * p), len(positives) - 1)] if positives else 0
    last_month = end.isoformat()[:7]
    fixed = {"Housing", "EMI & Loans"}  # open on a day that tells a story, not on rent
    recent = [(k, v["t"]) for k, v in days.items() if k.startswith(last_month)]
    pool = [kv for kv in recent if days[kv[0]]["items"] and days[kv[0]]["items"][0][2] not in fixed] or recent
    biggest_day = max(pool, key=lambda kv: kv[1], default=(end.isoformat(), 0))

    # ---- narrative: the odd month out
    avg = t["monthly_avg_spend"] or 0
    cat_month = defaultdict(lambda: defaultdict(float))
    for x in rows:
        if is_spend(x) or is_refund(x):
            cat_month[x["date"][:7]][spend_cat(x)] += signed_spend(x)
    avg_cat = {c["category"]: c["monthly_avg"] for c in a["by_category"]}
    odd = None
    fc = a.get("forecast")
    for m in a["by_month"]:
        val = fc["projected_total"] if fc and fc["month"] == m["month"] else m["spend"]
        if avg and val > 1.25 * avg and (odd is None or val > odd[1]):
            odd = (m["month"], val, fc is not None and fc["month"] == m["month"])
    lines = []
    if t["income"]:
        if cur == "INR":
            lines.append(f"You kept {max(round((t['savings_rate'] or 0) * 100), 0)} paise of every rupee.")
        else:
            lines.append(f"You kept {max(round((t['savings_rate'] or 0) * 100), 0)}% of what came in.")
    if odd:
        jumps = sorted(((c, v - avg_cat.get(c, 0)) for c, v in cat_month[odd[0]].items()), key=lambda kv: -kv[1])
        why = jumps[0][0].lower() if jumps and jumps[0][1] > 0 else "a few large payments"
        verb = "is heading for" if odd[2] else "came to"
        lines.append(f"Most months look alike; {_month_name(odd[0]).split()[0]} is the odd one out: it {verb} "
                     f"{_whole(odd[1], cur)}, mostly because of {why}.")
    elif len(a["by_month"]) > 1:
        lines.append(f"Your months are steady, around {_whole(avg, cur)} each.")
    top = a["by_category"][0] if a["by_category"] else None

    # ---- leaks and more actions
    with_head = [i for i in a["insights"] if i.get("headline")]
    nice = lambda text: re.sub(r"(\d{4})-(\d{2})-(\d{2})",
                               lambda mm: f"{int(mm.group(3))} {_cal.month_abbr[int(mm.group(2))]}", text)
    leaks = [{"h": nice(i["headline"]), "fig": i["figure"], "text": i["insight"], "save": i["estimated_monthly_saving"]}
             for i in with_head[:3]]
    more = [{"h": nice(i["headline"]), "text": i["insight"], "save": i["estimated_monthly_saving"]} for i in with_head[3:8]]

    # ---- what-if levers
    disc = sorted([c for c in a["by_category"] if c["category"] in DISCRETIONARY and c["monthly_avg"] > 0],
                  key=lambda c: (c["category"] != "Food & Dining", -c["monthly_avg"]))
    sliders = [{"id": c["category"], "label": LEVER_LABELS.get(c["category"], "spent on " + c["category"].lower()),
                "monthly": c["monthly_avg"], "start": 25 if i == 0 else 0} for i, c in enumerate(disc[:2])]
    toggles = []
    for i in a["insights"]:
        if i["type"] in TOGGLE_TYPES and i["estimated_monthly_saving"] > 0:
            toggles.append({"id": i["type"], "label": _toggle_label(i), "monthly": i["estimated_monthly_saving"],
                            "on": i["type"] in {"double_billed", "fees"}})
    goals = sorted([g for g in a["goals"] if g["status"] != "reached"], key=lambda g: g["by"])
    target = None
    surplus = t["monthly_avg_income"] - avg
    if goals:
        g = goals[0]
        target = {"name": g["name"], "remaining": round(g["target"] - g["saved"], 2), "by": g["by"], "pool": round(surplus, 2)}
    elif a.get("runway_months") is not None and a["runway_months"] < 6 and a.get("balance") is not None:
        target = {"name": "A 6-month safety net", "remaining": round(6 * avg - a["balance"], 2), "by": None, "pool": round(surplus, 2)}

    rings = [{"name": g["name"], "p": g["progress"] or 0, "line": f"{_whole(g['saved'], cur)} of "
              f"{_whole(g['target'], cur)} · by {g['by']}", "status": g["status"],
              "need": _whole(g["needed_per_month"], cur)} for g in a["goals"]]
    if not rings and a.get("runway_months") is not None:
        rings.append({"name": "Emergency fund", "p": min(a["runway_months"] / 6, 1),
                      "line": f"{a['runway_months']:.1f} months of spending in the bank", "status":
                      "on track" if a["runway_months"] >= 6 else ("stretch" if a["runway_months"] >= 3 else "off track"),
                      "need": "aim for 6 months"})

    return {
        "cur": cur,
        "kicker": f"Your money · {start.day} {start.strftime('%b')} – {end.day} {end.strftime('%b %Y')}",
        "out": _short(t["spend"], cur), "in": _short(t["income"], cur) if t["income"] else None,
        "lines": lines,
        "chips": [["Typical month", _whole(avg, cur)],
                  ["Biggest bill", f"{top['category']} · {top['share']:.0%}" if top else "—"],
                  ["Could save", _whole(a["potential_monthly_saving"], cur) + " / mo"]],
        "cal": {"start": cal_start.isoformat(), "end": end.isoformat(), "from": start.isoformat(),
                "levels": [q(0.25), q(0.5), q(0.8)], "trimmed": cal_start > start,
                "focus": biggest_day[0]},
        "days": days,
        "leaks": leaks, "more": more,
        "whatif": {"sliders": sliders, "toggles": toggles, "target": target, "asOf": a["as_of"]},
        "rings": rings,
    }


def _toggle_label(i: dict) -> str:
    return {"double_billed": "cancelled the services billed twice",
            "subscriptions": "moved subscriptions to annual or family plans",
            "fees": "stopped the avoidable fees",
            "card_interest": "paid the card bill in full"}.get(i["type"], i["headline"].lower())


def story_json(a: dict, txns: list) -> str:
    return json.dumps(story_data(a, txns), ensure_ascii=False, default=str).replace("</", "<\\/")


# Dark and light palettes, shared with the dashboard. Each colour pair was picked for
# at least 4.5:1 text contrast on its own background.
THEME_CSS = r"""
:root,:root[data-theme="dark"]{color-scheme:dark;--bg:#0e0f12;--surface:#15161a;--surface-2:#1c1d22;--line:#2a2c33;--line-2:#1f2127;
--text:#ece9e2;--text-2:#cbc6ba;--muted:#a8a397;--accent:#f5b54a;--accent-fill:#f5b54a;--accent-soft:#1d1912;--accent-line:#3a2f1a;
--open-line:#5c4419;--open-bg:#17181d;--on-accent:#1a1408;--good:#7fc8a9;--warn:#e8945a;--bad:#ef7b6b;--in:#7aa7ff;
--c0:#1d1f25;--c1:#3b2e15;--c2:#5c4419;--c3:#a8761f;--c4:#f5b54a;--cneg:#1f3a31;--track:#24262c;--hl:#3a2f1a;--shadow:none;
--series:var(--accent-fill);--series-2:var(--in);
--serif:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif}
:root[data-theme="light"]{color-scheme:light;--bg:#faf8f3;--surface:#ffffff;--surface-2:#f1ede4;--line:#e2dccf;--line-2:#ece7dc;
--text:#1c1a16;--text-2:#45413a;--muted:#6b665c;--accent:#9a5800;--accent-fill:#e39a2b;--accent-soft:#fdf3e1;--accent-line:#f0d5a6;
--open-line:#e3b56b;--open-bg:#fffaf0;--on-accent:#ffffff;--good:#1f7a52;--warn:#b45309;--bad:#b42318;--in:#2f6fdb;
--c0:#ece7dc;--c1:#f7e2b8;--c2:#f0c06d;--c3:#dd9426;--c4:#a85f00;--cneg:#cfe8dc;--track:#e7e1d5;--hl:#fdecc8;
--shadow:0 1px 2px rgba(0,0,0,.05),0 2px 8px rgba(0,0,0,.04)}
.theme-toggle{display:inline-flex;align-items:center;gap:8px;min-height:40px;padding:0 14px;border-radius:999px;border:1px solid var(--line);
background:var(--surface);color:var(--text);font:500 14px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;cursor:pointer}
.theme-toggle:hover{border-color:var(--accent)}.theme-toggle:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.theme-toggle svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
"""

# Runs in <head> before first paint: the saved choice, else the system setting.
THEME_HEAD_JS = r"""(function(){var t;try{t=localStorage.getItem("sa-theme");}catch(e){}
if(t!=="light"&&t!=="dark")t=window.matchMedia&&matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";
document.documentElement.setAttribute("data-theme",t);})();"""

THEME_TOGGLE_HTML = ('<button type="button" class="theme-toggle" id="theme-toggle" aria-pressed="false">'
                     '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"></circle>'
                     '<path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"></path></svg>'
                     '<span>Light mode</span></button>')

THEME_TOGGLE_JS = r"""
(function(){const b=document.getElementById("theme-toggle");if(!b)return;const root=document.documentElement;
function sync(){const light=root.getAttribute("data-theme")==="light";b.setAttribute("aria-pressed",String(light));
 b.querySelector("span").textContent=light?"Dark mode":"Light mode";b.setAttribute("aria-label",light?"Switch to dark mode":"Switch to light mode");}
b.addEventListener("click",()=>{const next=root.getAttribute("data-theme")==="light"?"dark":"light";root.setAttribute("data-theme",next);
 try{localStorage.setItem("sa-theme",next);}catch(e){}sync();});sync();})();
"""

STORY_CSS = THEME_CSS + r"""
.story{display:flex;flex-direction:column;gap:76px;color:var(--text);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.story *{box-sizing:border-box}
.story section{display:flex;flex-direction:column;gap:18px}
.story h1,.story h2{font-family:var(--serif);font-weight:500;letter-spacing:-.015em;margin:0}
.story h1{font-size:clamp(38px,6.4vw,66px);line-height:1.03}
.story h2{font-size:clamp(26px,3.4vw,36px);line-height:1.15}
.story .kicker{font-size:12.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.story .lede{margin:0;font-size:clamp(17px,2vw,20px);color:var(--text-2);max-width:680px}
.story .sub{margin:0;color:var(--muted)}
.story .amber{color:var(--accent)}
.story .st-chips{display:flex;flex-wrap:wrap;gap:12px}
.story .st-chip{border:1px solid var(--line);background:var(--surface);border-radius:14px;padding:12px 16px;min-width:150px}
.story .st-chip .k{font-size:12px;color:var(--muted)}.story .st-chip .v{font-size:21px;font-weight:600;font-variant-numeric:tabular-nums}
.story button{font:inherit;color:inherit;cursor:pointer}
.story :focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.story .cal-wrap{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start}
.story .cal-scroll{flex:0 1 auto;min-width:0;max-width:100%;overflow-x:auto;padding:2px;scroll-snap-type:x proximity;scroll-padding-left:41px}
.story .cal{display:grid;gap:5px;justify-content:start}
.story .cal .lab{font-size:11px;color:var(--muted);display:flex;align-items:center;position:sticky;left:0;background:var(--bg);z-index:1}
.story .cal .corner{position:sticky;left:0;background:var(--bg);z-index:1}
.story .cal .mon{font-size:11px;color:var(--muted);white-space:nowrap;overflow:visible}
.story .cal button{scroll-snap-align:start;aspect-ratio:1;min-height:18px;border-radius:5px;border:2px solid transparent;padding:0;background:var(--c0)}
.story .cal button[aria-pressed="true"]{border-color:var(--text)}
.story .cal button:focus-visible{outline:2px solid var(--text);outline-offset:2px;box-shadow:0 0 0 2px var(--bg)}
.story .l1{background:var(--c1)!important}.story .l2{background:var(--c2)!important}.story .l3{background:var(--c3)!important}
.story .l4{background:var(--c4)!important}.story .neg{background:var(--cneg)!important}.story .l0{background:var(--c0)}
.story .legend{position:sticky;left:0;display:flex;gap:6px;align-items:center;font-size:12px;color:var(--muted);margin-top:10px}
.story .legend i{width:13px;height:13px;border-radius:3px;display:inline-block}
.story .panel{flex:1 1 280px;min-width:0;border:1px solid var(--line);background:var(--surface);border-radius:18px;padding:20px;display:flex;flex-direction:column;gap:6px;min-height:170px}
.story .panel .big{font-family:var(--serif);font-size:36px;font-variant-numeric:tabular-nums}
.story .panel ul{list-style:none;margin:6px 0 0;padding:0;display:flex;flex-direction:column;gap:6px}
.story .panel li{display:flex;justify-content:space-between;gap:12px;font-size:15px;color:var(--text-2)}
.story .panel li span:last-child{font-variant-numeric:tabular-nums;color:var(--text);white-space:nowrap}
.story .leaks{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;align-items:start}
.story .leak{border:1px solid var(--line);background:var(--surface);border-radius:20px;padding:22px;display:flex;flex-direction:column;gap:12px}
.story .leak.open{border-color:var(--open-line);background:var(--open-bg)}
.story .leak .fig{font-family:var(--serif);font-size:clamp(28px,3.6vw,40px);color:var(--accent);line-height:1.1;overflow-wrap:anywhere}
.story .leak .h{font-size:17px;font-weight:600;line-height:1.35}
.story .leak p{margin:0;font-size:15px;color:var(--text-2)}
.story .pill{align-self:flex-start;min-height:44px;padding:0 18px;border-radius:999px;border:1px solid var(--accent);background:transparent;color:var(--accent);font-weight:600}
.story .more{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
.story .more li{border-top:1px solid var(--line);padding-top:10px;color:var(--text-2);font-size:15px}
.story .more strong{color:var(--text)}
.story .wi{display:flex;flex-wrap:wrap;gap:32px;align-items:stretch}
.story .wi-levers{flex:999 1 460px;min-width:0;display:flex;flex-direction:column;gap:14px}
.story .wi label{color:var(--text-2)}
.story .wi input[type=range]{width:100%;height:40px;margin:0;-webkit-appearance:none;appearance:none;background:transparent;cursor:pointer}
.story .wi input[type=range]::-webkit-slider-runnable-track{height:8px;border-radius:99px;
 background:linear-gradient(to right,var(--accent-fill) var(--pct,0%),var(--track) var(--pct,0%))}
.story .wi input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:24px;height:24px;margin-top:-8px;border-radius:50%;
 background:var(--accent-fill);border:3px solid var(--bg);box-shadow:0 0 0 1px var(--accent-fill)}
.story .wi input[type=range]::-moz-range-track{height:8px;border-radius:99px;background:var(--track)}
.story .wi input[type=range]::-moz-range-progress{height:8px;border-radius:99px;background:var(--accent-fill)}
.story .wi input[type=range]::-moz-range-thumb{width:20px;height:20px;border-radius:50%;background:var(--accent-fill);border:3px solid var(--bg)}
.story .wi .tog{display:flex;gap:12px;align-items:center;min-height:44px}
.story .wi .tog input{width:22px;height:22px;accent-color:var(--accent-fill);flex:none}
.story .wi .tog small{color:var(--muted);margin-left:auto;white-space:nowrap;font-variant-numeric:tabular-nums}
.story .result{border-radius:18px;background:var(--accent-soft);border:1px solid var(--accent-line);padding:22px;display:flex;flex-direction:column;gap:6px}
.story .result .big{font-family:var(--serif);font-size:clamp(34px,5vw,48px);color:var(--accent);font-variant-numeric:tabular-nums}
.story .result .per{font-size:20px;color:var(--text-2)}
.story .rings{flex:1 1 280px;min-width:0;display:flex;flex-direction:column;gap:20px;justify-content:center}
.story .ring{display:flex;gap:18px;align-items:center}
.story .ring svg{flex:none}.story .ring .n{font-size:17px;font-weight:600}.story .ring .l{font-size:14px;color:var(--text-2)}
.story .ring .ring-track{stroke:var(--track)}
.story .s-on-track,.story .s-reached{color:var(--good)}.story .s-stretch{color:var(--warn)}.story .s-off-track{color:var(--bad)}
.story .ring .arc.s-on-track,.story .ring .arc.s-reached{stroke:var(--good)}.story .ring .arc.s-stretch{stroke:var(--warn)}
.story .ring .arc.s-off-track{stroke:var(--bad)}
@media (prefers-reduced-motion:no-preference){.story .ring .arc{transition:stroke-dasharray .35s ease}}
"""

STORY_HTML = r"""
<div class="story" id="story">
<section id="st-hero"></section>
<section aria-labelledby="st-cal-h"><h2 id="st-cal-h">Every day, at a glance</h2>
<p class="sub" id="st-cal-sub">Stronger colour means a bigger spending day. Tap one, or use the arrow keys.</p>
<div class="cal-wrap"><div class="cal-scroll"><div class="cal" id="st-cal" role="group" aria-label="Daily spending calendar"></div>
<div class="legend" aria-hidden="true">Less <i class="l0"></i><i class="l1"></i><i class="l2"></i><i class="l3"></i><i class="l4"></i> More</div></div>
<div class="panel" id="st-day" aria-live="polite"></div></div></section>
<section aria-labelledby="st-leak-h" id="st-leak-sec"><h2 id="st-leak-h">Worth fixing</h2><div class="leaks" id="st-leaks"></div><ul class="more" id="st-more"></ul></section>
<section aria-labelledby="st-wi-h" id="st-wi-sec"><div class="wi"><div class="wi-levers" id="st-wi"><h2 id="st-wi-h">What if…</h2></div><div class="rings" id="st-rings"></div></div></section>
</div>
"""

STORY_JS = r"""
function renderStory(SD, money){
"use strict";
const $=id=>document.getElementById(id);
function el(tag,attrs,...kids){const e=document.createElement(tag);if(attrs)for(const[k,v]of Object.entries(attrs)){if(v==null||v===false)continue;
 if(k==="class")e.className=v;else if(k==="text")e.textContent=v;else if(k.startsWith("on"))e.addEventListener(k.slice(2),v);else e.setAttribute(k,v===true?"":v);}
 for(const k of kids){if(k==null)continue;e.append(k.nodeType?k:document.createTextNode(String(k)));}return e;}
const whole=x=>money(Math.round(x)).replace(/\.\d+$/,"");
const NS="http://www.w3.org/2000/svg";
function svg(tag,attrs){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);return e;}
// hero
const h=$("st-hero");
const h1=el("h1",{},SD.out+" went out."+(SD.in?" ":""));if(SD.in){h1.append(el("br"),el("span",{class:"amber",text:SD.in+" came in."}));}
h.replaceChildren(el("div",{class:"kicker",text:SD.kicker}),h1,SD.lines.length?el("p",{class:"lede",text:SD.lines.join(" ")}):null,
 el("div",{class:"st-chips"},...SD.chips.map(([k,v],i)=>el("div",{class:"st-chip"},el("div",{class:"k",text:k}),el("div",{class:"v"+(i===2?" amber":""),text:v})))));
// calendar
const C=SD.cal,L=C.levels,DAY=86400000;const s=new Date(C.start+"T00:00:00Z"),e=new Date(C.end+"T00:00:00Z"),f=new Date(C.from+"T00:00:00Z");
const weeks=Math.floor((e-s)/DAY/7)+1;const cal=$("st-cal");cal.style.gridTemplateColumns="34px repeat("+weeks+",minmax(18px,34px))";
let sel=C.focus;const btns={};
function lvl(v){if(v<0)return"neg";if(!v)return"";return v<=L[0]?"l1":v<=L[1]?"l2":v<=L[2]?"l3":"l4";}
function fmtDay(k){return new Date(k+"T00:00:00Z").toLocaleDateString(undefined,{weekday:"long",day:"numeric",month:"long",timeZone:"UTC"});}
const monName=d=>d.toLocaleDateString(undefined,{month:"short",timeZone:"UTC"});
const kids=[el("div",{class:"corner"})];
for(let w=0;w<weeks;w++){let lab="";   // label the column that holds the 1st of a month (or the first visible day)
 for(let r=0;r<7;r++){const d=new Date(s.getTime()+(w*7+r)*DAY);if(d<f||d>e)continue;
  if(d.getUTCDate()===1||(w===0&&!lab&&d.getTime()===Math.max(f.getTime(),s.getTime()))){lab=monName(d);if(d.getUTCDate()===1)break;}}
 if(w===0&&!lab){const d=new Date(Math.max(f.getTime(),s.getTime()));lab=monName(d);}
 kids.push(el("div",{class:"mon",text:lab}));}
const names=["Mon","","Wed","","Fri","","Sun"];
for(let r=0;r<7;r++){kids.push(el("div",{class:"lab",text:names[r]}));
 for(let w=0;w<weeks;w++){const d=new Date(s.getTime()+(w*7+r)*DAY);const k=d.toISOString().slice(0,10);
  if(d<f||d>e){kids.push(el("div"));continue;}
  const v=(SD.days[k]||{}).t||0;const b=el("button",{class:lvl(v),"aria-pressed":String(k===sel),"aria-label":fmtDay(k)+": "+(v?money(v):"no spending"),
   title:k+": "+(v?money(v):"no spending"),tabindex:k===sel?"0":"-1",onclick:()=>pick(k)});btns[k]=b;kids.push(b);}}
// one Tab stop; arrows move by day (up/down) and week (left/right), Home/End jump to the ends
const order=Object.keys(btns).sort();
cal.addEventListener("keydown",ev=>{const step={ArrowUp:-1,ArrowDown:1,ArrowLeft:-7,ArrowRight:7}[ev.key];
 const from=Object.keys(btns).find(x=>btns[x]===document.activeElement)||sel;  // the focused square, else the selected day
 let k=null;if(step){const d=new Date(from+"T00:00:00Z");k=new Date(d.getTime()+step*DAY).toISOString().slice(0,10);}
 else if(ev.key==="Home")k=order[0];else if(ev.key==="End")k=order[order.length-1];else return;
 ev.preventDefault();if(!btns[k])return;pick(k);btns[k].focus();});
cal.replaceChildren(...kids);
const sc=cal.parentElement;
requestAnimationFrame(()=>{sc.scrollLeft=sc.scrollWidth;});  // open on the latest weeks; snapping keeps whole columns
if(C.trimmed)$("st-cal-sub").textContent="The last six months. Stronger colour means a bigger spending day. Tap one, or use the arrow keys.";
function pick(k){if(btns[sel]){btns[sel].setAttribute("aria-pressed","false");btns[sel].tabIndex=-1;}sel=k;
 if(btns[k]){btns[k].setAttribute("aria-pressed","true");btns[k].tabIndex=0;}
 const D=SD.days[k];const p=$("st-day");
 p.replaceChildren(el("div",{class:"sub",text:fmtDay(k)}),el("div",{class:"big",text:D?money(D.t):money(0)}),
  D&&D.items.length?el("ul",{},...D.items.map(([m,a,c])=>el("li",{},el("span",{text:m+" · "+c}),el("span",{text:money(a)})))):el("div",{class:"sub",text:"A no-spend day."}));}
pick(sel);
// leaks
if(!SD.leaks.length){$("st-leak-sec").hidden=true;}else{
 $("st-leaks").replaceChildren(...SD.leaks.map((l,i)=>{const body=el("p",{text:l.text,hidden:i!==0});
  const card=el("div",{class:"leak"+(i===0?" open":"")});const btn=el("button",{class:"pill","aria-expanded":String(i===0),text:i===0?"Got it":"How to fix"});
  btn.addEventListener("click",()=>{const open=body.hidden;body.hidden=!open;card.classList.toggle("open",open);btn.setAttribute("aria-expanded",String(open));btn.textContent=open?"Got it":"How to fix";});
  card.append(el("div",{class:"fig",text:l.fig}),el("div",{class:"h",text:l.h}),body,btn);return card;}));
 $("st-more").replaceChildren(...SD.more.map(m=>el("li",{},el("strong",{text:m.h+". "}),m.text,m.save?" Saves about "+whole(m.save)+" a month.":"")));}
// what-if
const W=SD.whatif;const box=$("st-wi");const state={};
if(!W.sliders.length&&!W.toggles.length){$("st-wi-sec").querySelector("h2").textContent="Your goals";}
const out=el("div",{class:"result","aria-live":"polite"},el("div",{class:"sub",text:"You'd keep an extra"}),el("div",{class:"big"}),el("div",{class:"sub"}));
W.sliders.forEach(sl=>{state[sl.id]=sl.start;const id="wi-"+sl.id.replace(/\W+/g,"-");const lab=el("label",{for:id});
 const inp=el("input",{id,type:"range",min:"0",max:"100",step:"5",value:String(sl.start)});inp.style.setProperty("--pct",sl.start+"%");
 const set=()=>{lab.replaceChildren("I "+sl.label+" ",el("strong",{style:"color:var(--text)",text:state[sl.id]+"% less"}),el("span",{class:"sub",text:" (about "+whole(sl.monthly)+" a month now)"}));};
 inp.addEventListener("input",()=>{state[sl.id]=+inp.value;inp.style.setProperty("--pct",inp.value+"%");set();calc();});set();box.append(lab,inp);});
W.toggles.forEach(tg=>{state[tg.id]=tg.on;const inp=el("input",{type:"checkbox"});inp.checked=tg.on;
 inp.addEventListener("change",()=>{state[tg.id]=inp.checked;calc();});
 box.append(el("label",{class:"tog"},inp,"and "+tg.label,el("small",{text:"+"+whole(tg.monthly)+"/mo"})));});
if(W.sliders.length||W.toggles.length)box.append(out);
const fmtDate=d=>d.toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
function sooner(days){if(days>=45)return Math.round(days/30.44)+" months sooner";if(days>=14)return Math.round(days/7)+" weeks sooner";
 return days>=2?Math.round(days)+" days sooner":days>=1?"1 day sooner":"";}
function calc(){let m=0;W.sliders.forEach(sl=>{m+=sl.monthly*state[sl.id]/100;});W.toggles.forEach(tg=>{if(state[tg.id])m+=tg.monthly;});
 out.children[1].replaceChildren(whole(m*12)+" ",el("span",{class:"per",text:"a year"}));
 let line=whole(m)+" a month";const T=W.target;
 if(T&&T.remaining>0){const perDay=x=>x/30.44,base=new Date(W.asOf+"T00:00:00Z").getTime();
  const daysNow=T.pool>0?Math.ceil(T.remaining/perDay(T.pool)):Infinity,daysThen=(T.pool+m)>0?Math.ceil(T.remaining/perDay(T.pool+m)):Infinity;
  line+=" · "+T.name+" funded by "+(isFinite(daysThen)?fmtDate(new Date(base+daysThen*DAY)):"not at this rate");
  const gain=isFinite(daysNow)&&isFinite(daysThen)?sooner(daysNow-daysThen):"";if(gain)line+=" ("+gain+")";
  if(T.by)line+=", target "+fmtDate(new Date(T.by+"T00:00:00Z"));}
 out.children[2].textContent=line;}
calc();
// rings
const R=$("st-rings");const CIRC=2*Math.PI*36;
R.replaceChildren(...SD.rings.map(g=>{const st=g.status.replace(/ /g,"-");const s=svg("svg",{width:"88",height:"88",viewBox:"0 0 88 88","aria-hidden":"true"});
 s.append(svg("circle",{class:"ring-track",cx:"44",cy:"44",r:"36",fill:"none","stroke-width":"10"}),
  svg("circle",{class:"arc s-"+st,cx:"44",cy:"44",r:"36",fill:"none","stroke-width":"10","stroke-linecap":"round",
   "stroke-dasharray":(Math.max(g.p,0.02)*CIRC).toFixed(1)+" "+CIRC.toFixed(1),transform:"rotate(-90 44 44)"}));
 return el("div",{class:"ring"},s,el("div",{},el("div",{class:"n",text:g.name}),el("div",{class:"l",text:g.line}),
  el("div",{class:"l s-"+st,style:"font-weight:600",text:(g.status[0].toUpperCase()+g.status.slice(1))+(g.need?" · "+g.need+(g.need.startsWith("aim")?"":" a month"):"")})));}));
if(!SD.rings.length)R.hidden=true;
}
"""
