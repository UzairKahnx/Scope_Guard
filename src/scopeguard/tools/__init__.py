"""ScopeGuard tools package.

Every custom tool is a CrewAI ``BaseTool`` so it can be handed to agents, but
each also exposes a plain deterministic function so the system can run fully
offline (no LLM / no API key) for demos, tests, and CI.
"""

from .contract_tools import ExtractClausesTool, ScoreContractRiskTool
from .scope_tools import ParseClientRequestsTool, MatchToDeliverablesTool
from .billing_tools import (
    EstimateExtraEffortTool,
    CalcChangeOrderPriceTool,
    CalcLateFeeTool,
)
from .collections_tools import (
    CheckInvoiceStatusTool,
    ComputeOverdueTool,
    NextReminderStageTool,
)
from .comms_tools import ToneCheckTool, LoadTemplateTool

__all__ = [
    "ExtractClausesTool",
    "ScoreContractRiskTool",
    "ParseClientRequestsTool",
    "MatchToDeliverablesTool",
    "EstimateExtraEffortTool",
    "CalcChangeOrderPriceTool",
    "CalcLateFeeTool",
    "CheckInvoiceStatusTool",
    "ComputeOverdueTool",
    "NextReminderStageTool",
    "ToneCheckTool",
    "LoadTemplateTool",
]
