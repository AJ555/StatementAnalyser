# Testing StatementAnalyser

Everything here is made up. No real account, card or person appears in it.

## What's in the kit
- `samples/sample-bank-statement.pdf`: two months of a bank statement (Oct–Nov 2026), account ••0000
- `samples/sample-credit-card-statement.pdf`: one card statement (24 Oct–23 Nov 2026), card ••9999
- `samples/sample-credit-card-scan.jpg`: the same card statement as a slightly tilted scan
- `../statement-analyser/assets/`: the same data as JSON, plus `sample_bank_export.csv`, a December CSV export for ••0000 that overlaps the JSON by two days

## 1. Before you start
- Python 3.8 or newer (`python3 --version`; on Windows `python --version`). No packages to install.
- Claude Code, or another agent that supports Agent Skills.

## 2. Install
From the repo root:
```bash
bash install.sh                 # macOS / Linux, all projects (~/.claude/skills)
bash install.sh --project       # only the current folder
```
```powershell
powershell -ExecutionPolicy Bypass -File install.ps1     # Windows
```
Restart Claude Code and ask `What skills do you have?`. **statement-analyser** should be listed.

## 3. Script-only check (1 minute, no AI)
```bash
S=~/.claude/skills/statement-analyser
python3 $S/scripts/finance.py --ledger /tmp/sa-demo import \
  $S/assets/sample_bank_statement.json $S/assets/sample_card_statement.json $S/assets/sample_bank_export.csv
python3 $S/scripts/finance.py --ledger /tmp/sa-demo report --out /tmp/sa-demo/report
python3 $S/scripts/finance.py --ledger /tmp/sa-demo ask total --merchant swiggy --month 2026-10
```
Expect:
- Import: 37 + 15 rows added, then the CSV adds **13** and skips **2 duplicates** (the overlap), with no problems.
- Report: spending **₹1,70,121.75** (after ₹1,798 of refunds), money in **₹3,60,000**, December projected at about **₹80,083**.
- It flags card interest (₹486.30), ₹1,100.45 of other fees, a **duplicate Swiggy ₹1,260** on 7 Dec, **Netflix ₹649 → ₹799**, Netflix and Spotify billed on both bank and card, and a tax checklist with 80C ₹12,500 (LIC), 80D ₹18,400 and rent ₹84,000.
- Swiggy in October: **₹1,770** (₹950 bank + ₹820 card).
- Open `/tmp/sa-demo/report/report.html` in a browser. It has charts and works in light and dark mode.

Delete `/tmp/sa-demo` afterwards.

## 4. With the agent (the real test)
Open a terminal in an empty folder, copy the `samples/` folder in, start `claude`, and try these in order:

1. `Here's my bank statement, where did my money go?` + attach or name `samples/sample-bank-statement.pdf`
2. `Add my credit card statement too` → `samples/sample-credit-card-scan.jpg`
3. `How much did I spend on food delivery in October?`
4. `Which subscriptions am I paying for, and is anything charged twice?`
5. `Compare October and November`
6. `The landlord payments are rent` (it should save a rule)
7. `Set a food budget of ₹3,000 and a goal to save ₹2.5 lakh for a Japan trip by April 2027`
8. Copy `sample_bank_export.csv` from the skill's `assets/` folder in, then: `Here's my December export`, then `Am I on budget this month?`

What good looks like:
- It uses the skill without being named, and keeps a `finance-ledger/` folder in the working folder.
- Bank totals: **₹85,233.70** spent; card: **₹17,337.05** spent (₹18,236.05 before the ₹899 refund), **₹1,319.05** in fees.
- The ₹18,450 card payment isn't counted as spending, and the CSV overlap isn't double counted.
- Answers to questions come from `finance.py ask`, not mental arithmetic, and match the figures above.
- Only the last 4 digits (0000, 9999) ever appear.
- It doesn't ask for a password or upload anything.
- Each report carries one "not financial advice" line.

Category choices can vary a little between runs if the agent recategorises a row it understands better. Totals should match exactly; if one doesn't, the report's "Data checks" section usually says why.

## 5. Hosted parsing tools (Path B)
Only testable after upload to a marketplace that provides document-parsing tools. The agent should name the provider and get your OK before sending a file.

## 6. Automated tests
```bash
python3 -m unittest discover -s tests -v     # from the repo root
python3 build.py                              # runs the tests, then builds dist/statement-analyser.zip
```

## 7. Remove
Delete `~/.claude/skills/statement-analyser` (Windows `%USERPROFILE%\.claude\skills\statement-analyser`) and any `finance-ledger/` folders you created.
