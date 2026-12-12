#!/usr/bin/env python3
"""Extract statement transactions with Gemini (optional path).

Sends a PDF or image of a bank or credit card statement to the Gemini API with
an enforced JSON response schema and writes transactions JSON that
scripts/analyse.py accepts (see references/schema.md).

This is the original StatementAnalyser approach ("zero-OCR": Gemini reads the
document natively). It needs the user's OWN key in the environment:

  export GEMINI_API_KEY=...          # never pass the key on the command line
  python3 extract_with_gemini.py statement.pdf --out transactions.json

Privacy: the statement file is uploaded to Google's Gemini API. Only run this
after the user has agreed to that. Standard library only.

Options (password-protected PDFs must be unlocked first):
  --model NAME    default gemini-2.5-flash
  --dry-run       build the request and print its size, without sending
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPT_FILE = HERE.parent / "references" / "extraction-prompt.md"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_INLINE_BYTES = 19 * 1024 * 1024  # Gemini inline request limit is ~20 MB

CATEGORIES = [
    "Food & Dining", "Groceries", "Shopping", "Transport", "Travel", "Utilities",
    "Subscriptions", "Housing", "Health", "Education", "Entertainment",
    "Personal Care", "Insurance", "EMI & Loans", "Investments", "Transfers",
    "Cash", "Fees & Charges", "Income", "Card Payment", "Other",
]

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "statement": {
            "type": "OBJECT",
            "properties": {
                "type": {"type": "STRING", "enum": ["bank", "credit_card"]},
                "institution": {"type": "STRING"},
                "account_last4": {"type": "STRING"},
                "currency": {"type": "STRING"},
                "period_start": {"type": "STRING"},
                "period_end": {"type": "STRING"},
                "opening_balance": {"type": "NUMBER"},
                "closing_balance": {"type": "NUMBER"},
                "total_due": {"type": "NUMBER"},
                "minimum_due": {"type": "NUMBER"},
                "due_date": {"type": "STRING"},
            },
            "required": ["type", "currency"],
        },
        "transactions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "date": {"type": "STRING"},
                    "description": {"type": "STRING"},
                    "merchant": {"type": "STRING"},
                    "amount": {"type": "NUMBER"},
                    "direction": {"type": "STRING", "enum": ["debit", "credit"]},
                    "category": {"type": "STRING", "enum": CATEGORIES},
                    "balance": {"type": "NUMBER"},
                },
                "required": ["date", "description", "amount", "direction"],
            },
        },
    },
    "required": ["statement", "transactions"],
}


def load_prompt() -> str:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    return text.split("---", 1)[1].strip() if "---" in text else text


def build_request(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) > MAX_INLINE_BYTES:
        raise SystemExit(f"{path.name} is {len(data) / 1e6:.1f} MB; split it into smaller files (limit ~19 MB).")
    if data[:4] == b"%PDF" and b"/Encrypt" in data[:200000]:
        raise SystemExit(f"{path.name} is password-protected. Ask the user to save an unlocked copy first.")
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if data[:4] == b"%PDF":
        mime = "application/pdf"
    if not (mime == "application/pdf" or mime.startswith("image/")):
        raise SystemExit(f"{path.name}: unsupported type {mime}. Use a PDF, PNG, JPG or WEBP.")
    return {
        "contents": [{
            "role": "user",
            "parts": [
                {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode("ascii")}},
                {"text": load_prompt()},
            ],
        }],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }


def call_gemini(body: dict, model: str, key: str) -> dict:
    req = urllib.request.Request(
        API.format(model=model),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise SystemExit(f"Gemini API error {e.code}: {detail}")
    try:
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError):
        raise SystemExit(f"Unexpected Gemini response: {json.dumps(payload)[:500]}")
    return json.loads(text)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("statement", type=Path)
    ap.add_argument("--out", type=Path, default=Path("transactions.json"))
    ap.add_argument("--model", default="gemini-2.5-flash")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    body = build_request(args.statement)
    if args.dry_run:
        size = len(json.dumps(body))
        print(json.dumps({"would_send": args.statement.name, "model": args.model, "request_bytes": size}))
        return 0
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise SystemExit("GEMINI_API_KEY is not set. Ask the user to set it in their environment, "
                         "or use another extraction path in SKILL.md.")
    result = call_gemini(body, args.model, key)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"written": str(args.out), "transactions": len(result.get("transactions", []))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
