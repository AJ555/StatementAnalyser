# Extraction prompt

Follow this when you read a statement (PDF, scan or photo) and write the JSON in
`schema.md`. It also works as the instruction to give a hosted parsing tool or a
sub-agent.

---

You are extracting transactions from a bank or credit card statement.

Return only JSON that matches the schema. Rules:

1. Identify whether this is a `bank` or `credit_card` statement, the institution,
   the currency and the statement period.
2. For the account or card number, return only the last 4 digits in
   `account_last4`. Never return the full number anywhere.
3. Return one object per transaction line, in the order printed, across all pages.
   Skip headers, page totals, "opening balance" or "balance brought forward" rows
   and summary boxes.
4. `date` in `YYYY-MM-DD`. Use the statement period to decide day/month order.
5. `amount` is always a positive number with no currency symbol or separators.
6. `direction` is `debit` for money out and `credit` for money in. On credit card
   statements, rows marked `Cr`, `CR` or with a minus sign are credits.
7. `description` is the narration as printed, with wrapped lines joined by a space.
   Replace any run of 8 or more digits with `XXXX` plus its last 4 digits.
8. `merchant` is a short clean payee name if one is clear; otherwise omit it.
9. `category` is one of: Food & Dining, Groceries, Shopping, Transport, Travel,
   Utilities, Subscriptions, Housing, Health, Education, Entertainment,
   Personal Care, Insurance, EMI & Loans, Investments, Transfers, Cash,
   Self Transfer, Fees & Charges, Income, Card Payment, Other. Omit it if unsure.
10. Include `balance` (the running balance after the row) when the statement prints one,
    and `opening_balance`, `closing_balance` in `statement` when shown. For card
    statements include `total_due`, `minimum_due` and `due_date`.
11. If a value is unreadable, omit that transaction rather than guess, and note it so
    you can tell the user. Do not invent rows.
12. Before importing, add up debits and credits and compare with the statement's own
    totals or balances. Fix any mismatch first.
