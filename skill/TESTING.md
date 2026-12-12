# Testing StatementAnalyser on your machine

Everything in `samples/` is made up. No real account, card or person is in it,
so it's safe to send to Gemini while testing.

## What's in this kit
- `statement-analyser/`: the skill, the same files as the upload zip
- `install.sh`, `install.ps1`: copy the skill into Claude Code's skills folder
- `samples/sample-bank-statement.pdf`: two months of a bank statement (Oct to Nov 2026)
- `samples/sample-credit-card-statement.pdf`: one month of a credit card statement
- `samples/sample-credit-card-scan.jpg`: the same card statement as a slightly tilted scan

## 1. Before you start
- Python 3.8 or newer: `python3 --version` (Windows: `python --version`). No pip packages are needed.
- Claude Code installed and signed in.

## 2. Install the skill for Claude Code

macOS or Linux, from inside this folder:
```bash
bash install.sh
```
Windows PowerShell, from inside this folder:
```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```
This copies the skill to `~/.claude/skills/statement-analyser/` (Windows:
`%USERPROFILE%\.claude\skills\statement-analyser\`) and runs a quick self-check.
Add `--project` (or `-Project`) to install it only for the folder you're in.

Restart Claude Code. To confirm it's there, ask it: `What skills do you have?`
It should list **statement-analyser**.

## 3. Test the analyser on its own (30 seconds, no AI)
```bash
python3 ~/.claude/skills/statement-analyser/scripts/analyse.py \
  ~/.claude/skills/statement-analyser/assets/sample_transactions.json --out ./sa-test
```
Open `sa-test/report.md`. You should see spending of **₹85,233.70**
(₹86,132.70 before a ₹899 refund), money in of **₹2,40,000.00**, Housing as the
biggest category at ₹56,000, Netflix, Spotify and Cult.fit as subscriptions,
and ₹267.70 in fees.

## 4. Test path A: Claude reads the statement (no API key)
Open a terminal in this kit folder, start `claude`, and try these one at a time:

1. `Analyse samples/sample-bank-statement.pdf and tell me where my money went`
2. `Analyse samples/sample-credit-card-scan.jpg`
3. `Analyse both samples/sample-bank-statement.pdf and samples/sample-credit-card-statement.pdf together`
4. `Which subscriptions am I paying for, and what fees was I charged?` (follow-up)

What good looks like:
- It uses the skill without you naming it.
- Totals match: bank **₹85,233.70** spent; card **₹17,337.05** spent (₹18,236.05 before the ₹899 refund) with **₹1,319.05** in fees (markup fee, IGST, late fee, finance charges).
- The ₹18,450 card payment isn't counted as spending.
- Account and card numbers show only the last 4 digits (0000 and 9999).
- It writes `statement-report/report.md` and `analysis.json` and tells you where.
- It doesn't ask for a password or upload anything.

Category choices can differ a little from run to run, since Claude may
recategorise a row it understands better. Totals should match exactly. If a
total is off, the report's "Data checks" section usually says why.

## 5. Test path C: Gemini (your own key)
This sends the file to Google, which is fine for these made-up samples.

macOS or Linux:
```bash
export GEMINI_API_KEY="your key from Google AI Studio"
python3 ~/.claude/skills/statement-analyser/scripts/extract_with_gemini.py \
  samples/sample-credit-card-scan.jpg --out cc.json
python3 ~/.claude/skills/statement-analyser/scripts/analyse.py cc.json --out sa-gemini
```
Windows PowerShell: `$env:GEMINI_API_KEY = "your key"`, then the same two commands with `python`.

Then try it through Claude: `Use Gemini to analyse samples/sample-bank-statement.pdf`.
Claude should check with you before sending the file to Google.

This path hasn't been run against the live Gemini API yet, so it's the one most
worth watching. If it fails, the error message from Gemini is printed; send it to me.

## 6. Path B: Agensi's parsing tools
This can only be tried after upload, if you select Agensi tools when you list the
skill. The skill is written to use any file-to-text tool the agent has.

## 7. Try it in other agents (optional)
- **Claude desktop or claude.ai:** where your plan offers Skills, upload `statement-analyser.zip` from Settings.
- **Other agents** (Codex, Cursor and others): put the `statement-analyser` folder in that agent's skills folder, per its own docs. The scripts are plain Python and run anywhere.

## 8. Remove it
Delete `~/.claude/skills/statement-analyser` (Windows: `%USERPROFILE%\.claude\skills\statement-analyser`).

## What to send me after testing
Anything that looked wrong: a total that didn't match, a category that felt off,
a step Claude skipped, or wording you'd change. I'll fix the skill and rebuild
the upload zip.
