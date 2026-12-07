"""Crew assembly: Process.hierarchical with the Engagement Director as manager."""

from __future__ import annotations

from crewai import Crew, Process

from scopeguard.agents import (
    engagement_director,
    contract_analyst,
    scope_tracker,
    billing_analyst,
    collections_agent,
    comms_writer,
)
from scopeguard.tasks import (
    t1_contract_analysis,
    t2_scope_classification,
    t3_effort_and_pricing,
    t4_collections_analysis,
    t5_message_drafting,
    t6_final_report,
)


def build_crew(llm: str | None = None, verbose: bool = True) -> Crew:
    """Build the hierarchical crew.

    The Engagement Director is the manager_agent and is intentionally NOT in the
    agents list (CrewAI rule for hierarchical processes). Workers cannot delegate.
    """
    manager = engagement_director(llm=llm)
    workers = [
        contract_analyst(llm=llm),
        scope_tracker(llm=llm),
        billing_analyst(llm=llm),
        collections_agent(llm=llm),
        comms_writer(llm=llm),
    ]
    tasks = [
        t1_contract_analysis(),
        t2_scope_classification(),
        t3_effort_and_pricing(),
        t4_collections_analysis(),
        t5_message_drafting(),
        t6_final_report(),
    ]
    return Crew(
        agents=workers,
        tasks=tasks,
        process=Process.hierarchical,
        manager_agent=manager,
        verbose=verbose,
    )
