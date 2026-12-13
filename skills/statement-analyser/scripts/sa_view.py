"""Interactive ledger dashboard: one self-contained HTML file the chat keeps up to date.

The agent writes it with `finance.py view` (optionally focused on the question it
just answered, with a note and the exact figure), and every command that changes
the ledger refreshes it. The page works offline from file://: no server, no
network, no external scripts. Viewers filter, sort and drill in locally, and copy
ready-made prompts back into the chat to recategorise rows, add rules or ask more.
"""
from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

from sa_analysis import is_income, is_refund, is_spend, signed_spend, spend_cat
from sa_core import CATEGORIES, mask_digits, money, script_json, write_private
from sa_render import DISCLAIMER
from sa_story import (STORY_CSS, STORY_HTML, STORY_JS, THEME_HEAD_JS, THEME_TOGGLE_HTML, THEME_TOGGLE_JS,
                      story_data)

STATE_FILE = "view-state.json"
DEFAULT_NAME = "dashboard.html"
MAX_NOTES = 40


def kind(t) -> str:
    if is_spend(t):
        return "spend"
    if is_refund(t):
        return "refund"
    if is_income(t):
        return "income"
    return t["category"].lower()


def compact_txn(t) -> dict:
    return {"id": t["id"], "d": t["date"], "m": t["merchant"], "c": t["category"], "sc": spend_cat(t),
            "k": kind(t), "dir": t["direction"], "a": t["amount"], "s": round(signed_spend(t), 2),
            "acct": t["account_label"], "desc": t["description"], "src": t.get("category_source", ""),
            "bal": t.get("balance")}


def pick_analysis(a: dict) -> dict:
    keep = ("currency", "as_of", "accounts", "period", "totals", "budgets", "goals", "goals_summary",
            "recurring", "duplicates", "anomalies", "forecast", "tax", "debt", "health", "potential_monthly_saving",
            "other_currencies")
    out = {k: a.get(k) for k in keep}
    out["fees"] = {"total": a["fees"]["total"], "by_type": a["fees"]["by_type"]}
    out["insights"] = [{"text": i["insight"], "saving": i["estimated_monthly_saving"]} for i in a["insights"]]
    return out


def load_state(ledger_dir: Path) -> dict:
    try:
        return json.loads((ledger_dir / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"focus": None, "notes": []}


def save_state(ledger_dir: Path, state: dict) -> None:
    from sa_ledger import write_json
    write_json(ledger_dir / STATE_FILE, state)


def clean_note(text):
    return mask_digits(str(text)).strip() if text else ""


def build_page(a: dict, txns: list, state: dict, groups: dict, ledger_dir: Path) -> str:
    cur = a["currency"]
    data = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "currency": cur,
        "symbolSample": money(0, cur),
        "categories": CATEGORIES,
        "groups": groups,
        "txns": [compact_txn(t) for t in txns if t["currency"] == cur],
        "analysis": pick_analysis(a),
        "focus": state.get("focus"),
        "notes": state.get("notes", []),
        "ledger": ledger_dir.name,
        "disclaimer": DISCLAIMER,
        "story": story_data(a, txns),
    }
    blob = script_json(data, default=str)
    # STORY_CSS carries the theme variables, so it goes first and the dashboard's own rules build on it.
    page = (PAGE.replace("__THEME_VARS__", STORY_CSS).replace("__STORY_HTML__", STORY_HTML).replace("__STORY_JS__", STORY_JS)
            .replace("__THEME_HEAD__", THEME_HEAD_JS).replace("__THEME_TOGGLE_JS__", THEME_TOGGLE_JS)
            .replace("__THEME_TOGGLE__", THEME_TOGGLE_HTML))
    return page.replace("__DATA__", blob).replace("__TITLE__", html.escape("Money dashboard"))


def write_page(path: Path, a: dict, txns: list, state: dict, groups: dict, ledger_dir: Path) -> Path:
    # same as the ledger: readable only by the owner, written atomically
    write_private(path, build_page(a, txns, state, groups, ledger_dir))
    return path


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<script>__THEME_HEAD__</script>
<style>
__THEME_VARS__
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14.5px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:1120px;margin:0 auto;padding:24px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:baseline;justify-content:space-between;margin-bottom:16px}
h1{font-family:var(--serif);font-weight:500;font-size:30px;letter-spacing:-.01em;margin:0}h2{font-size:15px;margin:0 0 10px}h3{font-size:14px;margin:0 0 6px}
.answer h2{font-family:var(--serif);font-weight:500;font-size:22px}#tab-story{padding:8px 0 24px}
.muted{color:var(--muted)}.small{font-size:12.5px}.num{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
button,select,input{font:inherit;color:inherit}
button{cursor:pointer;background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:5px 10px}
button:hover{border-color:var(--accent)}button:focus-visible,select:focus-visible,input:focus-visible,tr:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
button.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow)}
.answer{border-left:4px solid var(--accent);margin-bottom:16px}
.answer .fig{font-size:26px;font-weight:650;font-variant-numeric:tabular-nums;margin:2px 0}
.answer .note{white-space:pre-wrap;margin:6px 0 0}
.cmd{font:12.5px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--surface-2);border-radius:6px;padding:2px 6px;word-break:break-all}
.tabs{display:flex;flex-wrap:wrap;gap:0 4px;border-bottom:1px solid var(--line);margin:4px 0 16px}
.tabs button{border:0;border-bottom:2px solid transparent;border-radius:0;background:none;padding:8px 12px;color:var(--muted);white-space:nowrap}
.tabs button[aria-selected="true"]{color:var(--text);border-bottom-color:var(--accent);font-weight:600}
.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin-bottom:12px}
.filters label{display:flex;flex-direction:column;gap:2px;font-size:12px;color:var(--muted)}
.filters input,.filters select{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:6px 8px;min-width:0}
.chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:12px;min-height:28px}
.chip{display:inline-flex;gap:6px;align-items:center;background:var(--accent-soft);border-radius:999px;padding:2px 4px 2px 10px;font-size:12.5px}
.chip button{border:0;background:none;padding:0 6px;border-radius:999px;line-height:1.4}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.tile .k{font-size:12px;color:var(--muted)}.tile .v{font-size:19px;font-weight:620;font-variant-numeric:tabular-nums}
.grid2{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:14px;margin-bottom:14px}
@media (max-width:760px){.grid2{grid-template-columns:minmax(0,1fr)}}
.months{display:flex;align-items:flex-end;gap:6px;height:150px;padding-top:6px}
.mcol{flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;min-width:0;height:100%;justify-content:flex-end;
background:none;border:0;padding:0;border-radius:6px}
.mcol .bar{width:100%;max-width:46px;background:var(--series);border-radius:4px 4px 0 0;min-height:2px}
.mcol .lab{font-size:12.5px;color:var(--muted)}.mcol .val{font-size:12px;font-variant-numeric:tabular-nums;color:var(--muted)}
.mcol.sel .bar{background:var(--accent);outline:2px solid var(--accent);outline-offset:2px}.mcol.dim .bar{opacity:.35}
.hbars{display:flex;flex-direction:column;gap:5px}
.hrow{display:grid;grid-template-columns:minmax(90px,140px) 1fr auto;gap:8px;align-items:center;background:none;border:0;padding:2px 4px;border-radius:6px;text-align:left}
.hrow:hover{background:var(--surface-2)}.hrow .track{height:10px;background:var(--surface-2);border-radius:5px;overflow:hidden}
.hrow .fill{height:100%;background:var(--series);border-radius:5px}.hrow.sel{background:var(--accent-soft)}.hrow.dim{opacity:.5}
.hrow .name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tablewrap{overflow-x:auto;background:linear-gradient(to right,var(--surface) 30%,transparent) left/28px 100% no-repeat local,
linear-gradient(to left,var(--surface) 30%,transparent) right/28px 100% no-repeat local,
radial-gradient(farthest-side at 0 50%,rgba(0,0,0,.28),transparent) left/12px 100% no-repeat scroll,
radial-gradient(farthest-side at 100% 50%,rgba(0,0,0,.28),transparent) right/12px 100% no-repeat scroll}
table{width:100%;border-collapse:collapse}
th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:550;white-space:nowrap}
th button{border:0;background:none;padding:0;color:inherit;font-weight:inherit}
tbody tr{cursor:pointer}tbody tr:hover{background:var(--surface-2)}tr.hl{background:var(--hl)}
td.desc{max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tag{display:inline-block;font-size:12px;border:1px solid var(--line);border-radius:999px;padding:0 7px;margin-left:4px;color:var(--muted);white-space:nowrap}
.tag.warn{color:var(--warn);border-color:currentColor}.tag.bad{color:var(--bad);border-color:currentColor}.tag.good{color:var(--good);border-color:currentColor}
.in{color:var(--good)}
.list{display:flex;flex-direction:column;gap:8px;margin:0;padding:0;list-style:none}
.list li{border-bottom:1px solid var(--line);padding-bottom:8px}.list li:last-child{border-bottom:0}
.meter{height:8px;background:var(--surface-2);border-radius:4px;overflow:hidden;margin:6px 0}
.meter>div{height:100%;background:var(--good)}.meter.warn>div{background:var(--warn)}.meter.bad>div{background:var(--bad)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}
dialog{border:1px solid var(--line);border-radius:14px;padding:0;max-width:560px;width:calc(100% - 32px);background:var(--surface);color:var(--text)}
dialog::backdrop{background:rgba(0,0,0,.35)}
.dlg{padding:16px 18px}.dlg dl{display:grid;grid-template-columns:auto 1fr;gap:4px 14px;margin:10px 0}
.dlg dt{color:var(--muted)}.dlg dd{margin:0;word-break:break-word}
.prompts{display:flex;flex-direction:column;gap:6px;margin-top:10px}
.prompts button{text-align:left}
.toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:var(--text);color:var(--bg);padding:8px 14px;border-radius:8px;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.on{opacity:1}
.notes li button{border:0;background:none;padding:0;text-align:left;color:var(--accent)}
.empty{padding:24px;text-align:center;color:var(--muted)}
footer{margin-top:28px;font-size:12.5px;color:var(--muted)}
</style></head>
<body><div class="wrap">
<header><div><h1>Money dashboard</h1><div class="muted small" id="sub"></div></div>
<div style="display:flex;flex-direction:column;align-items:flex-end;gap:8px">__THEME_TOGGLE__<div class="small muted" id="stamp"></div></div></header>
<section id="answer"></section>
<nav class="tabs" role="tablist" id="tabs"></nav>
<section id="tab-story" role="tabpanel">__STORY_HTML__</section>
<section id="tab-explore" role="tabpanel" hidden>
 <div class="filters" id="filters">
  <label>Search<input id="f-q" type="search" placeholder="merchant or narration; comma for several; @food-delivery"></label>
  <label>Month<select id="f-month"></select></label>
  <label>Category<select id="f-cat"></select></label>
  <label>Account<select id="f-acct"></select></label>
  <label>Show<select id="f-scope"><option value="spend">Spending and refunds</option><option value="all">Everything (income, card payments, investments)</option><option value="debit">Money out only</option><option value="credit">Money in only</option></select></label>
 </div>
 <div class="chips" id="chips"></div>
 <div class="tiles" id="tiles"></div>
 <div class="grid2">
  <div class="card"><h2>By month <span class="muted small">(click a month to filter)</span></h2><div class="months" id="months"></div></div>
  <div class="card"><h2>By category <span class="muted small">(click to filter)</span></h2><div class="hbars" id="cats"></div></div>
 </div>
 <div class="grid2">
  <div class="card"><h2>Top merchants</h2><div class="hbars" id="merchants"></div></div>
  <div class="card"><h2>Ask Claude about this view</h2>
   <p class="small muted" style="margin:0 0 8px">Copies a prompt with the current filters and figure. Paste it into your chat; the answer comes back here when Claude refreshes the dashboard.</p>
   <div class="prompts" id="viewprompts"></div>
   <p class="small muted" style="margin:10px 0 0">Same figure from the command line: <span class="cmd" id="cli"></span></p>
  </div>
 </div>
 <div class="card"><div style="display:flex;justify-content:space-between;gap:8px;align-items:baseline;flex-wrap:wrap">
  <h2 id="tcount">Transactions</h2><span class="small muted">Click a row for details and prompts</span></div>
  <div class="tablewrap"><table><thead><tr>
   <th><button data-sort="d">Date</button></th><th><button data-sort="m">Merchant</button></th><th>Category</th>
   <th class="num"><button data-sort="a">Amount</button></th><th>Account</th><th>Narration</th></tr></thead>
   <tbody id="rows"></tbody></table></div>
  <div style="text-align:center;margin-top:10px"><button id="more" hidden>Show more</button></div>
 </div>
</section>
<section id="tab-plan" role="tabpanel" hidden><div class="cols" id="plan"></div></section>
<section id="tab-watch" role="tabpanel" hidden><div class="cols" id="watch"></div></section>
<section id="tab-notes" role="tabpanel" hidden><div class="card"><h2>Answers from your chat</h2>
 <p class="small muted" style="margin:0 0 10px">Each answer Claude pins here keeps its filters. Click one to see the rows behind it.</p>
 <ul class="list notes" id="notes"></ul></div></section>
<footer id="foot"></footer>
</div>
<dialog id="dlg"><div class="dlg" id="dlgbody"></div></dialog>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
<script id="data" type="application/json">__DATA__</script>
<script>__STORY_JS__</script>
<script>__THEME_TOGGLE_JS__</script>
<script>
(function(){
"use strict";
const D = JSON.parse(document.getElementById("data").textContent);
const A = D.analysis, CUR = D.currency;
const $ = id => document.getElementById(id);
function el(tag, attrs, ...kids){const e=document.createElement(tag);
  if(attrs) for(const [k,v] of Object.entries(attrs)){ if(v==null||v===false) continue;
    if(k==="class") e.className=v; else if(k==="text") e.textContent=v; else if(k.startsWith("on")) e.addEventListener(k.slice(2),v); else e.setAttribute(k,v===true?"":v);}
  for(const k of kids){ if(k==null) continue; e.append(k.nodeType?k:document.createTextNode(String(k)));} return e;}
const SYM = {INR:"₹",USD:"$",EUR:"€",GBP:"£",AED:"AED ",SGD:"S$",AUD:"A$",CAD:"C$",JPY:"¥"};
function money(x){const s=x<0?"-":"";x=Math.abs(x||0);const sym=SYM[CUR]??(CUR+" ");
  if(CUR==="INR"){let [w,f]=x.toFixed(2).split(".");const t=w.slice(-3);let h=w.slice(0,-3);
    if(h) h=h.replace(/\B(?=(\d{2})+(?!\d))/g,",")+","; return s+sym+h+t+"."+f;}
  if(CUR==="JPY") return s+sym+Math.round(x).toLocaleString("en-US");
  return s+sym+x.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});}
function short(x){const a=Math.abs(x);if(CUR==="INR"){if(a>=1e7)return(x/1e7).toFixed(1)+"Cr";if(a>=1e5)return(x/1e5).toFixed(1)+"L";}
  if(a>=1e6)return(x/1e6).toFixed(1)+"M";if(a>=1e3)return(x/1e3).toFixed(a>=1e4?0:1)+"k";return String(Math.round(x));}
const SPENDING = new Set(["spend","refund"]);

// ---------------- state ----------------
const blank = {q:"",month:"",cat:"",acct:"",scope:"spend",from:"",to:"",sort:"d",desc:true};
let S = Object.assign({}, blank), shown = 100, hl = new Set();
function fromFocus(f){const st=Object.assign({},blank);if(!f||!f.filters)return st;const x=f.filters;
  st.q=x.merchant||x.text||"";st.month=x.month||"";st.from=x.from||"";st.to=x.to||"";st.cat=x.category||"";st.acct=x.account||"";
  st.scope=x.direction||(x.all||x.category?"all":"spend");return st;}
function readHash(){try{const h=decodeURIComponent(location.hash.slice(1));if(!h)return null;return JSON.parse(h);}catch(e){return null;}}
let curTab="story",startTab="story";
function writeHash(){try{history.replaceState(null,"","#"+encodeURIComponent(JSON.stringify(Object.assign({stamp:D.focus&&D.focus.stamp||"",tab:curTab},S))));}catch(e){}}
(function init(){const h=readHash();const stamp=D.focus&&D.focus.stamp||"";
  if(h&&h.stamp===stamp){Object.assign(S,blank,h);if(h.tab)startTab=h.tab;delete S.stamp;delete S.tab;} else S=fromFocus(D.focus);
  hl=new Set((D.focus&&D.focus.highlight)||[]);})();

// ---------------- filtering (mirrors finance.py ask) ----------------
function terms(q){const out=[];for(let p of q.split(",")){p=p.trim().toLowerCase();if(!p)continue;
  if(p.startsWith("@")){const g=D.groups[p.slice(1).replace(/ /g,"-")];if(g)out.push(...g);else out.push(p);} else out.push(p);}return out;}
function inPeriod(t){if(S.month&&t.d.slice(0,7)!==S.month)return false;if(S.from&&t.d<S.from)return false;if(S.to&&t.d>S.to)return false;return true;}
function catOf(t){return S.scope==="spend"?t.sc:t.c;}
function match(t,skip){skip=skip||{};
  if(S.scope==="spend"&&!SPENDING.has(t.k))return false;
  if(S.scope==="debit"&&t.dir!=="debit")return false;
  if(S.scope==="credit"&&t.dir!=="credit")return false;
  if(!skip.period&&!inPeriod(t))return false;
  if(!skip.cat&&S.cat){const c=catOf(t).toLowerCase(),f=S.cat.toLowerCase();if(c!==f&&!c.startsWith(f)&&t.c.toLowerCase()!==f)return false;}
  if(S.acct&&!t.acct.toLowerCase().includes(S.acct.toLowerCase()))return false;
  if(!skip.q&&S.q){const ts=terms(S.q),hay=(t.m+" "+t.desc).toLowerCase();if(!ts.some(x=>hay.includes(x)))return false;}
  return true;}
function sum(rows){let out=0,inn=0,net=0,n=0;for(const t of rows){if(t.dir==="debit"){out+=t.a;n++;}else inn+=t.a;net+=t.s;}
  return {out,inn,net,n,count:rows.length};}
function value(t){return S.scope==="spend"?t.s:(t.dir==="debit"?t.a:-t.a);} // for grouping: net spend, or money out minus in

// ---------------- render ----------------
const MONTHS = [...new Set(D.txns.map(t=>t.d.slice(0,7)))].sort();
const ACCTS = [...new Set(D.txns.map(t=>t.acct))].sort();
const dupIds = new Set();(A.duplicates||[]).forEach(x=>(x.ids||[]).forEach(i=>dupIds.add(i)));
function fillSelect(sel,opts,all){sel.replaceChildren(el("option",{value:""},all),...opts.map(o=>el("option",{value:o},o)));}
function monthName(m){const [y,mo]=m.split("-");return new Date(+y,+mo-1,1).toLocaleString("en",{month:"short"})+" "+y.slice(2);}

function showRows(){tab("explore");render();const t=$("tcount");if(!t)return;  // bring the table into view, phones included
  const smooth=!(window.matchMedia&&matchMedia("(prefers-reduced-motion: reduce)").matches);
  requestAnimationFrame(()=>t.scrollIntoView({behavior:smooth?"smooth":"auto",block:"start"}));}
function renderAnswer(){const f=D.focus,box=$("answer");box.replaceChildren();if(!f)return;
  const c=el("div",{class:"card answer"});
  c.append(el("div",{class:"small muted",text:"Latest answer from your chat"+(f.at?" · "+f.at.replace("T"," "):"")}));
  if(f.title)c.append(el("h2",{text:f.title,style:"margin:2px 0 0"}));
  if(f.figure&&f.figure.readable)c.append(el("div",{class:"fig",text:f.figure.readable}));
  if(f.figure&&f.figure.detail)c.append(el("div",{class:"small muted",text:f.figure.detail}));
  if(f.note)c.append(el("p",{class:"note",text:f.note}));
  const row=el("div",{style:"display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"});
  row.append(el("button",{text:"Show the rows behind this",onclick:()=>{S=fromFocus(f);hl=new Set(f.highlight||[]);showRows();}}));
  if(f.command)row.append(el("span",{class:"cmd small",text:f.command,style:"align-self:center"}));
  c.append(row);box.append(c);}

function chips(){const box=$("chips");box.replaceChildren();const add=(label,key)=>box.append(el("span",{class:"chip"},label,
  el("button",{"aria-label":"Remove filter "+label,text:"×",onclick:()=>{if(key==="period"){S.month=S.from=S.to="";}else S[key]="";render();}})));
  if(S.q)add("Search: "+S.q,"q");if(S.month)add("Month: "+S.month,"period");else if(S.from||S.to)add("Dates: "+(S.from||"…")+" to "+(S.to||"…"),"period");
  if(S.cat)add("Category: "+S.cat,"cat");if(S.acct)add("Account: "+S.acct,"acct");
  if(box.children.length)box.append(el("button",{class:"small",text:"Clear all",onclick:()=>{S=Object.assign({},blank);hl.clear();render();}}));
  else box.append(el("span",{class:"small muted",text:"No filters: everything in the ledger"+(S.scope==="spend"?" that counts as spending.":".")}));}

function tiles(rows){const s=sum(rows),box=$("tiles");const T=[];
  if(S.scope==="spend"){T.push(["Net spending",money(s.net)],["Payments",String(s.n)],["Refunds",money(s.inn)],["Average payment",s.n?money(s.out/s.n):"—"]);}
  else{T.push(["Money out",money(s.out)],["Money in",money(s.inn)],["Net flow (in − out)",money(s.inn-s.out)],["Of which spending",money(s.net)]);}
  box.replaceChildren(...T.map(([k,v])=>el("div",{class:"tile"},el("div",{class:"k",text:k}),el("div",{class:"v",text:v}))));return s;}

function months(){const box=$("months");const rows=D.txns.filter(t=>match(t,{period:true}));const by={};
  for(const t of rows){const m=t.d.slice(0,7);by[m]=(by[m]||0)+value(t);}const max=Math.max(1,...MONTHS.map(m=>Math.max(by[m]||0,0)));
  box.replaceChildren(...MONTHS.map(m=>{const v=by[m]||0,sel=S.month===m;
    return el("button",{class:"mcol"+(sel?" sel":(S.month?" dim":"")),title:monthName(m)+": "+money(v),"aria-pressed":String(sel),
      onclick:()=>{S.month=sel?"":m;S.from=S.to="";render();}},el("span",{class:"val",text:short(v)}),
      el("span",{class:"bar",style:"height:"+Math.max(2,Math.max(v,0)/max*110)+"px"}),el("span",{class:"lab",text:monthName(m)}));}));}

function hbars(boxId,rows,keyf,onpick,selected,n){const by={};for(const t of rows){const k=keyf(t);by[k]=(by[k]||0)+value(t);}
  const items=Object.entries(by).filter(([,v])=>v>0.004).sort((a,b)=>b[1]-a[1]).slice(0,n||10);const max=Math.max(1,...items.map(i=>i[1]));
  const box=$(boxId);if(!items.length){box.replaceChildren(el("div",{class:"empty",text:"Nothing here for these filters."}));return;}
  box.replaceChildren(...items.map(([k,v])=>el("button",{class:"hrow"+(selected===k?" sel":(selected?" dim":"")),title:k+": "+money(v),onclick:()=>onpick(k)},
    el("span",{class:"name",text:k}),el("span",{class:"track"},el("span",{class:"fill",style:"display:block;width:"+Math.max(0,v/max*100)+"%"})),
    el("span",{class:"num small",text:money(v)}))));}

function filterText(){const b=[];if(S.q)b.push("matching \""+S.q+"\"");if(S.cat)b.push("in "+S.cat);if(S.acct)b.push("on account "+S.acct);
  if(S.month)b.push("in "+S.month);else if(S.from||S.to)b.push("from "+(S.from||"the start")+" to "+(S.to||"now"));
  b.push(S.scope==="spend"?"(spending net of refunds)":S.scope==="all"?"(all directions)":S.scope==="debit"?"(money out only)":"(money in only)");return b.join(" ");}
function cli(){const p=["finance.py ask total"];if(S.q)p.push("--merchant "+JSON.stringify(S.q));if(S.month)p.push("--month "+S.month);
  if(S.from)p.push("--from "+S.from);if(S.to)p.push("--to "+S.to);if(S.cat)p.push("--category "+JSON.stringify(S.cat));
  if(S.acct)p.push("--account "+JSON.stringify(S.acct));if(S.scope==="all")p.push("--all");if(S.scope==="debit"||S.scope==="credit")p.push("--direction "+S.scope);return p.join(" ");}

function copy(text){const done=()=>toast("Prompt copied. Paste it into your chat with Claude.");
  if(navigator.clipboard&&window.isSecureContext!==false){navigator.clipboard.writeText(text).then(done,()=>fallback(text,done));}else fallback(text,done);}
function fallback(text,done){const ta=el("textarea",{style:"position:fixed;opacity:0"});ta.value=text;document.body.append(ta);ta.select();
  try{document.execCommand("copy");done();}catch(e){prompt("Copy this prompt:",text);}ta.remove();}
let toastTimer;function toast(msg){const t=$("toast");t.textContent=msg;t.classList.add("on");clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove("on"),2200);}

function viewPrompts(s){const box=$("viewprompts");const what=filterText();const fig=S.scope==="spend"?money(s.net)+" over "+s.n+" payments":
  "money out "+money(s.out)+", money in "+money(s.inn);const base="In my finance ledger, transactions "+what+" come to "+fig+" ("+s.count+" rows). ";
  const P=[["Why is this so high or low compared with usual?",base+"How does this compare with a usual month, and what drove the difference?"],
    ["Where can I cut back here?",base+"Where could I realistically cut back, with monthly amounts?"],
    ["Set a budget for this",base+"Suggest a sensible monthly budget for this and set it."],
    ["Pin this answer to the dashboard",base+"Check this figure with finance.py and pin it to my dashboard with a short note."]];
  box.replaceChildren(...P.map(([l,t])=>el("button",{text:l,onclick:()=>copy(t)})));$("cli").textContent=cli();}

function table(rows){const sorted=rows.slice().sort((a,b)=>{let x=a[S.sort],y=b[S.sort];if(S.sort==="m"){x=x.toLowerCase();y=y.toLowerCase();}
    return (x<y?-1:x>y?1:0)*(S.desc?-1:1)||(a.d<b.d?1:-1);});
  $("tcount").textContent="Transactions ("+rows.length+")";const body=$("rows");
  if(!rows.length){body.replaceChildren(el("tr",{},el("td",{colspan:"6",class:"empty",text:"No transactions match these filters."})));$("more").hidden=true;return;}
  body.replaceChildren(...sorted.slice(0,shown).map(t=>{const tags=[];
    if(t.k==="refund")tags.push(el("span",{class:"tag good",text:"refund"}));
    if(dupIds.has(t.id))tags.push(el("span",{class:"tag bad",text:"possible duplicate"}));
    if(t.k!=="spend"&&t.k!=="refund")tags.push(el("span",{class:"tag",text:"not spending"}));
    if(t.src==="user"||t.src==="rule")tags.push(el("span",{class:"tag",text:t.src==="user"?"fixed by you":"your rule"}));
    const tr=el("tr",{class:hl.has(t.id)?"hl":null,tabindex:"0",onclick:()=>detail(t),onkeydown:e=>{if(e.key==="Enter")detail(t);}},
      el("td",{class:"num",style:"text-align:left",text:t.d}),el("td",{},t.m,...tags),el("td",{text:t.k==="refund"?t.sc:t.c}),
      el("td",{class:"num"+(t.dir==="credit"?" in":""),text:(t.dir==="credit"?"+":"")+money(t.a)}),el("td",{class:"small",text:t.acct}),
      el("td",{class:"desc small muted",text:t.desc,title:t.desc}));return tr;}));
  $("more").hidden=rows.length<=shown;$("more").textContent="Show more ("+(rows.length-shown)+" left)";}

// Merchant text comes from the statement, so the copied prompt carries a short, plain version of it.
const clip=s=>String(s||"").replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029"`<>{}\[\]\\]/g," ").replace(/\s+/g," ").trim().slice(0,40);
function detail(t){const b=$("dlgbody");const amt=(t.dir==="credit"?"+":"")+money(t.a);const m=clip(t.m);const who=m+", "+amt+" on "+t.d+" (id "+t.id+")";
  const dl=el("dl");const add=(k,v)=>{if(v==null||v==="")return;dl.append(el("dt",{text:k}),el("dd",{text:v}));};
  add("Date",t.d);add("Merchant",t.m);add("Amount",amt);add("Category",t.c+(t.k==="refund"?" (refund, reduces "+t.sc+")":""));
  add("Counts as",{spend:"spending",refund:"a refund against spending",income:"income"}[t.k]||t.c+", not spending");
  add("Category set by",{user:"you",rule:"your rule",statement:"the statement",keyword:"keyword match"}[t.src]||t.src);
  add("Account",t.acct);add("Narration",t.desc);if(t.bal!=null)add("Balance after",money(t.bal));add("Id",t.id);
  if(dupIds.has(t.id))add("Flag","Possible duplicate charge");
  const P=[["Change this transaction's category…","In my finance ledger, change the category of "+who+" to: "],
    ["Always categorise this merchant…","In my finance ledger, add a rule so payments like \""+m+"\" are always categorised as: "],
    ["What is this payment?","In my finance ledger, what is "+who+"? Is it recurring, unusual or a duplicate?"],
    ["How much have I spent here in total?","In my finance ledger, how much have I spent at "+m+" in total and by month?"]];
  b.replaceChildren(el("div",{style:"display:flex;justify-content:space-between;gap:8px"},el("h2",{text:t.m}),
    el("button",{"aria-label":"Close",text:"Close",onclick:()=>$("dlg").close()})),dl,
    el("div",{class:"small muted",text:"Ask Claude (copies a prompt; finish the sentence in your chat):"}),
    el("div",{class:"prompts"},...P.map(([l,p])=>el("button",{text:l,onclick:()=>copy(p)}))));
  $("dlg").showModal();}

function render(){shown=Math.max(shown,100);syncInputs();writeHash();chips();
  const rows=D.txns.filter(t=>match(t));const s=tiles(rows);months();
  hbars("cats",D.txns.filter(t=>match(t,{cat:true})),catOf,k=>{S.cat=S.cat===k?"":k;render();},S.cat,12);
  hbars("merchants",rows,t=>t.m,k=>{S.q=S.q===k?"":k;render();},S.q,8);viewPrompts(s);table(rows);}
function syncInputs(){$("f-q").value=S.q;$("f-month").value=MONTHS.includes(S.month)?S.month:"";$("f-cat").value=D.categories.find(c=>c.toLowerCase()===S.cat.toLowerCase())||
  D.categories.find(c=>S.cat&&c.toLowerCase().startsWith(S.cat.toLowerCase()))||"";
  $("f-acct").value=ACCTS.find(a=>a.toLowerCase().includes((S.acct||"\u0000").toLowerCase()))||"";$("f-scope").value=S.scope;}

// ---------------- plan & watch tabs ----------------
function status(s){const map={ok:["good","On track"],"on track":["good","On track"],reached:["good","Reached"],"at risk":["warn","At risk"],
  stretch:["warn","Stretch"],over:["bad","Over"],"off track":["bad","Off track"]};const [c,l]=map[s]||["",s];return el("span",{class:"tag "+c,text:l});}
function card(title,...kids){return el("div",{class:"card"},el("h2",{text:title}),...kids);}
function renderPlan(){const box=$("plan");const C=[];const f=A.forecast;
  if(f)C.push(card("This month so far",el("div",{class:"tile",style:"border:0;padding:0"},el("div",{class:"k",text:f.month+", day "+f.days_elapsed+" of "+f.days_in_month}),
    el("div",{class:"v",text:money(f.spent_so_far)})),el("p",{class:"small",text:"Heading for about "+money(f.projected_total)+"; a usual month is "+money(f.usual_month)+"."})));
  const B=A.budgets||[];C.push(card("Budgets",B.length?el("ul",{class:"list"},...B.map(b=>{const u=Math.min((b.used||0)*100,100);
    return el("li",{},el("div",{style:"display:flex;justify-content:space-between;gap:8px"},el("strong",{text:b.category}),status(b.status)),
      el("div",{class:"meter "+(b.status==="over"?"bad":b.status==="at risk"?"warn":"")},el("div",{style:"width:"+u+"%"})),
      el("div",{class:"small muted",text:money(b.spent)+" of "+money(b.limit)+" in "+b.month+(b.month_complete?" (full month)":", projected "+money(b.projected))}));}))
    :el("p",{class:"muted small",text:"No budgets yet. Ask Claude: \"Set a food budget of …\""})));
  const G=A.goals||[];C.push(card("Goals",G.length?el("ul",{class:"list"},...G.map(g=>el("li",{},
      el("div",{style:"display:flex;justify-content:space-between;gap:8px"},el("strong",{text:g.name}),status(g.status)),
      el("div",{class:"meter"},el("div",{style:"width:"+Math.min((g.progress||0)*100,100)+"%"})),
      el("div",{class:"small muted",text:money(g.saved)+" of "+money(g.target)+" by "+g.by+" · needs "+money(g.needed_per_month)+" a month"}))),
      A.goals_summary?el("li",{class:"small",text:A.goals_summary.readable}):null)
    :el("p",{class:"muted small",text:"No goals yet. Ask Claude: \"Add a goal to save … by …\""})));
  const T=A.tax;if(T&&T.items&&T.items.length)C.push(card("Tax checklist ("+T.financial_year+")",el("ul",{class:"list"},...T.items.map(x=>
    el("li",{},el("div",{style:"display:flex;justify-content:space-between;gap:8px"},el("strong",{text:x.section+": "+x.item}),el("span",{class:"num",text:money(x.total)})),
    el("div",{class:"small muted",text:x.note})))),el("p",{class:"small muted",text:T.caveat})));
  box.replaceChildren(...C);}
function renderWatch(){const box=$("watch");const C=[];
  const I=A.insights||[];C.push(card("What to do",I.length?el("ol",{style:"margin:0;padding-left:20px"},...I.map(i=>el("li",{style:"margin-bottom:6px"},i.text,
    i.saving?el("strong",{text:" Saves about "+money(i.saving)+" a month."}):null))):el("p",{class:"muted small",text:"Nothing flagged."})));
  const R=(A.recurring||[]).filter(r=>r.status==="active");C.push(card("Recurring payments",R.length?el("ul",{class:"list"},...R.map(r=>el("li",{},
    el("div",{style:"display:flex;justify-content:space-between;gap:8px"},el("button",{class:"small",style:"border:0;padding:0;background:none;color:var(--accent)",text:r.merchant,
      onclick:()=>{S=Object.assign({},blank,{q:r.merchant});tab("explore");render();}}),el("span",{class:"num",text:money(r.monthly_cost)+"/mo"})),
    el("div",{class:"small muted",text:r.cadence+" · "+r.account+(r.next_expected?" · next "+r.next_expected:"")+
      (r.price_change?" · price "+money(r.price_change.from)+" → "+money(r.price_change.to):"")+(r.also_on?" · also on "+r.also_on.join(", "):"")})))):el("p",{class:"muted small",text:"None found yet."})));
  const W=[];(A.duplicates||[]).forEach(x=>W.push(["Possible duplicate",x.merchant+" "+money(x.amount)+" on "+x.dates.join(" and ")+" ("+x.account+")",x.ids]));
  (A.anomalies||[]).forEach(x=>W.push(["Unusual",x.date+" "+x.merchant+" "+money(x.amount)+": "+x.reason,x.id?[x.id]:null]));
  C.push(card("Worth a look",W.length?el("ul",{class:"list"},...W.map(([k,t,ids])=>el("li",{},el("span",{class:"tag warn",text:k,style:"margin:0 6px 0 0"}),t,
    ids&&ids.length?el("div",{},el("button",{class:"small",text:"Show",onclick:()=>{S=Object.assign({},blank,{scope:"all"});hl=new Set(ids);
      const r=D.txns.find(t=>ids.includes(t.id));if(r)S.q=r.m;tab("explore");render();}})):null))):el("p",{class:"muted small",text:"Nothing unusual."})));
  const F=A.fees||{};C.push(card("Fees and charges"+(F.total?": "+money(F.total):""),(F.by_type||[]).length?el("ul",{class:"list"},...F.by_type.map(x=>el("li",{style:"display:flex;justify-content:space-between"},
    el("span",{text:x.type}),el("span",{class:"num",text:money(x.total)})))):el("p",{class:"muted small",text:"No fees found."}),
    el("button",{class:"small",text:"Show fee rows",onclick:()=>{S=Object.assign({},blank,{cat:"Fees & Charges"});tab("explore");render();}})));
  box.replaceChildren(...C);}
function renderNotes(){const box=$("notes");const N=(D.notes||[]).slice().reverse();
  if(!N.length){box.replaceChildren(el("li",{class:"muted small",text:"Nothing pinned yet. Ask a question in your chat and Claude will pin the answer here."}));return;}
  box.replaceChildren(...N.map(n=>el("li",{},el("div",{class:"small muted",text:(n.at||"").replace("T"," ")}),
    el("button",{text:n.title||"Answer",onclick:()=>{S=fromFocus(n);hl=new Set(n.highlight||[]);showRows();}}),
    n.figure&&n.figure.readable?el("div",{style:"font-weight:600",text:n.figure.readable}):null,n.note?el("div",{class:"small",style:"white-space:pre-wrap",text:n.note}):null)));}

// ---------------- tabs & wiring ----------------
const TABS=[["story","Story"],["explore","Explore"],["plan","Budgets & goals"],["watch","Subscriptions & alerts"],["notes","Chat answers"]];
function tab(id){if(!TABS.some(([k])=>k===id))id="story";curTab=id;for(const [k] of TABS){$("tab-"+k).hidden=k!==id;const b=$("tb-"+k);
  b.setAttribute("aria-selected",String(k===id));b.tabIndex=k===id?0:-1;}writeHash();}
$("tabs").replaceChildren(...TABS.map(([k,l])=>el("button",{id:"tb-"+k,role:"tab","aria-selected":"false",text:l+(k==="notes"&&D.notes.length?" ("+D.notes.length+")":""),onclick:()=>tab(k)})));
fillSelect($("f-month"),MONTHS,"All months");fillSelect($("f-cat"),D.categories,"All categories");fillSelect($("f-acct"),ACCTS,"All accounts");
let qt;$("f-q").addEventListener("input",e=>{clearTimeout(qt);qt=setTimeout(()=>{S.q=e.target.value;shown=100;render();},150);});
function flushQ(){clearTimeout(qt);S.q=$("f-q").value;}  // a search typed just before another filter isn't lost
$("f-month").addEventListener("change",e=>{flushQ();S.month=e.target.value;S.from=S.to="";render();});
$("f-cat").addEventListener("change",e=>{flushQ();S.cat=e.target.value;render();});
$("f-acct").addEventListener("change",e=>{flushQ();S.acct=e.target.value;render();});
$("f-scope").addEventListener("change",e=>{flushQ();S.scope=e.target.value;render();});
$("tabs").addEventListener("keydown",e=>{const keys={ArrowRight:1,ArrowLeft:-1,Home:"first",End:"last"};if(!(e.key in keys))return;
  e.preventDefault();const i=TABS.findIndex(([k])=>k===curTab);const k=keys[e.key];
  const j=k==="first"?0:k==="last"?TABS.length-1:(i+k+TABS.length)%TABS.length;tab(TABS[j][0]);$("tb-"+TABS[j][0]).focus();});
document.querySelectorAll("th button[data-sort]").forEach(b=>b.addEventListener("click",()=>{const k=b.dataset.sort;S.desc=S.sort===k?!S.desc:k!=="m";S.sort=k;render();}));
$("more").addEventListener("click",()=>{shown+=200;table(D.txns.filter(t=>match(t)));});
$("dlg").addEventListener("click",e=>{if(e.target===$("dlg"))$("dlg").close();});
const P=A.period||{};$("sub").textContent=(A.accounts||[]).join(" · ")+(P.from?" · "+P.from+" to "+P.to:"")+
  ((A.other_currencies||[]).length?" · also holds "+A.other_currencies.join(", ")+" (not shown)":"");
$("stamp").textContent="Updated "+D.generated.replace("T"," ")+" · reload after Claude changes the ledger";
$("foot").textContent=D.disclaimer+" Everything on this page stays on your computer.";
renderAnswer();renderPlan();renderWatch();renderNotes();render();renderStory(D.story,money);tab(startTab);
})();
</script></body></html>
"""
