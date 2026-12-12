# Extraction prompt

This is the instruction used to turn a statement (PDF or image) into the JSON in
`schema.md`. `scripts/extract_with_gemini.py` sends it to Gemini with an
enforced response schema. When you read the statement yourself, follow the same
instruction.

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
   Fees & Charges, Income, Card Payment, Other.
10. If a value is unreadable, omit that transaction rather than guess. Do not invent rows.
