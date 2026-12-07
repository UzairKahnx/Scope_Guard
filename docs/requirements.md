# ScopeGuard — Requirements & User Stories

## Source
Derived from `ScopeGuard_Project_Plan.md` (sections 1–4, 16–17).

## 1. Problem
Freelancers and micro-agencies lose revenue through scope creep, weak contracts,
and late or unpaid invoices. Existing tools handle contracts, invoicing, and time
tracking as separate records; ScopeGuard adds cross-document reasoning between them.

## 2. Target users
- Primary: solo freelancers and agencies of 1–10 people (designers, developers,
  writers, marketers, consultants).
- Secondary: freelance platforms and agency-management tools (as an integration).

## 3. User stories

| ID | Story | Acceptance criteria |
|---|---|---|
| US-01 | As a freelancer, I want to upload my contract, chat log, time log and invoices so ScopeGuard can review the engagement. | All five file types are accepted; a single report is produced. |
| US-02 | As a freelancer, I want to know which client requests are out of scope, with the clause cited, so I can bill them. | Out-of-scope requests are listed with contract clause, effort and price. |
| US-03 | As a freelancer, I want to know which protections my contract is missing, with a risk score, so I can fix it before trouble. | Contract risk score 0–100 plus missing-protection list. |
| US-04 | As a freelancer, I want ready-to-send change-order drafts priced deterministically, so I never under-charge extras. | Change-order price matches the deterministic calculator exactly. |
| US-05 | As a freelancer, I want staged payment reminders based on days overdue, so I get paid faster. | Reminder stage follows the friendly → firm → final ladder. |
| US-06 | As a freelancer, I want every outbound draft reviewed for tone before I send it, so I protect the relationship. | Aggressive/passive drafts are rejected and rewritten. |
| US-07 | As a reviewer, I want a supervisor to validate all worker output before the report ships. | Engagement Director logs rejections and rework in the report. |

## 4. Non-goals (explicitly out of scope)
- Legal advice (outputs are informational drafts; disclaimer in every report).
- Live Gmail/Slack/QuickBooks integration in v1 (file-based inputs only).
- Multi-party or enterprise contracts.
- Processing real client data (synthetic data only in v1).
- Automatically sending anything (messages are human-review drafts).

## 5. Measurable value
- Recover unbilled work (scope creep → paid change orders).
- Reduce days-sales-outstanding (systematic collections).
- Reduce contract risk before signing (clause-gap detection).

## 6. Success criteria (from the plan)
| Metric | Target |
|---|---|
| Scope classification macro F1 | >= 0.85 |
| Contract risk-clause detection recall | >= 0.90 |
| Change-order price correctness | 100% |
| Supervisor rejection-and-rework loop | >= 1 documented case |
| End-to-end run time (~50 messages) | <= 5 minutes |
| Final report completeness (all sections) | 100% |
