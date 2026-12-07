"""Task specifications T1-T6 for ScopeGuard.

Tasks are declared without a fixed agent so the Engagement Director (manager)
decides assignment under Process.hierarchical. `context` links express the
dependencies from section 6.6 of the project plan.
"""

from __future__ import annotations

from crewai import Task


def t1_contract_analysis() -> Task:
    return Task(
        description=(
            "Read the project contract and extract every section/protection "
            "(deliverables, revisions, payment terms, late fee, kill fee, IP "
            "transfer, change-order clause, termination). Then score contract "
            "risk (0-100) and list the missing protections. "
            "Contract text: {contract_text}"
        ),
        expected_output=(
            "A JSON object with 'sections' (each protection present/absent with "
            "keywords found), 'missing' protections list, 'risk_score' (0-100), "
            "'risk_level' and 'present_sections'."
        ),
    )


def t2_scope_classification() -> Task:
    return Task(
        description=(
            "Parse messages.csv to flag actionable client requests (filtering "
            "pleasantries). For every request, match it to the contracted "
            "deliverables using fuzzy matching and classify it as in-scope, "
            "out-of-scope or ambiguous, citing the clause. "
            "Messages CSV: {messages_csv}. Deliverables (from contract): "
            "{deliverables}"
        ),
        expected_output=(
            "A list of request records, each with date, sender, text, is_request, "
            "label (in_scope/out_of_scope/ambiguous), matched_deliverable, "
            "similarity and clause. Out-of-scope items are the scope-creep log."
        ),
        context=[t1_contract_analysis()],
    )


def t3_effort_and_pricing() -> Task:
    return Task(
        description=(
            "For every out-of-scope request from T2, estimate effort (hours, "
            "low/high/average) using the lookup table, then compute a deterministic "
            "itemized change-order price (hours x hourly rate, plus rush premium "
            "if flagged). Profile: {profile}. Sum the change-order total."
        ),
        expected_output=(
            "A list of priced change-order line items with effort estimate, "
            "hourly rate, rush flag, subtotal, rush premium and total price, plus "
            "the combined change-order total."
        ),
        context=[t2_scope_classification()],
    )


def t4_collections_analysis() -> Task:
    return Task(
        description=(
            "Read invoices.csv and, using run date {run_date}, compute per-invoice "
            "status, days overdue and the correct reminder stage (friendly / firm / "
            "final / escalate) per the rule ladder. Flag every overdue invoice for "
            "the collections plan."
        ),
        expected_output=(
            "A list of invoices with amount, due date, paid date, status, days "
            "overdue and reminder_stage, plus a list of overdue invoices needing "
            "reminders."
        ),
    )


def t5_message_drafting() -> Task:
    return Task(
        description=(
            "Draft ready-to-send messages: one change-order draft per out-of-scope "
            "request (using T3 pricing and cited clause) and one reminder draft per "
            "overdue invoice (using T4 stage). Load templates from /templates, fill "
            "placeholders, run tone_check on every draft, and rewrite any draft that "
            "scores aggressive or passive until it passes. Tone preference: {tone}."
        ),
        expected_output=(
            "A set of message drafts (change orders + reminders), each with channel, "
            "recipient, subject, body, tone_check result (score/flags/passes) and a "
            "note if it required a rewrite."
        ),
        context=[t3_effort_and_pricing(), t4_collections_analysis()],
    )


def t6_final_report() -> Task:
    return Task(
        description=(
            "Assemble one consolidated Revenue Protection Report (Markdown) with: "
            "(1) executive summary with money at risk vs recoverable, "
            "(2) contract risk review and recommended clause fixes, "
            "(3) scope-creep log with clause citations and prices, "
            "(4) ready-to-send change-order drafts, "
            "(5) collections plan with reminder drafts by stage, "
            "(6) supervisor review notes (every rejection and rework, and why). "
            "Close with the mandatory disclaimer: this is not legal advice and "
            "messages are human-review drafts only."
        ),
        expected_output=(
            "A complete revenue_protection_report.md containing all six required "
            "sections plus the supervisor review notes and disclaimer."
        ),
        context=[t1_contract_analysis(), t2_scope_classification(),
                 t3_effort_and_pricing(), t4_collections_analysis(),
                 t5_message_drafting()],
    )
