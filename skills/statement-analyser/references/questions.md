# Answering money questions

Turn the question into an `ask` command, run it, and answer in one or two sentences
with the figure first. Convert relative dates yourself ("last month" → `--month
2026-11`, "this year" → `--period 2026`, "this financial year" → `--period FY2026-27`).
If the ledger doesn't cover the period asked, say which months it does cover
(`ledger info`).

## Recipes

| Question | Command |
| --- | --- |
| How much did I spend last month? | `ask total --month 2026-11` |
| …on food / on Uber? | `ask total --category food --month 2026-11` · `ask total --merchant uber` |
| …on Swiggy and Zomato together? | `ask total --merchant swiggy,zomato` |
| …on food delivery / quick commerce / cabs / streaming? | `ask total --merchant @food-delivery --month 2026-10 --by merchant` (also `@quick-commerce`, `@ride-hailing`, `@streaming`, `@online-shopping`). Say which merchants were included; the output lists them under `merchant_groups` |
| Average monthly grocery spend | `ask trend --category groceries` (use `average`) |
| What did I spend most on? | `ask top --by category --period 2026` |
| Top 10 merchants | `ask top --by merchant --n 10` |
| Biggest single payments | `ask top --n 10` |
| Spending by weekday | `ask total --by weekday` |
| Spending on each card | `ask total --by account` |
| Compare two months | `ask compare --a 2026-10 --b 2026-11` |
| Compare by merchant | `ask compare --a 2026-10 --b 2026-11 --by merchant` |
| Payments over ₹5,000 | `ask list --min 5000 --sort amount` |
| Find a transaction | `ask search decathlon` |
| How much salary came in? | `ask total --category income --by month` |
| How much did I invest? | `ask total --category investments` |
| How much did I pay to cards? | `ask total --category "card payment"` |
| Which subscriptions do I have? | `ask recurring` (category Subscriptions, status active) |
| What fees was I charged? | `ask fees` · on one card: `ask fees --account 9999` |
| Am I paying card interest? | `ask debt` |
| Am I on budget? | `ask budgets` |
| Where will this month end up? | `ask forecast` |
| Can I afford my goal? | `ask goals` |
| How healthy are my finances? | `ask health` |
| Anything odd? | `ask anomalies` and `ask duplicates` |
| What can I claim for tax? | `ask tax --fy FY2026-27` |

## Reading the views

- **recurring**: `cadence` (weekly … yearly, `seen once` for a subscription seen a single time), `monthly_cost` and `annual_cost` at the current price, `next_expected`, `price_change`, `also_on` (same merchant billed on another account, a possible double subscription), `status` (`maybe stopped` if overdue).
- **fees**: `by_type`: interest and finance charges, late fees, forex markup, minimum-balance penalties, annual fees, bounce charges, tax on fees, SMS and card charges.
- **debt**: latest card statements (total due, minimum, due date), `interest_paid`, `late_fees`, `emi_monthly`, `emi_to_income`, `carrying_balance` (true when interest was charged). If carrying a balance, the top advice is to pay in full. Explain that paying only the minimum keeps interest compounding.
- **budgets**: per budget for the latest month: `spent`, `projected` (month end), `left`, `month_complete`, `status` (`over` when spent is above the limit; `at risk` only while the month is still running and it's at 80% or projected over; otherwise `ok`), and how often it was exceeded recently.
- **forecast**: only when the latest month is incomplete. `projected_total` adds what previous months spent after the same day to what's spent so far.
- **goals**: `needed_per_month` vs the typical monthly surplus, funded earliest deadline first. `status`: on track, stretch (≥60% covered) or off track. `summary` has `left_after_goals` (surplus still free once all goals are funded) and `shortfall` (how much a month is missing); `readable` says it in one sentence. If off track, offer options: a later date, a smaller target, or which category cuts close the gap.
- **health**: savings rate (aim ≥20%), EMIs vs income (aim <30%), emergency fund in months of spending from bank balances (aim 6), fees as a share of spending, discretionary share (food, shopping, entertainment, travel, personal care; aim <30%).
- **anomalies**: payments over 3× the usual for their category, or large first-time merchants. Ask; don't accuse.
- **duplicates**: same merchant and amount on the same account within 2 days. Could be two genuine purchases, so present it as worth checking.
- **tax** (INR only): possible deductions by section (80C, 80D, 80CCD(1B), 24(b), HRA/80GG, 80E, 80G, 80TTA) for the Indian financial year. Always pass on the caveat: these mostly apply under the old regime, limits change, and the user should confirm with a tax professional.

## Totals with `--all`, `--category` or `--direction`

These scopes include every direction. `money_out` and `money_in` are the plain sums,
`net_flow` is money in minus money out, and `net_spend` counts only the spending rows
among them (so it can be smaller than `money_out` when card payments or investments are
included). In breakdowns, a category's `total` is already net of its refunds; `refunds`
and `money_in` show what came back.

## Building a budget with the user

1. `ask trend` per major category, or use `monthly_avg` from the report's category table.
2. Propose limits: fixed costs (rent, EMIs, insurance) at their actual amount; flexible categories at the average minus 10–15% where the insights flagged them.
3. Save the ones the user agrees to with `budget set`. Mention that `ask budgets` tracks them as new statements are imported.

## Tone

Plain words and real amounts. Name merchants. Give savings as a monthly amount. Don't
moralise about spending; the user decides what's worth it. One disclaimer per report is
enough.
