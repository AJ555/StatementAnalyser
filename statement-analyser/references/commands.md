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
                  [--currency INR] [--fy FY2026-27] [--out statement-report]
                  [--format md,html,json,csv]
```

With no files it reports on the ledger; files given are analysed without being saved.
`P` can be `2026`, `2026-11`, `FY2026-27` or `2026-10-01:2026-11-15`. With mixed
currencies the report covers the most common one; pass `--currency` for others.
Baselines (typical month, budgets, forecast, goals) always use full ledger history, not
just the selected period.

Writes `report.md`, `report.html`, `analysis.json` (everything, plus the selected
transactions), `transactions.csv`, `categories.csv`, `months.csv` and `recurring.csv`.
Prints a summary: totals, top categories, insights, health, forecast, problems and
`written`.

## ask

```
finance.py ask VIEW [words...] [filters] [--by FIELD] [--n 10] [--limit 50] [--sort date|amount|recent]
```

Filters (all optional, combinable): `--month`, `--period`, `--from`, `--to`,
`--merchant` (text in merchant or description; comma for several), `--category`
(name or prefix; comma for several), `--text`, `--account` (e.g. `9999`),
`--direction debit|credit`, `--min`, `--max`, `--currency`, `--all`, and `--files`
(query files instead of the ledger).

| VIEW | Returns |
| --- | --- |
| `total` | count, money_out, money_in, net_spend, average_payment; with `--by` a breakdown |
| `top` | biggest payments, or with `--by merchant/category/month/account/weekday` the biggest groups |
| `list` | matching rows with ids (use ids with `set`) |
| `search WORDS` | rows containing all words (any direction) |
| `compare --a P --b P` | totals for both periods and per-category (or `--by merchant`) changes |
| `trend` | monthly series with average, highest and lowest month |
| `categories` | totals by category for the filters |
| `accounts` | accounts and currencies in the ledger |
| `summary`, `insights`, `recurring`, `fees`, `debt`, `budgets`, `goals`, `forecast`, `health`, `anomalies`, `duplicates`, `tax` | that section of the full analysis (respects period filters; `tax` takes `--fy`) |

Scope: unless `--category`, `--direction` or `--all` is given, rows are limited to
spending debits and refunds against them. Card bill payments, self transfers,
investments and income are excluded, and `net_spend` is debits minus refunds. Every
result states its `scope`.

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

## ledger

```
finance.py ledger info                    # accounts, date ranges, statements imported
finance.py ledger export [--out file.csv]  # all transactions as CSV
finance.py ledger remove-source FILE       # drop everything imported from FILE
finance.py ledger delete --yes             # delete the ledger folder; only after the user confirms
```
