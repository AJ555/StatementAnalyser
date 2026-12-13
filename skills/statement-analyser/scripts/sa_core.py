"""Shared helpers for StatementAnalyser: categories, parsing, masking, money.

Standard library only. Python 3.8+.
"""
from __future__ import annotations

import calendar
import json
import os
import re
import tempfile
from datetime import date, datetime, timedelta

CATEGORIES = [
    "Food & Dining", "Groceries", "Shopping", "Transport", "Travel", "Utilities",
    "Subscriptions", "Housing", "Health", "Education", "Entertainment",
    "Personal Care", "Insurance", "EMI & Loans", "Investments", "Transfers",
    "Self Transfer", "Cash", "Fees & Charges", "Income", "Card Payment", "Other",
]
# Categories that are not spending: money moved, saved or received.
NON_SPEND = {"Income", "Card Payment", "Investments", "Self Transfer"}

# Order matters: first match wins. Patterns run against the lower-cased
# "description merchant" text of a debit.
KEYWORDS = [
    ("Card Payment", [r"payment received", r"thank you for (your )?payment",
                      r"credit ?card payment", r"\bcc payment", r"autopay.*card",
                      r"card bill", r"bbps.*card", r"\bcard ?payment\b"]),
    ("Self Transfer", [r"\bself\b", r"own account", r"\bto self\b", r"sweep (in|out)",
                       r"auto ?sweep", r"between (my )?accounts"]),
    # Specific fee phrases first; generic "fee"/"charges" come later so that
    # "school fee" or "maintenance charges" land in their real category.
    ("Fees & Charges", [r"late (payment )?fee", r"annual fee", r"joining fee",
                        r"finance charges?", r"interest debit", r"\binterest charged",
                        r"markup", r"surcharge", r"penalty", r"min(imum)? ?bal",
                        r"\bsms (alert )?charges?", r"\bgst on\b", r"\bigst\b", r"\bcgst\b",
                        r"\bsgst\b", r"overdraft (fee|interest)", r"cash advance fee",
                        r"non[- ]maintenance", r"bounce", r"\becs return", r"debit card fee",
                        r"atm (fee|charges?)", r"foreign transaction fee", r"\bovd\b"]),
    ("Subscriptions", [r"netflix", r"spotify", r"prime ?video", r"amazon prime",
                       r"hotstar", r"jiocinema", r"youtube ?premium", r"google ?one",
                       r"icloud", r"apple\.com", r"apple ?bill", r"itunes", r"openai",
                       r"chatgpt", r"anthropic", r"claude\.ai", r"adobe", r"microsoft ?365",
                       r"linkedin premium", r"\bgym\b", r"cult\.?fit", r"zee5", r"sonyliv",
                       r"audible", r"kindle unlimited", r"github", r"notion", r"dropbox",
                       r"canva", r"hulu", r"disney", r"\bhbo\b", r"\bmax\.com", r"peacock",
                       r"paramount", r"crunchyroll", r"apple ?tv", r"patreon", r"substack",
                       r"swiggy one", r"zomato gold", r"duolingo", r"\bnyt\b", r"medium\.com",
                       r"planet fitness", r"puregym", r"\bshahid\b", r"\bosn\b"]),
    ("Food & Dining", [r"swiggy", r"zomato", r"restaurant", r"\bcafe\b", r"coffee",
                       r"starbucks", r"mcdonald", r"domino", r"pizza", r"\bkfc\b",
                       r"burger", r"bakery", r"eatery", r"dining", r"chaayos", r"haldiram",
                       r"eatsure", r"doordash", r"uber ?eats", r"grubhub", r"deliveroo",
                       r"just ?eat", r"talabat", r"grab ?food", r"foodpanda", r"chipotle",
                       r"subway", r"\bpret\b", r"greggs", r"taco bell", r"dunkin",
                       r"wendy", r"nando", r"costa coffee", r"tim hortons", r"\bbar\b", r"\bpub\b", r"bistro", r"\bdhaba\b"]),
    ("Groceries", [r"bigbasket", r"blinkit", r"zepto", r"instamart", r"dmart",
                   r"reliance (fresh|smart|retail)", r"more retail", r"spencer",
                   r"supermarket", r"grocer", r"walmart", r"tesco", r"costco", r"kirana",
                   r"nature'?s basket", r"jiomart", r"whole ?foods", r"trader joe",
                   r"kroger", r"safeway", r"instacart", r"aldi", r"lidl", r"sainsbury",
                   r"\basda\b", r"morrisons", r"waitrose", r"\bco-?op\b", r"carrefour",
                   r"\brewe\b", r"edeka", r"albert heijn", r"\blulu\b", r"spinneys",
                   r"fairprice", r"cold storage", r"\bocado\b", r"publix", 
                   r"\bmarket\b"]),
    ("Transport", [r"\buber\b", r"\bola\b", r"rapido", r"\bmetro\b", r"\bfuel",
                   r"petrol", r"diesel", r"hpcl", r"bpcl", r"iocl", r"indian oil",
                   r"\bshell\b", r"parking", r"fastag", r"\btoll", r"namma yatri", r"\blyft\b",
                   r"careem", r"\bgrab\b", r"\bbolt\b", r"free ?now", r"\btfl\b",
                   r"trainline", r"\bmta\b", r"\bsalik\b", r"\brta\b", r"ez-?link",
                   r"chevron", r"exxon", r"\bbp\b", r"esso", r"texaco", r"\bnol\b",
                   r"\bclipper\b", r"oyster", r"\btransit\b"]),
    ("Travel", [r"indigo", r"air ?india", r"vistara", r"akasa", r"spicejet",
                r"airlines?", r"airways", r"makemytrip", r"goibibo", r"cleartrip",
                r"yatra", r"booking\.com", r"airbnb", r"\bhotel", r"\boyo\b", r"irctc",
                r"redbus", r"expedia", r"agoda", r"emirates", r"ryanair", r"easyjet",
                r"lufthansa", r"\bdelta\b", r"united air", r"american air", r"marriott",
                r"hilton", r"\bhyatt\b", r"\bihg\b", r"\bamtrak\b", r"eurostar",
                r"flydubai", r"etihad", r"qatar air", r"singapore air", r"skyscanner"]),
    ("Utilities", [r"electricity", r"bescom", r"tneb", r"msedcl", r"bses", r"tata power",
                   r"adani (electricity|energy)", r"water (board|bill)", r"\bgas\b",
                   r"broadband", r"airtel", r"\bjio\b", r"vodafone", r"\bvi\b",
                   r"recharge", r"\bdth\b", r"tata ?play", r"act fibernet", r"bsnl",
                   r"postpaid", r"comcast", r"xfinity", r"verizon", r"at&t", r"t-?mobile",
                   r"spectrum", r"british gas", r"octopus energy", r"\bedf\b",
                   r"thames water", r"\bbt\b", r"virgin media", r"\bsky\b", r"\bee\b",
                   r"\bdewa\b", r"etisalat", r"\be&\b", r"\bdu (mobile|telecom|postpaid|prepaid)", r"singtel",
                   r"sp group", r"starhub", r"pg&e", r"con ?ed", r"utility"]),
    ("Housing", [r"\brent\b", r"maintenance", r"society", r"nobroker", r"home loan",
                 r"property tax", r"mygate", r"council tax", r"mortgage", r"\bhoa\b",
                 r"letting", r"landlord", r"nobrokerhood", r"ejari"]),
    ("Health", [r"pharma", r"apollo", r"\b1mg\b", r"pharmeasy", r"netmeds",
                r"hospital", r"clinic", r"diagnostic", r"medical", r"chemist",
                r"practo", r"\blab\b", r"\bcvs\b", r"walgreens", r"boots", r"dental",
                r"dentist", r"optician", r"\bnhs\b", r"medplus", r"aster (pharmacy|clinic|hospital)"]),
    ("Education", [r"school", r"college", r"universit", r"udemy", r"coursera",
                   r"tuition", r"byju", r"unacademy", r"\bbooks?\b", r"exam fee",
                   r"\bedx\b", r"skillshare", r"masterclass", r"tuition", r"\bcourse"]),
    ("Entertainment", [r"bookmyshow", r"\bpvr\b", r"inox", r"cinema", r"steam",
                       r"playstation", r"xbox", r"district", r"nintendo", r"ticketmaster",
                       r"\bamc\b", r"odeon", r"\bvue\b", r"cineworld", r"eventbrite",
                       r"\bvox\b", r"concert", r"\bgolf\b"]),
    ("Personal Care", [r"salon", r"\bspa\b", r"urban ?company", r"parlour",
                       r"barber", r"sephora", r"\bulta\b", r"lakme"]),
    ("Insurance", [r"\blic\b", r"insurance", r"policy ?bazaar", r"premium",
                   r"\bgeico\b", r"aviva", r"\baxa\b", r"allianz", r"hdfc ergo",
                   r"star health", r"niva bupa", r"\backo\b", r"digit insurance"]),
    ("EMI & Loans", [r"\bemi\b", r"\bloan\b", r"bajaj fin", r"\bnach\b.*(fin|loan)",
                     r"student loan", r"car loan", r"auto loan", r"klarna", r"affirm",
                     r"afterpay", r"\bsimpl\b", r"lazypay", r"\bbnpl\b", r"tabby", r"tamara"]),
    ("Investments", [r"\bsip\b", r"mutual fund", r"zerodha", r"groww", r"upstox",
                     r"\bkuvera\b", r"\bnps\b", r"\bppf\b", r"fixed deposit", r"\bfd\b",
                     r"\brd\b", r"indian clearing corp", r"\belss\b", r"coin by zerodha",
                     r"vanguard", r"fidelity", r"schwab", r"robinhood", r"etoro",
                     r"trading 212", r"hargreaves", r"\bisa\b", r"\b401k\b", r"\bira\b",
                     r"wealthfront", r"betterment", r"sarwa", r"stashaway", r"syfe",
                     r"\bsgb\b", r"brokerage"]),
    ("Shopping", [r"amazon", r"\bamzn\b", r"flipkart", r"myntra", r"ajio", r"nykaa", r"meesho",
                  r"tata ?cliq", r"croma", r"reliance digital", r"decathlon", r"ikea",
                  r"\bh&m\b", r"zara", r"lifestyle", r"shoppers stop", r"pantaloons",
                  r"westside", r"target", r"best ?buy", r"ebay", r"etsy", r"argos",
                  r"\bjohn lewis\b", r"primark", r"uniqlo", r"\bnoon\b",
                  r"namshi", r"shopee", r"lazada", r"temu", r"shein", r"aliexpress",
                  r"apple store", r"\bmall\b", r"\bstore\b"]),
    ("Cash", [r"\batm\b", r"cash withdrawal", r"\bnwd\b", r"\bawd\b", r"cash wdl"]),
    # Generic fee words, after the merchant categories.
    ("Fees & Charges", [r"\bfees?\b", r"\bcharges?\b", r"\binterest\b"]),
    ("Transfers", [r"\bupi\b", r"\bneft\b", r"\bimps\b", r"\brtgs\b", r"transfer",
                   r"paytm", r"phonepe", r"gpay", r"google pay", r"zelle", r"venmo",
                   r"cash ?app", r"paypal", r"revolut", r"\bwise\b", r"\bach\b",
                   r"faster payment", r"standing order", r"\bsepa\b", r"\bfps\b",
                   r"\bpaynow\b"]),
]
CREDIT_INCOME = [r"salary", r"\bsal\b", r"payroll", r"interest (credit|paid)",
                 r"\bint\.? ?pd", r"dividend", r"refund", r"reversal", r"cashback",
                 r"\brev\b", r"bonus", r"direct dep", r"stipend", r"pension"]
REFUND = re.compile(r"refund|reversal|reversed|cashback|cash back|\brev\b|chargeback", re.I)

GENERIC_TOKENS = {
    "upi", "neft", "imps", "rtgs", "pos", "ecom", "pur", "purchase", "txn",
    "payment", "pay", "debit", "credit", "card", "visa", "mastercard", "rupay", "amex",
    "ach", "nach", "bil", "bill", "onl", "online", "ref", "to", "from", "by",
    "the", "ltd", "pvt", "private", "limited", "india", "in", "www", "com",
    "co", "inc", "llc", "mb", "ib", "si", "autopay", "mandate", "xxxx",
    "refund", "reversal", "reversed", "rev", "cashback", "chargeback", "rfnd",
    "subscription", "trip", "tickets", "internet", "membership", "order",
    "charges", "withdrawal", "payments", "services", "systems", "sq", "tst",
    "bangalore", "bengaluru", "mumbai", "delhi", "new", "chennai", "hyderabad",
    "pune", "kolkata", "gurgaon", "gurugram", "noida", "london", "dubai",
    "singapore", "york", "san", "francisco", "uk", "us", "usa", "gb", "ae", "sg",
}

ACRONYMS = {"lic", "atm", "sbi", "hdfc", "icici", "emi", "sip", "upi", "nps", "ppf", "kfc", "pvr",
            "bp", "hp", "irctc", "bescom", "tneb", "bses", "uk", "us", "usa", "uae", "dewa", "tfl", "ee",
            "bt", "ikea", "h&m", "dmart", "ola", "act", "cvs", "nhs", "jio", "dth", "gst", "igst"}

SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "AED": "AED ", "SGD": "S$",
           "AUD": "A$", "CAD": "C$", "JPY": "¥", "CHF": "CHF ", "NZD": "NZ$", "SAR": "SAR ",
           "HKD": "HK$", "ZAR": "R", "MYR": "RM", "LKR": "Rs ", "NPR": "Rs ", "PKR": "Rs ",
           "BDT": "৳"}


# ---------------------------------------------------------------- masking --

def mask_digits(text: str) -> str:
    """Mask long numbers to XXXX + last 4: runs of 8+ digits with spaces inside, and
    runs of 12+ digits split by - . or / (card or account numbers written 4111-1111-...).
    Dates (8 digits at most) are left alone."""
    def repl(m, need):
        digits = re.sub(r"\D", "", m.group(0))
        return "XXXX" + digits[-4:] if len(digits) >= need else m.group(0)
    text = re.sub(r"\d+(?:[-./ ]\d+){2,}", lambda m: repl(m, 12), text)
    return re.sub(r"\d[\d ]{6,}\d", lambda m: repl(m, 8), text)


# ------------------------------------------------------------- safe output --

_SCRIPT_ESCAPES = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def script_json(obj, **kw) -> str:
    """JSON that is safe inside an HTML <script> block: no character in it can close
    the block, open a comment, or end a JS line."""
    text = json.dumps(obj, ensure_ascii=False, **kw)
    return re.sub("[<>&\u2028\u2029]", lambda m: _SCRIPT_ESCAPES[m.group(0)], text)


def safe_cell(value):
    """Stop spreadsheet apps running a cell as a formula (CSV injection)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(value.replace(",", ""))  # a plain negative number stays a number
            return value
        except ValueError:
            return "'" + value
    return value


def write_private(path, text: str, encoding: str = "utf-8", newline=None) -> None:
    """Write a file readable only by its owner, atomically. A temp file with a random
    name is made in the same folder, then moved over the target, so a symlink planted
    at the target is replaced rather than written through."""
    path = os.fspath(path)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".sa-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as fh:
            fh.write(text)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def private_dir(path) -> None:
    """Create a folder readable only by its owner (or tighten one the skill created)."""
    os.makedirs(path, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def last4(value) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[-4:]


# ---------------------------------------------------------------- numbers --

def parse_number(value):
    """Parse an amount. Returns (signed float, hint) where hint is
    'credit', 'debit' or None from a trailing Cr/Dr marker."""
    if isinstance(value, bool):
        raise ValueError(f"not a number: {value!r}")
    if isinstance(value, (int, float)):
        return float(value), None
    s = str(value).strip()
    hint = None
    m = re.search(r"(?i)\b(cr|dr)\.?\s*$", s) or re.search(r"(?i)^\s*(cr|dr)\b", s)
    if m:
        hint = "credit" if m.group(1).lower() == "cr" else "debit"
    neg = s.startswith("-") or s.endswith("-") or (s.startswith("(") and s.endswith(")"))
    s = re.sub(r"(?i)\b(cr|dr|inr|rs|usd|eur|gbp|aed|sgd)\b\.?", "", s)
    s = re.sub(r"[^\d.]", "", s)
    if not s or s == "." or s.count(".") > 1:
        raise ValueError(f"not a number: {value!r}")
    num = float(s)
    return (-num if neg else num), hint


def parse_amount(value) -> float:
    return abs(parse_number(value)[0])


# ------------------------------------------------------------------ dates --

DMY = ["%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d.%m.%Y", "%d.%m.%y"]
MDY = ["%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y"]
NAMED = ["%d %b %Y", "%d %b %y", "%d-%b-%Y", "%d-%b-%y", "%d %B %Y", "%d-%B-%Y",
         "%b %d, %Y", "%b %d %Y", "%B %d, %Y", "%B %d %Y", "%d/%b/%Y", "%d/%b/%y",
         "%d %b, %Y", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"]


def parse_date(value, order: str = "dmy") -> date:
    """Parse a date string. order is 'dmy' or 'mdy' for numeric dates."""
    if isinstance(value, (date, datetime)):
        return value if isinstance(value, date) and not isinstance(value, datetime) else value.date()
    s = str(value).strip()
    s = re.sub(r"[T ]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?\s*(am|pm|AM|PM)?(Z|[+-]\d{2}:?\d{2})?$", "", s).strip()
    s = re.sub(r"\s+", " ", s)
    try:
        return date.fromisoformat(s[:10]) if re.match(r"^\d{4}-\d{2}-\d{2}", s) else _strp(s, order)
    except ValueError:
        return _strp(s, order)


def _strp(s: str, order: str) -> date:
    fmts = (MDY + DMY if order == "mdy" else DMY + MDY) + NAMED
    for fmt in fmts:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date: {s!r}")


def guess_date_order(samples, currency: str = "INR") -> str:
    """Look at numeric dates like 03/10/2026 to decide day/month order."""
    for s in samples:
        m = re.match(r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-]\d{2,4}", str(s))
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            return "dmy"
        if b > 12 >= a:
            return "mdy"
    return "mdy" if currency == "USD" else "dmy"


def excel_serial_to_date(x: float) -> date:
    return date(1899, 12, 30) + timedelta(days=int(float(x)))


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def parse_period(text: str):
    """'2026-10' | '2026' | '2026-10-01:2026-11-15' | 'FY2026-27' -> (start, end)."""
    s = str(text).strip()
    m = re.fullmatch(r"(?i)fy ?(\d{4})(?:[-/](\d{2,4}))?", s)
    if m:
        y = int(m.group(1))
        return date(y, 4, 1), date(y + 1, 3, 31)
    if ":" in s:
        a, b = s.split(":", 1)
        start = parse_period(a)[0]
        end = parse_period(b)[1]
        return start, end
    if re.fullmatch(r"\d{4}", s):
        y = int(s)
        return date(y, 1, 1), date(y, 12, 31)
    if re.fullmatch(r"\d{4}-\d{1,2}", s):
        y, mo = map(int, s.split("-"))
        d = date(y, mo, 1)
        return d, month_end(d)
    d = parse_date(s)
    return d, d


# --------------------------------------------------------- categorisation --

def derive_merchant(description: str) -> str:
    text = re.sub(r"(?i)\.(com|in|co|net|org|ae|sg)\b", "", mask_digits(description))
    m = re.match(r"(?i)\s*upi[-/ ]+(?:(?:p2[pm]|dr|cr)[-/ ]+)?([^-/@]+)", text)
    cand = m.group(1) if m and not re.fullmatch(r"[\dX ]+", m.group(1)) else text
    tokens = re.split(r"[\s\-/*_|:,#@()]+", cand)
    keep = []
    for t in tokens:
        tl = t.lower().strip(".'")
        if not tl or tl in GENERIC_TOKENS or re.search(r"\d", tl) or len(tl) < 2:
            continue
        keep.append(t.strip(".'"))
        if len(keep) == 3:
            break
    name = " ".join(keep) or description[:24].strip()
    if name.isupper() or name.islower():
        name = " ".join(w.upper() if w.lower() in ACRONYMS else _cap(w) for w in name.split())
    return name


def _cap(word: str) -> str:
    """Capitalise each part split by . or - ('cult.fit' -> 'Cult.Fit'), keeping "Joe's"."""
    return re.sub(r"[A-Za-z]+(?:'[a-z]+)?", lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), word.lower())


def norm_key(merchant: str) -> str:
    return re.sub(r"[^a-z]", "", merchant.lower())[:20] or merchant.lower()


def rule_matches(rule: dict, hay: str) -> bool:
    pat = str(rule.get("match", "")).lower()
    if not pat:
        return False
    if rule.get("regex"):
        try:
            return re.search(pat, hay) is not None
        except re.error:
            return False
    return pat in hay


def categorise(desc: str, merchant: str, direction: str):
    """Keyword categorisation. Returns a category name."""
    hay = f"{desc} {merchant}".lower()
    if direction == "credit":
        if REFUND.search(hay):
            # Money back goes to the category it came from (Shopping for an
            # Amazon refund), so it reads as a refund, not as income.
            return refund_category(desc, merchant)
        if any(re.search(p, hay) for p in CREDIT_INCOME):
            return "Income"
        for cat in ("Card Payment", "Self Transfer"):
            if any(re.search(p, hay) for p in dict(KEYWORDS)[cat]):
                return cat
        return "Income"
    for cat, pats in KEYWORDS:
        if any(re.search(p, hay) for p in pats):
            return cat
    return "Other"


def refund_category(desc: str, merchant: str) -> str:
    """Best guess at which spending category a refund belongs to."""
    cleaned = REFUND.sub(" ", f"{desc} {merchant}")
    cat = categorise(cleaned, "", "debit")
    return cat if cat not in {"Transfers", "Other", "Fees & Charges"} else "Other"


# ------------------------------------------------------------------ money --

def money(x: float, cur: str) -> str:
    sym = SYMBOLS.get(cur, (cur + " ") if cur else "")
    sign = "-" if x < 0 else ""
    x = abs(x)
    if cur == "INR":  # Indian grouping: 1,23,456.78
        whole, frac = f"{x:.2f}".split(".")
        head, tail = whole[:-3], whole[-3:]
        if head:
            head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
            whole = f"{head},{tail}"
        return f"{sign}{sym}{whole}.{frac}"
    if cur == "JPY":
        return f"{sign}{sym}{x:,.0f}"
    return f"{sign}{sym}{x:,.2f}"


def region(cur: str) -> str:
    return "IN" if cur == "INR" else "GLOBAL"
