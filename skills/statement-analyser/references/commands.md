# Command reference

Run as `python3 <skill-dir>/scripts/finance.py [--ledger DIR] COMMAND ...` from the
user's working folder. Output is JSON on stdout. Exit code 1 means nothing usable was
found or the command failed; the JSON says why.

## Ledger location

`./finance-ledger/` by default, or `--ledger DIR`, or the `SA_LEDGER` environment
variable. Files inside:

| File | Contents |
| --- | --- |
| `ledger.json` | statements imported and every transaction (masked to last 4 digits) |
| `rules.json` | categorisation rules: `[{"match": "landlord", "category": "Housing", "merchant": "Rent"}]` |
| `budgets.json` | `{"Food & Dining": 8000, "Total": 60000}` monthly limits |
| `goals.json` | `[{"name": "...", "target": 300000, "saved": 50000, "by": "2027-06-30"}]` |
| `dashboard.html` | the interactive dashboard, written by `view` and refreshed after every change |
| `view-state.json` | the dashboard's current focus and the answers pinned to it |
| `.gitignore` | `*`, so the folder isn't committed to a repo |

Files are written atomically and are readable only by the owner (where the OS allows it).

## import / check

```
finance.py import FILE [FILE ...] [--type bank|credit_card] [--institution NAME]
                       [--last4 1234] [--currency INR] [--date-order dmy|mdy]
                       [--sign negative-debit|negative-credit]
finance.py check  FILE [FILE ...]   (same options; saves nothing)
```

- **JSON**: the format in `schema.md`. Its `statement` block supplies type, institution, last 4 and currency; the options override it.
- **CSV / TSV / XLSX**: the header row is found automatically, even below bank preamble lines. The account number in the preamble supplies the last 4 digits, and opening and closing balances in the footer are picked up. Columns are recognised by name:
  - date: Date, Txn Date, Transaction Date, Posting Date, Value Date …
  - description: Narration, Description, Particulars, Details, Remarks, Memo, Payee …
  - money out/in: Withdrawal Amt / Deposit Amt, Debit / Credit, Money Out / Money In, Paid out / Paid in
  - or a single Amount column, with a Dr/Cr or Type column, a trailing `Cr`/`Dr`, or a sign
  - balance: Balance, Closing Balance, Running Balance
  - category (optional): Category
- **Single signed amount column**: for a bank, negative = money out; for `--type credit_card`, negative = payment or refund. Override with `--sign`.
- **Dates**: day/month order is inferred from the file (any day > 12 settles it); otherwise DMY, or MDY for USD. Force with `--date-order`.
- **Duplicates**: each transaction gets a stable id from account, date, amount, direction and running balance (or description). Re-imports and overlaps are skipped and counted under `duplicates`.
- **Same account, different files**: give the same `--last4` so a CSV and a PDF-derived JSON land on one account. Institution and currency carry over from earlier imports of that account.
- **Checks**: opening + credits − debits vs closing balance, and row-by-row running-balance continuity. A gap means a missing or misread row.

Output: `imported[]` (rows, added, duplicates per file), `problems[]`, `uncategorised`.

## report

```
finance.py report [FILE ...] [--month YYYY-MM | --period P | --from X --to Y]
                  [--currency INR] [--fy FY2026-27] [--account 9999] [--out statement-report]
                  [--format md,html,json,csv]
```

With no files it reports on the ledger; files given are analysed without being saved.
`P` can be `2026`, `2026-11`, `FY2026-27` or `2026-10-01:2026-11-15`.
`--account` limits the report to accounts whose label contains the text (one card, say). With mixed
currencies the report covers the most common one; pass `--currency` for others.
Baselines (typical month, budgets, forecast, goals) always use full ledger history, not
just the selected period.

Writes `report.md`, `report.html` (the interactive Story: headline, daily calendar,
leaks, what-if sliders, goal rings, then categories, months, recurring, budgets, health,
fees, cards, tax and data checks; offline, no external fonts or scripts), `analysis.json`
(everything, plus the selected transactions), `transactions.csv`, `categories.csv`, `months.csv` and `recurring.csv`.
Prints a summary: totals, top categories, insights, health, forecast, problems and
`written`.

## ask

```
finance.py ask VIEW [words...] [filters] [--by FIELD] [--n 10] [--limit 50] [--sort date|amount|recent]
```

Filters (all optional, combinable): `--month`, `--period`, `--from`, `--to`,
`--merchant` (text in merchant or description; comma for several; `@food-delivery`,
`@quick-commerce`, `@ride-hailing`, `@streaming`, `@online-shopping` expand to a list
of brands, echoed back as `merchant_groups`), `--category`
(name or prefix; comma for several), `--text`, `--account` (e.g. `9999`),
`--direction debit|credit`, `--min`, `--max`, `--currency`, `--all`, and `--files`
(query files instead of the ledger).

| VIEW | Returns |
| --- | --- |
| `total` | count, money_out, money_in, net_spend, net_flow, average_payment; with `--by` a breakdown (`total` per group is net of refunds; `refunds` and `money_in` show what came back) |
| `top` | biggest payments, or with `--by merchant/category/month/account/weekday` the biggest groups |
| `list` | matching rows with ids (use ids with `set`) |
| `search WORDS` | rows containing all words (any direction) |
| `compare --a P --b P` | totals for both periods and per-category (or `--by merchant`) changes |
| `trend` | monthly series with average, highest and lowest month |
| `categories` | totals by category for the filters |
| `accounts` | accounts and currencies in the ledger |
| `summary`, `insights`, `recurring`, `fees`, `debt`, `budgets`, `goals`, `forecast`, `health`, `anomalies`, `duplicates`, `tax` | that section of the full analysis. Takes a period, `--currency` and `--account` (e.g. `ask fees --account 9999` for one card); `tax` takes `--fy`. Other filters are refused with a pointer to `ask list` / `ask total` rather than silently ignored |

Scope: unless `--category`, `--direction` or `--all` is given, rows are limited to
spending debits and refunds against them. Card bill payments, self transfers,
investments and income are excluded, and `net_spend` is debits minus refunds. With
those options every direction is included: `net_flow` is money in minus money out and
`net_spend` still counts only the spending rows among them. Every result states its
`scope`.

## rule / set

```
finance.py rule add --match TEXT --category CAT [--merchant NAME] [--direction debit|credit] [--regex]
finance.py rule list
finance.py rule remove --match TEXT
finance.py set ID [ID ...] --category CAT [--merchant NAME]
```

Rules match lower-case text in description + merchant, run before keyword matching,
and apply to existing rows straight away (except rows fixed with `set`). Category names
are matched loosely ("food" → "Food & Dining").

## budget / goal

```
finance.py budget set CATEGORY AMOUNT      # CATEGORY may be Total
finance.py budget list | remove CATEGORY
finance.py goal add --name N --target X --by YYYY-MM-DD [--saved Y]
finance.py goal update --name N [--saved Y] [--target X] [--by D]
finance.py goal list | remove --name N
```

## view (interactive dashboard)

```
finance.py view                                      # write or refresh <ledger>/dashboard.html
finance.py view --merchant swiggy --month 2026-10 \
    --title "Swiggy in October?" --note "₹1,770 over 3 orders"   # focus on an answer and pin it
finance.py view [--highlight ID,ID] [--no-pin] [--reset] [--clear-notes] [--out FILE]
```

Takes the same filters as `ask` (`--month`, `--period`, `--from`, `--to`, `--merchant`
with `@groups`, `--category`, `--account`, `--text`, `--direction`, `--all`). With
filters, the figure is computed exactly as `ask total` would and shown at the top with
the title, note and the equivalent command; `--highlight` marks rows. A title or note
also pins the answer to the "Chat answers" tab (last 40 kept) unless `--no-pin`.
`--reset` drops the focus; `--clear-notes` empties the pinned list.

One self-contained HTML file, no network or external scripts, owner-only permissions.
The viewer can filter by search (`@groups` work), month, category, account and scope;
click chart bars to filter; sort the table; open a row for its details; and copy
prompts back to the chat ("change this category to…", "always categorise this merchant
as…", "why is this high?"). Tabs: Explore, Budgets & goals, Subscriptions & alerts, Chat
answers. Filters persist in the URL, so a reload keeps the view unless a new focus was
written. `import`, `rule`, `set`, `budget`, `goal` and `ledger remove-source` refresh it
automatically once it exists, and say so in `dashboard_refreshed`.

Output: `written`, `open` (a `file://` URL), `focus` (title, figure, command),
`pinned_answers`.

## ledger

```
finance.py ledger info                    # accounts, date ranges, statements imported
finance.py ledger export [--out file.csv]  # all transactions as CSV
finance.py ledger remove-source FILE       # drop everything imported from FILE
finance.py ledger delete --yes             # delete the ledger; only after the user confirms. Removes only the
                                           # skill's own files, refuses a folder without ledger.json, and lists
                                           # any other files it left ("deleted": false if there was no ledger)
```
