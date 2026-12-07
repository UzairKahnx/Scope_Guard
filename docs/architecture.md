# ScopeGuard — Architecture

## 1. Orchestration
CrewAI `Process.hierarchical`.

```
                    +-----------------------------+
                    |   Engagement Director       |
                    |   (Manager Agent)           |
                    |  delegate / review / merge  |
                    +--------------+--------------+
                                   |
  +-------------+--------------+   |
  | Contract   | Scope        |   |
  | Analyst    | Tracker      |   |
  | Billing &  | Collections  |   |
  | Pricing    | Agent        |   |
  | Client Comms| Writer      |   |
```

- Manager agent (`Engagement Director`) is **not** in the workers list.
- Workers have `allow_delegation=False`.
- Tasks are declared without a fixed agent; the manager assigns them.
- Task `context` links express dependencies: T1 → T2 → T3; T1 → T4 → T5; T1..T5 → T6.

## 2. Agents and tools (each worker has ≥ 2 tools)

| Agent | Tools |
|---|---|
| Contract Analyst | `extract_clauses`, `score_contract_risk` |
| Scope Tracker | `parse_client_requests`, `match_to_deliverables` |
| Billing & Pricing Analyst | `estimate_extra_effort`, `calc_change_order_price`, `calc_late_fee` |
| Collections Agent | `check_invoice_status`, `compute_overdue`, `next_reminder_stage` |
| Client Comms Writer | `tone_check`, `load_template`, `FileWriterTool` |
| Engagement Director (manager) | delegation via hierarchical process |

## 3. Tools
All arithmetic and rule decisions live in deterministic Python tools (testable, no LLM math).
Agents handle language, ambiguity, and coordination. See `src/scopeguard/tools/`.

## 4. Supervisor review rules (6.5)
The Engagement Director rejects and returns work when:
1. A scope-creep entry has no clause citation.
2. A change-order price does not match the calculator output exactly.
3. A drafted message scores aggressive/passive on `tone_check`.
4. The collections stage conflicts with the overdue days computed.
5. Contract risk findings and scope labels contradict each other.

Every rejection is logged in "Supervisor Review Notes".

## 5. Deterministic (offline) mode
`src/scopeguard/main.py` runs the same T1–T6 pipeline directly, without an LLM, so the
system is demoable and testable with no API key. The CrewAI path (`--mode crew`) requires
an LLM key and falls back to deterministic if unavailable.

## 6. Data
Synthetic, realistic projects under `data/projects/project_01..05/` plus
`data/ground_truth/ground_truth.csv`. No real client data in v1.
