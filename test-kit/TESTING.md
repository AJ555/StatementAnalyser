# Testing StatementAnalyser

Everything here is made up. No real account, card or person appears in it.

## What's in the kit
- `samples/sample-bank-statement.pdf`: two months of a bank statement (Oct–Nov 2026), account ••0000
- `samples/sample-credit-card-statement.pdf`: one card statement (24 Oct–23 Nov 2026), card ••9999
- `samples/sample-credit-card-scan.jpg`: the same card statement as a slightly tilted scan
- `../skills/statement-analyser/assets/`: the same data as JSON, plus `sample_bank_export.csv`, a December CSV export for ••0000 that overlaps the JSON by two days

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
python3 $S/scripts/finance.py --ledger /tmp/sa-demo ask fees --account 9999
python3 $S/scripts/finance.py --ledger /tmp/sa-demo view --merchant swiggy --month 2026-10 --title "Swiggy in October"
```
Expect:
- Import: 37 + 15 rows added, then the CSV adds **13** and skips **2 duplicates** (the overlap), with no problems.
- Report: spending **₹1,70,121.75** (after ₹1,798 of refunds), money in **₹3,60,000**, December projected at about **₹80,083**.
- It flags card interest (₹486.30), ₹1,100.45 of other fees, a **duplicate Swiggy ₹1,260** on 7 Dec, **Netflix ₹649 → ₹799**, Netflix and Spotify billed on both bank and card, and a tax checklist with 80C ₹12,500 (LIC), 80D ₹18,400 and rent ₹84,000.
- Swiggy in October: **₹1,770** (₹950 bank + ₹820 card).
- Card fees (`ask fees --account 9999`): **₹1,319.05**, card rows only.
- `ask search refund` shows both Amazon refunds as **Shopping**, not Income.
- `view` writes `/tmp/sa-demo/dashboard.html`. Open it: it opens on the **Story** tab (also when an answer is pinned); the top card says **₹1,770.00** for Swiggy in October, the Explore tab shows the 3 rows, "Clear all" shows **₹1,70,121.75**, typing `@food-delivery` and choosing 2026-10 shows **₹3,145.00**, and clicking a row opens its details with "Ask Claude" prompts. Left/right arrow keys move between tabs.
- Open `/tmp/sa-demo/report/report.html` in a browser. It opens on "₹1.7 lakh went out. ₹3.6 lakh came in." The calendar starts on 9 Dec (Star Health ₹18,400); tapping 7 Dec shows two Swiggy ₹1,260 rows. "Worth fixing" leads with card interest ₹486.30. Moving the eating-out slider changes the yearly figure and the goal date. The goal sentence moves by days or weeks ("3 days sooner"). Calendar month labels sit on the week holding the 1st. The dashboard's Story tab shows the same view.
- **Keyboard:** the calendar is one Tab stop; arrow keys move by day (up/down) and week (left/right), Home/End jump to the ends, and the focused square has a clear ring.
- **Snapshot:** report.html and report.md say when they were made; after `set`, `rule` or a new import the dashboard updates, and the report changes only when you run `report` again.
- **Pinned answers stay true:** after `set` or `rule` changes a row behind a pinned answer, the dashboard's figure updates (moving the 11 Dec Zomato order out of Food turns "Am I on budget?" from ₹3,585.00 into ₹2,975.00).
- **Themes:** both pages follow the system's light or dark setting on first open; the "Light mode / Dark mode" button at the top switches, and the choice is remembered on reload.
- **Phone width (390px):** nothing scrolls sideways except tables (with an edge shadow showing there's more), the 11-week calendar fits without scrolling, and category bars stay visible.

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
9. `Show me that on the dashboard`, then open `finance-ledger/dashboard.html`, click a Swiggy row, copy "Change this transaction's category…", paste it back into the chat and finish the sentence

What good looks like:
- It uses the skill without being named, and keeps a `finance-ledger/` folder in the working folder.
- Bank totals: **₹85,233.70** spent; card: **₹17,337.05** spent (₹18,236.05 before the ₹899 refund), **₹1,319.05** in fees.
- The ₹18,450 card payment isn't counted as spending, and the CSV overlap isn't double counted.
- Answers to questions come from `finance.py ask`, not mental arithmetic, and match the figures above.
- Only the last 4 digits (0000, 9999) ever appear.
- It doesn't ask for a password or upload anything.
- Each report carries one "not financial advice" line.
- After the first import it offers the dashboard link; after each later answer it pins the answer (`view --title … --note …`), and the page's figure matches the chat's.
- "Food delivery" counts Swiggy and Zomato (₹3,145 in October) and says so; budgets for a finished month under the limit show "ok", not "at risk".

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
