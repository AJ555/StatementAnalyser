---
name: statement-analyser
description: Analyse bank and credit card statements (PDF or scanned image). Extracts every transaction, categorises spending (food, groceries, shopping, subscriptions, fees and more), finds recurring charges and hidden fees, and suggests concrete ways to save with estimated monthly amounts. Use this whenever the user shares a bank statement, credit card statement, account statement or e-statement, or asks where their money is going, what they spend on, which subscriptions they pay for, whether they were charged fees, or how to cut spending, even if they don't say "analyse".
license: MIT
---

# StatementAnalyser

Turn a bank or credit card statement into a clear picture of spending: totals by
category and month, top merchants, recurring charges, fees, and savings ideas
with estimated monthly amounts.

The work has two stages:

1. **Extract** the statement into transactions JSON (`references/schema.md`).
2. **Analyse** it with `scripts/analyse.py`, which is deterministic, uses only the
   Python standard library and sends nothing over the network.

## Before you start: privacy

Bank statements are sensitive. Follow these rules throughout:

- Work only on files the user gave you for this request. Don't go looking for other statements.
- Keep only the **last 4 digits** of any account or card number. Never repeat a full account number, card number, IFSC/routing number, customer ID or address back to the user or into any file.
- Write outputs to a local folder (default `./statement-report/`) and tell the user where they are. Don't upload them anywhere.
- Before sending a statement to any third-party service (Gemini or a hosted parsing tool), tell the user which service will receive the file and get their OK. Reading it yourself needs no upload.
- Never print, log or save an API key. Read keys only from environment variables.
- The output is spending analysis, not financial, tax or investment advice. Say so once in the report.

## Step 1: Extract transactions

Pick the first path that works:

### Path A: read the statement yourself (default, no API key)
If you can read PDFs or images directly, open the statement and write the JSON
yourself, following `references/extraction-prompt.md` and the rules in
`references/schema.md`. For a long statement, work page by page and append rows.
If the PDF is text-based and you only have a shell, `pdftotext -layout file.pdf -`
(poppler-utils) gives you text to read from.

### Path B: a hosted file-to-text tool
If your environment provides a document parsing or file-to-text tool (for
example one offered by the marketplace this skill was installed from), you may
use it to get the statement's text, then structure that text into the JSON
yourself. Tell the user the tool's provider will receive the file, and check any
per-call price is shown to them before you call it.

### Path C: Gemini (the original StatementAnalyser engine)
If the user has their own Gemini API key set as `GEMINI_API_KEY` and agrees to
send the file to Google:

```bash
python3 scripts/extract_with_gemini.py statement.pdf --out transactions.json
```

It uses Gemini 2.5 Flash with an enforced response schema. Files must be under
about 19 MB. `--dry-run` checks the file without sending it.

### Password-protected PDFs
Indian bank and card e-statements are often locked (commonly with part of the
name and date of birth). Don't guess the password and don't ask the user to tell
it to you. Ask them to open it and save an unlocked copy (Print → Save as PDF),
then use that copy.

### Several statements
Extract each into its own JSON file and pass them all to the analyser together.
Card bills paid from the bank are tagged `Card Payment` and left out of spending,
so combining a bank and a card statement doesn't double count.

## Step 2: Validate and analyse

```bash
python3 scripts/analyse.py transactions.json --check          # validate
python3 scripts/analyse.py transactions.json [more.json] --out statement-report
```

`--check` lists rows that were skipped and any balance mismatch. For a bank
statement with opening and closing balances, a gap over 1 unit means rows were
missed or misread: go back to the statement, fix the JSON and run again before
presenting anything.

The script fills in missing merchants and categories from keyword rules in
`references/categories.md`. Review its choices: if you can tell a `Transfers` or
`Other` row is really rent, groceries or a subscription, set `category` in the
JSON and rerun. Large uncategorised amounts weaken the savings advice.

Outputs:
- `statement-report/report.md`: the readable report (summary, categories, months, top merchants, recurring charges, fees, ways to save, data checks)
- `statement-report/analysis.json`: the same data for charts or follow-up questions, including the cleaned transaction list

## Step 3: Present the result

Lead with the answer, not the method. A good reply:

1. One line: total spent over the period and the biggest category.
2. The top 3–5 categories with amounts and share.
3. Recurring charges and any fees, named.
4. The top savings ideas with their estimated monthly amounts.
5. Anything you couldn't read or that didn't reconcile.
6. Where the full report is saved.

Then offer to go deeper: a specific category, month-on-month comparison, a
budget for next month, or a chart from `analysis.json`.

Answer follow-up questions ("how much on Swiggy in October?", "which
subscriptions renew monthly?") from `analysis.json` rather than re-reading the
statement.

## Files

- `scripts/analyse.py`: validation, categorisation, recurring and fee detection, insights, report
- `scripts/extract_with_gemini.py`: optional Gemini extraction (needs the user's own key)
- `references/schema.md`: the transactions JSON format and reading tips
- `references/categories.md`: category list and keyword hints
- `references/extraction-prompt.md`: the extraction instruction
- `assets/sample_transactions.json`: a made-up example to test with:
  `python3 scripts/analyse.py assets/sample_transactions.json --out /tmp/sample-report`
