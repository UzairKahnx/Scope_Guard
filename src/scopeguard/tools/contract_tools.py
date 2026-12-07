"""Contract analysis tools (deterministic).

- extract_clauses   : finds which protections a contract contains
- score_contract_risk: turns the clause map into a 0-100 risk score
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict

from crewai.tools import BaseTool
from pydantic import BaseModel

# The eight protections ScopeGuard checks for, in priority order.
SECTION_KEYWORDS: Dict[str, list[str]] = {
    "deliverables": [
        "deliverable",
        "scope of work",
        "statement of work",
        "scope",
    ],
    "revisions": ["revision", "rounds of revision", "revision round"],
    "payment_terms": ["payment", "invoice", "net ", "deposit", "upfront"],
    "late_fee": ["late fee", "late payment", "interest", "overdue"],
    "kill_fee": ["kill fee", "termination fee", "cancellation fee"],
    "ip_transfer": [
        "intellectual property",
        "ip transfer",
        "work made for hire",
        "copyright",
    ],
    "change_order_clause": ["change order", "change-order", "variation order"],
    "termination": ["termination", "terminate", "notice period"],
}

SECTION_ORDER = list(SECTION_KEYWORDS.keys())

_NEGATION = re.compile(
    r"\b(not|no|doesn.?t|does not|lacks|missing|without|excluding|neither|nor)\b"
)


def _normalize_kwargs(*args, **kwargs) -> Dict[str, Any]:
    """CrewAI calls _run with (dict,), (kwargs), (json-string) or (string)."""
    if args and isinstance(args[0], dict):
        kwargs = dict(args[0])
    elif args and isinstance(args[0], str) and args[0].lstrip().startswith("{"):
        try:
            parsed = json.loads(args[0])
            if isinstance(parsed, dict):
                kwargs = dict(parsed)
        except (json.JSONDecodeError, ValueError):
            kwargs = {"_input": str(args[0])}
    elif args and not kwargs:
        kwargs = {"_input": str(args[0])}
    return kwargs


def _section_found(low: str, keywords: list[str]) -> tuple[bool, list[str]]:
    """True if any keyword appears outside a negation context."""
    found: list[str] = []
    for kw in keywords:
        for m in re.finditer(re.escape(kw), low):
            before = low[max(0, m.start() - 70): m.start()]
            if _NEGATION.search(before):
                continue
            found.append(kw)
            break
    return bool(found), found


def _extract_clauses(contract_text: str) -> str:
    text = contract_text or ""
    low = text.lower()
    sections: Dict[str, Any] = {}
    missing: list[str] = []
    for section, keywords in SECTION_KEYWORDS.items():
        present, found = _section_found(low, keywords)
        sections[section] = {
            "present": present,
            "keywords_found": found,
            "confidence": 0.9 if present else 0.0,
        }
        if not present:
            missing.append(section)
    return json.dumps(
        {"sections": sections, "missing": missing, "total_sections": len(SECTION_ORDER)},
        indent=2,
    )


class ExtractClausesInput(BaseModel):
    contract_text: str


class ExtractClausesTool(BaseTool):
    name: str = "extract_clauses"
    description: str = (
        "Extract which contract protections are present from contract text. "
        "Returns JSON with sections and a missing list."
    )
    args_schema: type[BaseModel] = ExtractClausesInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        text = kwargs.get("contract_text") or kwargs.get("_input") or ""
        return _extract_clauses(text)


def _score_contract_risk(clauses: Any) -> str:
    if isinstance(clauses, str):
        try:
            data = json.loads(clauses)
        except json.JSONDecodeError:
            data = {"sections": {}, "missing": list(SECTION_ORDER)}
    else:
        data = clauses
    sections = data.get("sections", {}) if isinstance(data, dict) else {}
    missing = data.get("missing", []) if isinstance(data, dict) else list(SECTION_ORDER)

    total = max(1, len(SECTION_ORDER))
    present_count = sum(1 for s in SECTION_ORDER if sections.get(s, {}).get("present"))
    score = round((present_count / total) * 100)

    if score >= 75:
        level = "strong"
    elif score >= 45:
        level = "average"
    else:
        level = "weak"

    return json.dumps(
        {
            "risk_score": score,
            "risk_level": level,
            "present_sections": [
                s for s in SECTION_ORDER if sections.get(s, {}).get("present")
            ],
            "missing_protections": missing,
            "total_sections": total,
        },
        indent=2,
    )


class ScoreContractRiskInput(BaseModel):
    clauses: str


class ScoreContractRiskTool(BaseTool):
    name: str = "score_contract_risk"
    description: str = (
        "Score contract risk 0-100 and list missing protections from a clause map."
    )
    args_schema: type[BaseModel] = ScoreContractRiskInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        # A full clause object (has "sections") may be passed directly instead of
        # under a "clauses" field.
        if "sections" in kwargs:
            clauses: Any = kwargs
        else:
            clauses = kwargs.get("clauses") or kwargs.get("_input") or "{}"
        return _score_contract_risk(clauses)
