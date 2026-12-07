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
├── requirements.txt          # for deployment (Streamlit Cloud / pip)
├── .env.example
├── .gitignore
├── app.py                    # Streamlit UI v1.1 (landing / input / review / analysis / report)
├── .streamlit/
│   ├── config.toml           # theme
│   └── styles.css            # design system
├── data/
│   ├── projects/project_01..05/   # synthetic contract, messages, timelog, invoices, profile
│   ├── ground_truth/ground_truth.csv
│   └── user_runs/            # git-ignored: private user runs
├── templates/                # change order + reminder + CSV input templates
├── src/scopeguard/           # package
│   ├── __init__.py
│   ├── agents.py             # 6 agents (director + 5 workers)
│   ├── tasks.py              # T1..T6 with context links
│   ├── crew.py               # Process.hierarchical assembly
│   ├── main.py               # CLI: run / validate / eval / smoke
│   ├── service.py            # run_analysis() with progress callbacks
│   ├── schemas.py            # Pydantic input / validation models
│   ├── validation.py         # free pre-LLM validation layer
│   └── tools/
│       ├── contract_tools.py       # extract_clauses, score_contract_risk
│       ├── scope_tools.py          # parse_client_requests, match_to_deliverables
│       ├── billing_tools.py        # estimate_extra_effort, calc_change_order_price, calc_late_fee
│       ├── collections_tools.py    # check_invoice_status, compute_overdue, next_reminder_stage
│       └── comms_tools.py          # tone_check, load_template
├── ingest/ (src/scopeguard/ingest/)
│   ├── contract_loader.py    # .txt / .pdf / .docx + scanned-PDF warning
│   ├── chat_parser.py        # CSV / WhatsApp / plain pasted conversation
│   └── table_loader.py       # CSV / XLSX with column auto-mapping
├── tests/                    # unit + end-to-end + validation + robustness (pytest)
├── evaluation/               # run_eval.py + results/
├── docs/                     # requirements, architecture, competitor scan, evaluation plan
└── outputs/                  # generated revenue_protection_report.md samples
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
pip install -r requirements.txt

# 3. Run the Streamlit UI (no API key required — deterministic mode)
streamlit run app.py
```

## CLI

```bash
# Deterministic run (no API key)
python -m scopeguard.main run --project data/projects/project_01

# Validation only (free, no LLM)
python -m scopeguard.main validate --project ./my_project/

# Evaluate against ground truth
python -m scopeguard.main eval --project project_01 --truth data/ground_truth/ground_truth.csv

# Smoke test
python -m scopeguard.main smoke
```

## Modes

- `deterministic` (default): runs all tools directly and assembles the report. Works with **no API key** — ideal for demos, CI, and offline use.
- `crew`: assembles the real CrewAI hierarchical crew (manager + 5 workers) and runs it through an LLM. Requires `OPENAI_API_KEY` (or another provider key) in `.env`.

## Project plan

This repository implements the end-to-end plan in `docs/` (Phase 0 → Phase 5) based on `ScopeGuard_Project_Plan.md`, plus the v1.1 input/UI/UX upgrade in `ScopeGuard_Input_and_UIUX_Plan.md` (`ingest/`, `validation.py`, `service.py`, Streamlit UI).

See `docs/architecture.md`, `docs/evaluation_plan.md`, and `docs/competitor_scan.md`.

## Disclaimer

Every report states: *"This document is an automated analysis and is not legal advice."* Messages are drafts for human review; ScopeGuard never sends anything automatically. Uses synthetic data only in v1; v1.1 supports user-supplied data processed in-memory.
