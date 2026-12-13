"""Reading statements (JSON, CSV, XLSX) and the persistent local ledger.

The ledger is a folder (default ./finance-ledger, or $SA_LEDGER) holding:
  ledger.json   every imported transaction, de-duplicated
  rules.json    the user's categorisation rules
  budgets.json  monthly category budgets
  goals.json    savings goals
Nothing here touches the network.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from sa_core import (CATEGORIES, categorise, derive_merchant, excel_serial_to_date,
                     guess_date_order, last4, mask_digits, parse_date, parse_number,
                     private_dir, REFUND, refund_category, rule_matches, write_private)

LEDGER_VERSION = 2


def default_ledger_dir() -> Path:
    return Path(os.environ.get("SA_LEDGER") or "finance-ledger")


# ------------------------------------------------------------ JSON files --

def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data) -> None:
    write_private(path, json.dumps(data, indent=2, ensure_ascii=False))


class Ledger:
    def __init__(self, folder: Path):
        self.dir = Path(folder)
        self.data = read_json(self.dir / "ledger.json",
                              {"version": LEDGER_VERSION, "statements": [], "transactions": []})
        self.rules = read_json(self.dir / "rules.json", [])
        self.budgets = read_json(self.dir / "budgets.json", {})
        self.goals = read_json(self.dir / "goals.json", [])

    @property
    def txns(self) -> list:
        return self.data["transactions"]

    @property
    def statements(self) -> list:
        return self.data["statements"]

    def exists(self) -> bool:
        return (self.dir / "ledger.json").exists()

    OWN_FILES = (".gitignore", "ledger.json", "rules.json", "budgets.json", "goals.json",
                 "view-state.json", "dashboard.html", "dashboard.tmp")

    def delete_files(self):
        """Delete only the files this skill writes, then the folder if it's empty.
        Returns (removed, kept) file names."""
        removed = []
        for p in sorted(self.dir.iterdir()):
            own = p.name in self.OWN_FILES or (p.name.startswith(".sa-") and p.name.endswith(".tmp")) \
                or (p.name.endswith(".json.tmp") and p.name[:-4] in self.OWN_FILES)
            if own and (p.is_symlink() or p.is_file()):
                p.unlink()
                removed.append(p.name)
        kept = sorted(p.name for p in self.dir.iterdir())
        if not kept:
            self.dir.rmdir()
        return removed, kept

    def save(self, what=("ledger", "rules", "budgets", "goals")) -> None:
        private_dir(self.dir)
        gi = self.dir / ".gitignore"
        if not gi.exists():  # keep financial data out of any repo by accident
            gi.write_text("*\n", encoding="utf-8")
        if "ledger" in what:
            self.txns.sort(key=lambda t: (t["date"], t["account"], t["id"]))
            write_json(self.dir / "ledger.json", self.data)
        if "rules" in what:
            write_json(self.dir / "rules.json", self.rules)
        if "budgets" in what:
            write_json(self.dir / "budgets.json", self.budgets)
        if "goals" in what:
            write_json(self.dir / "goals.json", self.goals)

    # -- categories --------------------------------------------------------
    def recategorise(self) -> int:
        """Re-apply rules and keywords to every row the user hasn't fixed by hand."""
        changed = 0
        for t in self.txns:
            if t.get("category_source") == "user":
                continue
            cat, src, merchant = assign_category(t, self.rules, t.get("statement_category"))
            if cat != t["category"] or merchant != t["merchant"]:
                changed += 1
            t["category"], t["category_source"], t["merchant"] = cat, src, merchant
        return changed

    # -- import ------------------------------------------------------------
    def add(self, meta: dict, txns: list) -> dict:
        existing = {t["id"] for t in self.txns}
        added = dups = 0
        for t in txns:
            if t["id"] in existing:
                dups += 1
                continue
            self.txns.append(t)
            existing.add(t["id"])
            added += 1
        entry = dict(meta, imported_at=datetime.now().isoformat(timespec="seconds"),
                     rows=len(txns), added=added, duplicates=dups)
        self.data["statements"] = [s for s in self.statements
                                   if not (s.get("source_file") == meta.get("source_file")
                                           and s.get("account") == meta.get("account"))]
        self.statements.append(entry)
        self.unify_labels()
        return {"added": added, "duplicates": dups}

    def unify_labels(self) -> None:
        """One label per account: prefer a statement that named the institution."""
        best = {}
        for s in self.statements:
            if s.get("account") and s.get("institution"):
                best[s["account"]] = s["account_label"]
        for t in self.txns:
            if t["account"] in best:
                t["account_label"] = best[t["account"]]
        for s in self.statements:
            if s.get("account") in best:
                s["account_label"] = best[s["account"]]

    def account_hints(self) -> dict:
        out = {}
        for s in self.statements:
            if s.get("account"):
                out.setdefault(s["account"], {})
                for k in ("institution", "currency"):
                    if s.get(k):
                        out[s["account"]][k] = s[k]
        return out

    def remove_source(self, source_file: str) -> int:
        before = len(self.txns)
        self.data["transactions"] = [t for t in self.txns if t.get("source_file") != source_file]
        self.data["statements"] = [s for s in self.statements if s.get("source_file") != source_file]
        return before - len(self.txns)


def assign_category(t: dict, rules: list, statement_category=None):
    """Return (category, source, merchant). Rules beat the statement's own
    category, which beats keyword guesses."""
    hay = f"{t['description']} {t['merchant']}".lower()
    for r in rules:
        if rule_matches(r, hay) and (not r.get("direction") or r["direction"] == t["direction"]):
            return r["category"], "rule", r.get("merchant") or t["merchant"]
    if statement_category in CATEGORIES:
        if statement_category == "Income" and t["direction"] == "credit" and REFUND.search(hay):
            return refund_category(t["description"], t["merchant"]), "statement", t["merchant"]
        return statement_category, "statement", t["merchant"]
    return categorise(t["description"], t["merchant"], t["direction"]), "keyword", t["merchant"]


# --------------------------------------------------------- reading files --

def read_statement(path: Path, opts: dict):
    """Return (meta, raw_rows, problems). raw rows are dicts with date,
    description, amount, direction and optional merchant/category/balance."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        return read_json_statement(path)
    if suffix in {".csv", ".tsv", ".txt"}:
        text = _read_text(path)
        delim = "\t" if suffix == ".tsv" else None
        return read_table(_csv_rows(text, delim), path, opts)
    if suffix in {".xlsx", ".xlsm"}:
        try:
            grid = xlsx_rows(path)
        except ValueError as e:
            return {}, [], [f"{path.name}: {e}"]
        return read_table(grid, path, opts)
    if suffix == ".xls":
        return {}, [], [f"{path.name}: old .xls files aren't supported; open it and save as CSV or .xlsx"]
    if suffix in {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".tif", ".tiff"}:
        return {}, [], [f"{path.name}: read the statement yourself and write transactions JSON first (see references/schema.md)"]
    return {}, [], [f"{path.name}: unsupported file type {suffix}"]


def read_json_statement(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return {}, [], [f"{path.name}: cannot read JSON ({e})"]
    if isinstance(data, list):
        data = {"statement": {}, "transactions": data}
    meta = dict(data.get("statement") or {})
    rows = data.get("transactions")
    if not isinstance(rows, list):
        return meta, [], [f"{path.name}: no 'transactions' list"]
    return meta, rows, []


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _csv_rows(text: str, delim=None) -> list:
    if delim is None:
        sample = "\n".join(text.splitlines()[:60])
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delim = ","
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim)]


def xlsx_rows(path: Path) -> list:
    """Read the first worksheet of an .xlsx with the standard library."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    try:
        return _xlsx_rows(path, ns)
    except (ET.ParseError, zipfile.BadZipFile, KeyError, IndexError, ValueError) as e:
        raise ValueError(f"could not read this .xlsx file ({type(e).__name__}); "
                         "save it again from Excel or export it as CSV") from None


XLSX_MAX_BYTES = 50 * 1024 * 1024   # uncompressed size of any part we read
XLSX_MAX_COLS = 200
XLSX_MAX_ROWS = 100_000


def _read_part(z, name: str) -> bytes:
    if z.getinfo(name).file_size > XLSX_MAX_BYTES:
        raise ValueError(f"{name} is too large to be a statement")
    return z.read(name)


def _xlsx_rows(path: Path, ns: dict) -> list:
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(_read_part(z, "xl/sharedStrings.xml"))
            for si in root.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t")))
        sheet = "xl/worksheets/sheet1.xml"
        try:
            wb = ET.fromstring(_read_part(z, "xl/workbook.xml"))
            rels = ET.fromstring(_read_part(z, "xl/_rels/workbook.xml.rels"))
            first = wb.find("m:sheets/m:sheet", ns)
            rid = first.get(f"{{{ns['r']}}}id")
            for rel in rels:
                if rel.get("Id") == rid:
                    target = rel.get("Target").lstrip("/")
                    sheet = target if target.startswith("xl/") else "xl/" + target
        except (KeyError, AttributeError, ET.ParseError):
            pass
        root = ET.fromstring(_read_part(z, sheet))
    out = []
    for row in root.iter(f"{{{ns['m']}}}row"):
        if len(out) >= XLSX_MAX_ROWS:
            raise ValueError("too many rows to be a statement")
        cells = {}
        for c in row.findall("m:c", ns):
            ref = c.get("r", "")
            col = 0
            for ch in re.match(r"[A-Z]*", ref).group(0)[:3]:
                col = col * 26 + ord(ch) - 64
            if col > XLSX_MAX_COLS:
                continue  # far-right cells are never statement columns
            t = c.get("t")
            v = c.find("m:v", ns)
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{ns['m']}}}t"))
            else:
                val = v.text if v is not None else ""
            cells[max(col - 1, 0)] = (val or "").strip()
        if cells:
            out.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return out


# ------------------------------------------------------ column detection --

FIELDS = {
    "date": ["transaction date", "txn date", "tran date", "trans date", "date",
             "posting date", "post date", "booking date", "completed date", "started date",
             "value date", "value dt"],
    "description": ["narration", "description", "transaction description", "particulars",
                    "transaction details", "details", "transaction remarks", "remarks",
                    "memo", "payee", "merchant", "name", "transaction"],
    "debit": ["withdrawal amt", "withdrawal amount", "withdrawals", "withdrawal", "debit amount",
              "debit amt", "debits", "debit", "dr amount", "dr", "money out", "paid out", "out"],
    "credit": ["deposit amt", "deposit amount", "deposits", "deposit", "credit amount",
               "credit amt", "credits", "credit", "cr amount", "cr", "money in", "paid in", "in"],
    "amount": ["transaction amount", "amount", "billing amount", "amt", "value", "local amount"],
    "type": ["dr cr", "cr dr", "debit credit", "transaction type", "txn type", "type", "d c"],
    "balance": ["closing balance", "running balance", "available balance", "balance"],
    "category": ["category"],
}


def _norm_header(h: str) -> str:
    h = re.sub(r"\(.*?\)", " ", str(h).lower())
    h = re.sub(r"\b(inr|usd|eur|gbp|aed|sgd|rs)\b", " ", h)
    return re.sub(r"[^a-z]+", " ", h).strip()


def detect_columns(header: list) -> dict:
    norm = [_norm_header(h) for h in header]
    cols, used = {}, set()
    for field, names in FIELDS.items():
        for exact in (True, False):
            for name in names:
                for i, h in enumerate(norm):
                    if i in used or not h:
                        continue
                    hit = h == name if exact else (len(name) > 3 and (h.startswith(name + " ") or h.endswith(" " + name)))
                    if hit:
                        cols[field] = i
                        used.add(i)
                        break
                if field in cols:
                    break
            if field in cols:
                break
    return cols


def find_header(rows: list):
    for i, row in enumerate(rows[:60]):
        cols = detect_columns(row)
        if "date" in cols and ("description" in cols) and (
                "amount" in cols or "debit" in cols or "credit" in cols):
            return i, cols
    return None, {}


def preamble_meta(lines: list) -> dict:
    text = "\n".join(" ".join(r) for r in lines)
    meta = {}
    m = re.search(r"(?i)(?:a/?c|account|card)\s*(?:no|number|#)?\.?\s*[:\-]?\s*([Xx*\d][Xx*\d \-]{3,})", text)
    if m and last4(m.group(1)):
        meta["account_last4"] = last4(m.group(1))
    m = re.search(r"(?i)opening balance\s*[:\-]?\s*([\d,]+\.\d{2})", text)
    if m:
        meta["opening_balance"] = float(m.group(1).replace(",", ""))
    m = re.search(r"(?i)closing balance\s*[:\-]?\s*([\d,]+\.\d{2})", text)
    if m:
        meta["closing_balance"] = float(m.group(1).replace(",", ""))
    return meta


def read_table(rows: list, path: Path, opts: dict):
    """Turn a CSV/XLSX grid into raw rows using detected columns."""
    problems = []
    hi, cols = find_header(rows)
    if hi is None:
        return {}, [], [f"{path.name}: couldn't find a header row with date, description and amount columns"]
    meta = preamble_meta(rows[:hi])
    footer = []
    currency = opts.get("currency") or "INR"
    date_cells = [r[cols["date"]] for r in rows[hi + 1:] if len(r) > cols["date"] and r[cols["date"]]]
    order = opts.get("date_order") or guess_date_order(date_cells, currency)
    stype = opts.get("type") or "bank"
    out, ignored = [], 0

    def cell(r, f):
        i = cols.get(f)
        return r[i].strip() if i is not None and i < len(r) and r[i] is not None else ""

    for r in rows[hi + 1:]:
        if not any(str(c).strip() for c in r):
            continue
        raw_date = cell(r, "date")
        try:
            if re.fullmatch(r"\d{5}(\.\d+)?", raw_date):
                d = excel_serial_to_date(raw_date)
            else:
                d = parse_date(raw_date, order)
        except ValueError:
            footer.append(r)
            ignored += 1
            continue
        desc = cell(r, "description")
        try:
            direction, amount = _amount_from(r, cell, stype, opts.get("sign"))
        except ValueError as e:
            problems.append(f"{path.name} {d.isoformat()} '{desc[:30]}': skipped ({e})")
            continue
        if amount == 0:
            ignored += 1
            continue
        row = {"date": d.isoformat(), "description": desc, "amount": amount, "direction": direction}
        bal = cell(r, "balance")
        if bal:
            try:
                row["balance"] = parse_number(bal)[0]
            except ValueError:
                pass
        if cell(r, "category"):
            row["category"] = cell(r, "category")
        out.append(row)
    meta.update({k: v for k, v in preamble_meta(footer).items() if k not in meta})
    meta.setdefault("type", stype)
    meta["_ignored_lines"] = ignored
    return meta, out, problems


def _amount_from(r, cell, stype, sign_rule):
    deb, cre = cell(r, "debit"), cell(r, "credit")
    if deb or cre:
        dv = abs(parse_number(deb)[0]) if deb and re.search(r"\d", deb) else 0.0
        cv = abs(parse_number(cre)[0]) if cre and re.search(r"\d", cre) else 0.0
        if dv and not cv:
            return "debit", dv
        if cv and not dv:
            return "credit", cv
        if not dv and not cv and not cell(r, "amount"):
            return "debit", 0.0
        if dv and cv:
            raise ValueError("both debit and credit filled")
    raw = cell(r, "amount")
    if not raw:
        raise ValueError("no amount")
    val, hint = parse_number(raw)
    typ = cell(r, "type").lower()
    if typ:
        if re.search(r"^(cr|c)$|credit|deposit|refund|payment received", typ):
            return "credit", abs(val)
        if re.search(r"^(dr|d)$|debit|withdraw|purchase|sale|charge", typ):
            return "debit", abs(val)
    if hint:
        return hint, abs(val)
    if sign_rule == "negative-credit" or (sign_rule is None and stype == "credit_card"):
        return ("credit" if val < 0 else "debit"), abs(val)
    return ("debit" if val < 0 else "credit"), abs(val)


# ----------------------------------------------------------- normalising --

def account_key(meta: dict) -> str:
    l4 = last4(meta.get("account_last4"))
    if l4:
        return f"{meta['type']}:{l4}"
    inst = re.sub(r"[^a-z]", "", str(meta.get("institution") or "").lower())
    return f"{meta['type']}:{inst or 'unknown'}"


def account_label(meta: dict) -> str:
    name = meta.get("institution") or meta["type"].replace("_", " ").title()
    l4 = last4(meta.get("account_last4"))
    return f"{name} ••{l4}" if l4 else name


STATEMENT_FIELDS = {"type", "institution", "account_last4", "currency", "period_start", "period_end",
                    "opening_balance", "closing_balance", "total_due", "minimum_due", "due_date"}


def normalise(meta: dict, rows: list, source: str, rules: list, opts: dict, hints=None):
    """Validate raw rows into ledger transactions. Returns (meta, txns, problems)."""
    problems = []
    # Keep only the statement fields the skill uses, so a full card number, customer id
    # or address the statement JSON happens to carry never reaches the ledger.
    meta = {k: v for k, v in meta.items() if k in STATEMENT_FIELDS}
    for k in ("institution", "period_start", "period_end", "due_date"):
        if meta.get(k) is not None:
            meta[k] = mask_digits(str(meta[k]))[:80]
    for k in ("type", "institution", "currency"):
        if opts.get(k):
            meta[k] = opts[k]
    if opts.get("last4"):
        meta["account_last4"] = opts["last4"]
    if meta.get("type") not in {"bank", "credit_card"}:
        problems.append(f"{source}: statement type should be 'bank' or 'credit_card' "
                        f"(got {meta.get('type')!r}); assuming 'bank'")
        meta["type"] = "bank"
    known = (hints or {}).get(account_key(meta)) if last4(meta.get("account_last4")) else None
    if known:  # same account already in the ledger: inherit its name and currency
        for k in ("institution", "currency"):
            if not meta.get(k) and known.get(k):
                meta[k] = known[k]
    if not meta.get("currency"):
        problems.append(f"{source}: currency not given; assuming INR (pass --currency to change)")
        meta["currency"] = "INR"
    meta["currency"] = str(meta["currency"]).strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", meta["currency"]):
        problems.append(f"{source}: currency should be a 3-letter code like INR or USD "
                        f"(got {meta['currency'][:20]!r}); assuming INR")
        meta["currency"] = "INR"
    if meta.get("account_last4"):
        meta["account_last4"] = last4(meta["account_last4"])
    meta["account"] = account_key(meta)
    meta["account_label"] = account_label(meta)
    meta["source_file"] = source
    order = guess_date_order([r.get("date") for r in rows if isinstance(r, dict)], meta["currency"])

    txns, seen = [], {}
    for i, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict):
                raise ValueError("not an object")
            d = parse_date(row["date"], order)
            val, hint = parse_number(row["amount"])
            amt = abs(val)
            direction = str(row.get("direction") or hint or "").lower().strip()
            direction = {"dr": "debit", "withdrawal": "debit", "out": "debit",
                         "cr": "credit", "deposit": "credit", "in": "credit"}.get(direction, direction)
            if direction not in {"debit", "credit"}:
                raise ValueError(f"direction must be debit or credit, got {row.get('direction')!r}")
            desc = mask_digits(re.sub(r"\s+", " ", str(row.get("description") or "")).strip())
            if not desc:
                raise ValueError("empty description")
        except (KeyError, ValueError, TypeError) as e:
            problems.append(f"{source} row {i}: skipped ({e})")
            continue
        merchant = mask_digits(str(row.get("merchant") or "").strip()) or derive_merchant(desc)
        bal = row.get("balance")
        try:
            bal = round(parse_number(bal)[0], 2) if bal not in (None, "") else None
        except ValueError:
            bal = None
        t = {"date": d.isoformat(), "description": desc, "merchant": merchant,
             "amount": round(amt, 2), "direction": direction, "currency": meta["currency"],
             "account": meta["account"], "account_label": meta["account_label"],
             "account_type": meta["type"], "balance": bal, "source_file": source}
        stmt_cat = row.get("category")
        if stmt_cat and stmt_cat not in CATEGORIES:
            problems.append(f"{source} row {i}: unknown category {stmt_cat!r}, recategorised")
            stmt_cat = None
        if stmt_cat:
            t["statement_category"] = stmt_cat
        t["category"], t["category_source"], t["merchant"] = assign_category(t, rules, stmt_cat)
        # Stable id so re-importing or overlapping statements don't double count.
        tail = f"{bal:.2f}" if bal is not None else re.sub(r"[^a-z0-9]", "", desc.lower())[:40]
        base = f"{meta['account']}|{t['date']}|{t['amount']:.2f}|{direction}|{tail}"
        seen[base] = seen.get(base, 0) + 1
        t["id"] = hashlib.sha1(f"{base}#{seen[base]}".encode()).hexdigest()[:12]
        txns.append(t)

    problems += reconcile(meta, txns)
    for key in ("opening_balance", "closing_balance", "total_due", "minimum_due"):
        if meta.get(key) not in (None, ""):
            try:
                meta[key] = round(parse_number(meta[key])[0], 2)
            except ValueError:
                meta.pop(key)
    if txns:
        meta.setdefault("period_start", min(t["date"] for t in txns))
        meta.setdefault("period_end", max(t["date"] for t in txns))
    meta.pop("account_number", None)
    return meta, txns, problems


def reconcile(meta: dict, txns: list) -> list:
    """Opening/closing check plus running-balance continuity."""
    problems = []
    src = meta["source_file"]
    ob, cb = meta.get("opening_balance"), meta.get("closing_balance")
    if meta["type"] == "bank" and ob not in (None, "") and cb not in (None, ""):
        try:
            net = sum(t["amount"] if t["direction"] == "credit" else -t["amount"] for t in txns)
            gap = round(parse_number(ob)[0] + net - parse_number(cb)[0], 2)
            meta["reconciliation_gap"] = gap
            if abs(gap) > 1:
                problems.append(f"{src}: opening + credits - debits misses the closing balance by "
                                f"{gap:,.2f}; rows may be missing or misread")
        except ValueError:
            pass
    rows = [t for t in txns if t.get("balance") is not None]
    if meta["type"] == "bank" and len(rows) >= 3:
        def breaks(seq):
            out = []
            for prev, cur in zip(seq, seq[1:]):
                delta = cur["amount"] if cur["direction"] == "credit" else -cur["amount"]
                if abs(prev["balance"] + delta - cur["balance"]) > 1:
                    out.append(cur)
            return out
        fwd, back = breaks(rows), breaks(rows[::-1])
        bad = fwd if len(fwd) <= len(back) else back
        if bad and len(bad) < len(rows) - 1:
            meta["balance_breaks"] = len(bad)
            sample = ", ".join(f"{b['date']} {b['description'][:25]}" for b in bad[:5])
            problems.append(f"{src}: running balance jumps at {len(bad)} row(s) ({sample}); "
                            "a row before each may be missing or have the wrong amount")
    return problems
