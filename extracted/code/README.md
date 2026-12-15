# UC1: Invoice Exception Desk — Agent System

## Overview

This system checks supplier invoices against purchase orders, goods receipts,
and the company's AP policy, then decides whether to **pay**, **hold**, or
**escalate** each invoice.

Built for the AZ4C AI Agent Developer Assignment — Use Case 1 (Invoice Exception Desk).

## Agent Architecture

```
Orchestrator → Data Reader → Policy Checker → Fraud Checker → Decider → Save Result
```

- **Orchestrator**: Coordinates the flow, decides which specialists to call
- **Data Reader**: Loads invoice, PO, GRN, vendor, items, payments, documents via tools
- **Policy Checker**: Runs deterministic AP policy rules (quantity, price, GST, etc.)
- **Fraud Checker**: Runs fraud-related checks (duplicate, blocked vendor, bank change)
- **Decider**: Combines all results into final decision
- **Save Result**: Writes decision to mock_system/

## Tech Stack

- **Language**: Python 3.12
- **Framework**: LangGraph (agent workflow)
- **LLM Provider**: Groq (configured in `.env`)
- **Database**: SQLite (`data/ap.sqlite`)
- **Documents**: Markdown files in `docs/`

## Setup

```powershell
# From the code/ folder

# 1. Copy env template and add your Groq API key
copy .env.example .env
# Edit .env and add: GROQ_API_KEY=your_key_here

# 2. Set DATA_DIR to point to the extracted data pack
$env:DATA_DIR = "../extracted"

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run one case
python -m app run --case ../samples/UC1-S01.json --out out/UC1-S01.json

# 5. Run all samples and get your score
python -m app eval --cases ../samples
```

## Commands

| Command | Description |
|---------|-------------|
| `python -m app run --case <file> --out <file>` | Run one case end to end |
| `python -m app eval --cases <folder>` | Run all cases in a folder, print score |
| `python -m app run ... --auto-approve` | Skip approval step (Parts B/C) |
| `python -m app approve <run_id> --action approve\|reject\|change` | Resume paused run (Parts B/C) |

## Output Format

Each result is written as JSON matching `schema/result.schema.json`:

```json
{
  "case_id": "UC1-S01",
  "decision": "pay",
  "reason_code": ["CLEAN_MATCH"],
  "amount": 23242.21,
  "citations": ["PO-7855", "GRN-5801", "INV-21834-L1", "INV-21834-L2"],
  "needs_human": false,
  "trace_id": "run-2026-09-26-xxxxxx"
}
```

## AP Policy Rules Implemented

| Rule | Reason Code | Decision |
|------|-------------|----------|
| Three-way match | — | — |
| Quantity > received | QTY_SHORT | Hold |
| Price outside ±2% | PRICE_VARIANCE | Hold |
| GST rate/total mismatch | GST_MISMATCH | Hold |
| Duplicate invoice | DUPLICATE | Escalate |
| Blocked vendor | VENDOR_BLOCKED | Escalate |
| Bank changed <30 days + amount > ₹5L | BANK_CHANGE_RISK | Escalate |
| Missing GRN | MISSING_GRN | Hold |
| Unknown PO | UNKNOWN_PO | Escalate |

## Files You Can Modify

Only change files inside `code/`:
- `app/` — your agent code
- `tests/` — your test cases and expected answers
- `.env` — your API keys (never commit)
- `README.md` — this file
- `AI_USAGE.md` — how you used AI tools

Everything outside `code/` is read-only.
