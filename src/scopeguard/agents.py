"""Agent specifications for ScopeGuard (CrewAI hierarchical process).

One manager (Engagement Director) + five specialized workers. Every worker has
at least two tools. The manager is *not* included in the workers list.
"""

from __future__ import annotations

from crewai import Agent
from crewai_tools import FileWriterTool

from scopeguard.tools import (
    ExtractClausesTool,
    ScoreContractRiskTool,
    ParseClientRequestsTool,
    MatchToDeliverablesTool,
    EstimateExtraEffortTool,
    CalcChangeOrderPriceTool,
    CalcLateFeeTool,
    CheckInvoiceStatusTool,
    ComputeOverdueTool,
    NextReminderStageTool,
    ToneCheckTool,
    LoadTemplateTool,
)

# Instantiate each tool once (stateless, safe to share).
extract_clauses = ExtractClausesTool()
score_contract_risk = ScoreContractRiskTool()
parse_client_requests = ParseClientRequestsTool()
match_to_deliverables = MatchToDeliverablesTool()
estimate_extra_effort = EstimateExtraEffortTool()
calc_change_order_price = CalcChangeOrderPriceTool()
calc_late_fee = CalcLateFeeTool()
check_invoice_status = CheckInvoiceStatusTool()
compute_overdue = ComputeOverdueTool()
next_reminder_stage = NextReminderStageTool()
tone_check = ToneCheckTool()
load_template = LoadTemplateTool()
file_writer = FileWriterTool()

COMMON_BACKSTORY_SUFFIX = (
    " You work for ScopeGuard, a revenue-protection service for freelancers "
    "and micro-agencies. All arithmetic and rule decisions are handled by "
    "deterministic tools; you handle reasoning over ambiguity and language."
)


def _agent(role: str, goal: str, backstory: str, tools: list, llm: str | None = None) -> Agent:
    kwargs = dict(
        role=role,
        goal=goal,
        backstory=backstory + COMMON_BACKSTORY_SUFFIX,
        tools=tools,
        allow_delegation=False,
        verbose=True,
    )
    if llm:
        kwargs["llm"] = llm
    return Agent(**kwargs)


def contract_analyst(llm: str | None = None) -> Agent:
    return _agent(
        role="Contract Analyst",
        goal=(
            "Extract every obligation and protection from the client contract, "
            "detect which protections are missing, and score contract risk so the "
            "freelancer knows where they have no leverage."
        ),
        backstory=(
            "A meticulous contract reviewer who reads freelance agreements line by "
            "line. You spot missing change-order clauses, late fees, kill fees and "
            "revision limits, and you always cite the exact section you rely on."
        ),
        tools=[extract_clauses, score_contract_risk],
        llm=llm,
    )


def scope_tracker(llm: str | None = None) -> Agent:
    return _agent(
        role="Scope Tracker",
        goal=(
            "Classify every client request in the message log as in-scope, "
            "out-of-scope or ambiguous, and cite the contract clause that covers it."
        ),
        backstory=(
            "A sharp project coordinator who compares client chats against the "
            "signed scope of work. Nothing slips past you: every extra request is "
            "matched to a deliverable and every scope-creep item carries a clause."
        ),
        tools=[parse_client_requests, match_to_deliverables],
        llm=llm,
    )


def billing_analyst(llm: str | None = None) -> Agent:
    return _agent(
        role="Billing & Pricing Analyst",
        goal=(
            "Estimate effort for out-of-scope requests and compute fair, "
            "itemized change-order prices using the deterministic calculator "
            "(never guesswork)."
        ),
        backstory=(
            "A pricing specialist who turns scope-creep findings into paid change "
            "orders. You rely on lookup tables and pure-Python arithmetic so every "
            "price is reproducible and defensible with the client."
        ),
        tools=[estimate_extra_effort, calc_change_order_price, calc_late_fee],
        llm=llm,
    )


def collections_agent(llm: str | None = None) -> Agent:
    return _agent(
        role="Collections Agent",
        goal=(
            "Track invoice status, compute days overdue, and decide the correct "
            "reminder stage (friendly, firm, final, escalate) from the rules."
        ),
        backstory=(
            "A calm collections specialist who never lets an invoice go silent. "
            "You apply the late-fee policy and reminder ladder consistently so "
            "cash flow stays predictable."
        ),
        tools=[check_invoice_status, compute_overdue, next_reminder_stage],
        llm=llm,
    )


def comms_writer(llm: str | None = None) -> Agent:
    return _agent(
        role="Client Comms Writer",
        goal=(
            "Write polite but firm, ready-to-send change-order and reminder "
            "drafts in the freelancer's preferred tone, and never let an "
            "aggressive or passive message leave the system."
        ),
        backstory=(
            "A professional copywriter who drafts client messages that protect the "
            "relationship while getting paid. You check tone before every draft and "
            "revise until it is firm, polite and on-brand."
        ),
        tools=[tone_check, load_template, file_writer],
        llm=llm,
    )


def engagement_director(llm: str | None = None) -> Agent:
    """Manager agent: delegates, reviews, enforces the review rules (6.5)."""
    return Agent(
        role="Engagement Director",
        goal=(
            "Run the full revenue-protection review: delegate T1-T6 to the right "
            "workers, enforce every supervisor review rule, reject weak work, "
            "request rework, and assemble one consolidated, supervisor-approved "
            "Revenue Protection Report."
        ),
        backstory=(
            "A senior engagement manager who oversees freelance client reviews. "
            "You never approve a scope-creep entry without a clause citation, a "
            "change-order price that doesn't match the calculator, a message that "
            "fails tone_check, a collections stage that conflicts with overdue "
            "days, or scope findings that contradict the contract. Every rejection "
            "is logged and reworked before the report ships."
        ),
        tools=[],  # manager delegates through the hierarchical process
        allow_delegation=True,
        verbose=True,
        llm=llm,
    )
