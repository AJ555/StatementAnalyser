# StatementAnalyser

**A personal finance analyst for your AI agent.** Give it your bank and credit card
statements (PDF, scanned photo, CSV or Excel export) and it builds a private ledger on
your machine. It tells you where your money goes, finds the subscriptions, fees and
double charges you missed, keeps you on budget and towards your goals, and answers
any money question with exact figures.

An [Agent Skill](https://agentskills.io) for Claude Code, Claude, and other agents that support skills.
It's pure Python standard library: no API keys, no cloud, no data leaves your computer.

> "How much did I spend on Swiggy in October?" · "Compare this month with last month" ·
> "Which subscriptions am I paying for?" · "Am I on budget?" · "Can I afford a ₹2.5 lakh trip by April?"

## What you get

| | |
| --- | --- |
| **Any statement** | PDFs and scans are read by the agent; CSV/XLSX exports import directly, with auto-detected columns (separate withdrawal/deposit columns, a signed amount, or a Dr/Cr marker, with bank preamble lines skipped) |
| **A ledger that remembers** | Statements accumulate month after month in `./finance-ledger/`. Overlaps and re-imports are de-duplicated |
| **Exact answers** | A query engine (`ask`) totals, filters, compares and trends. The agent never guesses sums |
| **Spending breakdown** | 22 categories, India-first plus US/UK/EU/UAE/SG merchants. Refunds netted out; card bills and self-transfers never double counted |
| **Recurring payments** | Weekly to yearly cadence, next charge date, price rises, the same subscription on two cards |
| **Leaks** | Card interest, late fees, forex markup, minimum-balance penalties, duplicate charges, unusual payments |
| **Budgets and forecast** | Monthly budgets per category with month-end projection |
| **Goals** | Savings goals funded from your real monthly surplus, earliest deadline first |
| **Debt view** | Card dues, minimum-due trap, interest paid, EMI-to-income ratio |
| **Financial health** | Savings rate, emergency-fund months, fee share, discretionary share |
| **Tax checklist (India)** | Possible 80C, 80D, 80CCD(1B), 24(b), HRA/80GG, 80E, 80G, 80TTA items for the financial year |
| **Live dashboard** | An interactive page (`finance-ledger/dashboard.html`) the agent keeps in step with the chat: it pins each answer with the rows behind it, refreshes after every import or fix, and lets you filter, drill in and copy "Ask Claude" prompts back into the chat |
| **Your money as a story** | `report.html` opens with a plain-language headline, a daily spending calendar you can tap, "worth fixing" cards, and what-if sliders that show how much a change saves and how much sooner your goal is funded. Works offline, on a phone too, in light or dark |
| **Reports** | Markdown, the interactive HTML story, JSON, CSV for Excel or Sheets |
| **Learns from you** | Tell it "payments to Ramesh are rent" once; it saves a rule for every future statement |

## Install

**Claude Code (plugin marketplace):**
```
/plugin marketplace add AJ555/StatementAnalyser
/plugin install statement-analyser@aj555-skills
```

**Any agent that supports skills (Claude Code, Codex, Cursor, Gemini CLI and others):**
```bash
npx skills add AJ555/StatementAnalyser        # add -g to install for all your projects
```

**Manual:** clone this repo and run `bash install.sh` (macOS/Linux) or
`powershell -ExecutionPolicy Bypass -File install.ps1` (Windows), then restart Claude Code.
Or copy the `skills/statement-analyser/` folder into your agent's skills folder.

**Upload (claude.ai, Agensi and other skill stores):** run `python3 build.py` and upload
`dist/statement-analyser.zip`. It holds one folder, `statement-analyser/`, with `SKILL.md` inside.

Requires Python 3.8 or newer.

## Use

Just talk to your agent: *"Here's my HDFC statement, where's my money going?"* It
reads the file, imports it, writes `statement-report/report.html` and the live
dashboard `finance-ledger/dashboard.html`, and answers follow-ups. Each answer is
pinned to the dashboard with the transactions behind it; reload the page to see it.

The script also works on its own:
```bash
python3 skills/statement-analyser/scripts/finance.py import statement.csv --institution "HDFC Bank" --last4 1234
python3 skills/statement-analyser/scripts/finance.py report
python3 skills/statement-analyser/scripts/finance.py ask total --category food --month 2026-11
python3 skills/statement-analyser/scripts/finance.py view --merchant @food-delivery --month 2026-11 --title "Food delivery in November"
```
See [`skills/statement-analyser/references/commands.md`](skills/statement-analyser/references/commands.md) for every command.

## Privacy
- Runs locally and offline. Nothing is uploaded unless you approve a hosted parser for an unreadable PDF.
- Only the last 4 digits of account and card numbers are kept; long digit runs in narrations are masked.
- The ledger folder ships with its own `.gitignore`, and files are owner-readable only.
- It never asks for PDF passwords or bank logins.

This is spending analysis, not financial, tax or investment advice.

## Repository layout
```
skills/statement-analyser/  the skill (this is what gets installed, zipped and uploaded)
  SKILL.md                  instructions the agent follows
  scripts/                  finance.py CLI and its modules
  references/               commands, question recipes, JSON schema, categories, extraction prompt
  assets/                   made-up sample statements (JSON, CSV)
.claude-plugin/             Claude Code marketplace manifest (installs only skills/)
tests/                      unit tests (python3 -m unittest discover -s tests)
test-kit/                   sample PDFs and a manual test guide (TESTING.md)
build.py                    builds dist/statement-analyser.zip
install.sh / .ps1           installs the skill for Claude Code
```

## Licence
MIT. Author: Ajayveer Singh Pasricha.
