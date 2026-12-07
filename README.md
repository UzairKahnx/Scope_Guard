# ScopeGuard

**A hierarchical multi-agent revenue protection system for freelancers and micro-agencies.**

Built with [CrewAI](https://crewai.com) (`Process.hierarchical`). ScopeGuard continuously compares what a client **agreed to** (the contract) with what a client **is asking for** (emails/chat) and what has been **delivered and billed** (time logs and invoices), then produces a supervisor-approved **Revenue Protection Report**: scope-creep alerts, priced change orders, contract fixes, and payment reminders.

## What it does

| Problem | How ScopeGuard helps |
|---|---|
| Scope creep | Classifies every client request as in-scope / out-of-scope / ambiguous, citing the contract clause |
| Weak contracts | Detects missing protections (change-order clause, late fee, kill fee, revision limits) and scores risk |
| Late payments | Stages collections reminders (friendly → firm → final) based on days overdue |
| Under-priced extras | Deterministic effort + pricing calculator (no LLM guessing) |

Every worker agent uses at least two tools; an **Engagement Director** (manager) reviews and can reject/rework output before a single consolidated report is emitted.

## Repository structure

```
scopeguard/
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── data/
│   ├── projects/project_01..05/   # synthetic contract, messages, timelog, invoices, profile
│   └── ground_truth/ground_truth.csv
├── templates/                      # change order + reminder drafts
├── src/scopeguard/                 # package
│   ├── agents.py                   # 6 agents (director + 5 workers)
│   ├── tasks.py                    # T1..T6 with context links
│   ├── crew.py                     # Process.hierarchical assembly
│   ├── main.py                     # CLI: deterministic & CrewAI runs
│   └── tools/
│       ├── contract_tools.py       # extract_clauses, score_contract_risk
│       ├── scope_tools.py          # parse_client_requests, match_to_deliverables
│       ├── billing_tools.py        # estimate_extra_effort, calc_change_order_price, calc_late_fee
│       ├── collections_tools.py    # check_invoice_status, compute_overdue, next_reminder_stage
│       └── comms_tools.py          # tone_check, load_template
├── tests/                          # unit + end-to-end (pytest)
├── evaluation/                     # run_eval.py + results/
├── docs/                           # requirements, architecture, competitor scan, evaluation plan
└── outputs/                        # generated revenue_protection_report.md samples
```

## Quick start

```bash
# 1. Clone and enter
git clone https://github.com/UzairKahnx/Scope_Guard.git
cd Scope_Guard

# 2. Install
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux
pip install -e ".[dev]"

# 3. Configure (optional for the offline demo)
copy .env.example .env        # Windows
# cp .env.example .env        # macOS/Linux
# add your OPENAI_API_KEY if you want the live CrewAI agent run

# 4. Run the offline demo (no API key required)
python -m scopeguard.main --project data/projects/project_01 --mode deterministic

# 5. View the report
type outputs/revenue_protection_report.md   # Windows
# cat outputs/revenue_protection_report.md  # macOS/Linux

# 6. Run the test suite
pytest
```

## Modes

- `deterministic` (default): runs all tools directly and assembles the report. Works with **no API key** — ideal for demos, CI, and offline use.
- `crew`: assembles the real CrewAI hierarchical crew (manager + 5 workers) and runs it through an LLM. Requires `OPENAI_API_KEY` (or another provider key) in `.env`.

## Project plan

This repository implements the end-to-end plan in `docs/` (Phase 0 → Phase 5) based on `ScopeGuard_Project_Plan.md`. See `docs/architecture.md`, `docs/evaluation_plan.md`, and `docs/competitor_scan.md`.

## Disclaimer

Every report states: *"This document is an automated analysis and is not legal advice."* Messages are drafts for human review; ScopeGuard never sends anything automatically. Uses synthetic data only in v1.
