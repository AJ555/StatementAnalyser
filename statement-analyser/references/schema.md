# Transaction JSON schema

When you read a PDF or image yourself (or structure text from a hosted parsing
tool), write one JSON file per statement with this shape, then run
`finance.py import`. CSV and XLSX exports don't need this step: import them directly.
`finance.py check file.json` validates it without saving.

```json
{
  "statement": {
    "type": "bank",
    "institution": "Example Bank",
    "account_last4": "1234",
    "currency": "INR",
    "period_start": "2026-10-01",
    "period_end": "2026-10-31",
    "opening_balance": 52000.00,
    "closing_balance": 48750.50,
    "total_due": null,
    "minimum_due": null,
    "due_date": null
  },
  "transactions": [
    {
      "date": "2026-10-03",
      "description": "UPI-SWIGGY-ORDER 8812",
      "merchant": "Swiggy",
      "amount": 412.00,
      "direction": "debit",
      "category": "Food & Dining",
      "balance": 51588.00
    }
  ]
}
```

## Field rules

### `statement`
| Field | Required | Notes |
| --- | --- | --- |
| `type` | yes | `"bank"` or `"credit_card"` |
| `institution` | no | Bank or card issuer name as printed |
| `account_last4` | no | **Last 4 digits only.** Never store the full account or card number |
| `currency` | yes | ISO 4217 code (`INR`, `USD`, `EUR`, `GBP`, `AED`, `SGD` …). Infer from symbols (₹, $, €, £) or the bank's country if not printed |
| `period_start`, `period_end` | no | `YYYY-MM-DD` |
| `opening_balance`, `closing_balance` | no | Numbers, used for the reconciliation check |
| `total_due`, `minimum_due`, `due_date` | no | Credit card statements only |

### `transactions[]`
| Field | Required | Notes |
| --- | --- | --- |
| `date` | yes | `YYYY-MM-DD`. Convert `DD/MM/YY`, `03 Oct 2026` etc. Indian, UK and most other banks print day first; US banks print month first. Use the statement period to settle doubt |
| `description` | yes | The narration line as printed, joined if it wraps over several lines. Mask any long digit run (8+ digits) to its last 4, e.g. `XXXX4999` |
| `merchant` | no | Short, clean payee name (`"Swiggy"`, `"Amazon"`, `"Rent - landlord"`). Leave out if unclear; the script derives one |
| `amount` | yes | **Always positive.** Strip currency symbols and thousands separators (both `1,04,430.53` and `104,430.53` → `104430.53`) |
| `direction` | yes | `"debit"` = money out (withdrawal, purchase, fee). `"credit"` = money in (deposit, refund, salary, card payment received) |
| `category` | no | One of the categories in `categories.md`. Set it when you know better than a keyword would (e.g. a UPI payment to a named person that the narration says is rent). If missing, keyword rules assign one. The user's saved rules always win |
| `balance` | no | Running balance after the row, bank statements only. Include it whenever printed: it powers the missing-row check and de-duplication |

## Reading tips
- **Bank statements** usually have separate Withdrawal and Deposit columns: a value in Withdrawal is a `debit`, in Deposit a `credit`.
- **Credit card statements** usually have one amount column with `Cr` / `CR` / `-` marking credits (payments, refunds, cashback). Everything else is a `debit`.
- Skip header rows, page totals, "balance brought forward" rows and summary boxes; they are not transactions.
- Keep reversals and refunds as their own `credit` rows; do not net them against the original.
- If a row is unreadable, leave it out and list it under "Rows I couldn't read" in the report rather than guessing an amount.
- **Card bill payments** from a bank account: category `Card Payment`. **Moves between the user's own accounts** (sweep, "to self"): `Self Transfer`. Neither counts as spending.
- **Foreign-currency rows** on a card: use the billed amount in the statement currency, not the original foreign amount.
- **Multi-currency accounts**: write one JSON file per currency.
- A bare JSON list of transactions also imports; then pass `--type`, `--institution`, `--last4` and `--currency` on the command line.
