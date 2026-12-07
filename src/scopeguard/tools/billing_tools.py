"""Billing & pricing tools (deterministic - no LLM math)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict

from crewai.tools import BaseTool
from pydantic import BaseModel

# Effort lookup table by request type keyword -> (low_hours, high_hours)
EFFORT_TABLE: Dict[str, tuple[int, int]] = {
    "new page": (4, 6),
    "page": (3, 5),
    "section": (2, 4),
    "feature": (4, 8),
    "integration": (6, 12),
    "integration api": (6, 12),
    "crm": (6, 12),
    "logo": (3, 6),
    "brand": (3, 6),
    "revision": (2, 4),
    "email": (1, 2),
    "email sequence": (2, 4),
    "post": (1, 2),
    "post": (1, 2),
    "story": (0.5, 1),
    "report": (2, 3),
    "strategy": (3, 5),
    "copy": (2, 4),
    "default": (2, 4),
}


def _normalize_kwargs(*args, **kwargs) -> Dict[str, Any]:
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


def _estimate_effort(request_text: str) -> str:
    t = (request_text or "").lower()
    hours_low, hours_high = EFFORT_TABLE["default"]
    matched = "default"
    for key, (low, high) in EFFORT_TABLE.items():
        if key != "default" and key in t:
            hours_low, hours_high = low, high
            matched = key
            break
    est = (hours_low + hours_high) / 2
    return json.dumps(
        {
            "request_type": matched,
            "estimated_hours_low": hours_low,
            "estimated_hours_high": hours_high,
            "estimated_hours": round(est, 1),
        },
        indent=2,
    )


class EstimateExtraEffortInput(BaseModel):
    request_text: str


class EstimateExtraEffortTool(BaseTool):
    name: str = "estimate_extra_effort"
    description: str = "Estimate effort (hours, low/high/average) for an extra request."
    args_schema: type[BaseModel] = EstimateExtraEffortInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        text = kwargs.get("request_text") or kwargs.get("_input") or ""
        return _estimate_effort(text)


def _calc_change_order_price(hours: Any, rate: Any, rush: Any = False) -> str:
    try:
        h = float(hours)
    except (TypeError, ValueError):
        h = 0.0
    try:
        r = float(rate)
    except (TypeError, ValueError):
        r = 0.0
    rush_flag = str(rush).strip().lower() in ("1", "true", "yes", "y", "1.0")

    subtotal = h * r
    rush_amount = subtotal * 0.5 if rush_flag else 0.0  # 50% rush premium
    total = subtotal + rush_amount

    return json.dumps(
        {
            "hours": h,
            "hourly_rate": r,
            "rush": rush_flag,
            "subtotal": round(subtotal, 2),
            "rush_premium": round(rush_amount, 2),
            "total_price": round(total, 2),
        },
        indent=2,
    )


class CalcChangeOrderPriceInput(BaseModel):
    hours: float
    rate: float
    rush: bool = False


class CalcChangeOrderPriceTool(BaseTool):
    name: str = "calc_change_order_price"
    description: str = (
        "Itemized change-order price from hours, hourly rate and rush flag. "
        "Pure Python - no LLM math."
    )
    args_schema: type[BaseModel] = CalcChangeOrderPriceInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        return _calc_change_order_price(
            kwargs.get("hours", 0),
            kwargs.get("rate", 0),
            kwargs.get("rush", False),
        )


def _calc_late_fee(amount: Any, days_overdue: Any, policy: Any = None) -> str:
    try:
        amt = float(amount)
    except (TypeError, ValueError):
        amt = 0.0
    try:
        days = float(days_overdue)
    except (TypeError, ValueError):
        days = 0.0

    pct = 5.0
    grace = 0
    if isinstance(policy, dict):
        pct = float(policy.get("late_fee_percent", 5.0))
        grace = int(policy.get("grace_days", 0))
    elif isinstance(policy, str):
        try:
            p = json.loads(policy)
            pct = float(p.get("late_fee_percent", 5.0))
            grace = int(p.get("grace_days", 0))
        except Exception:
            pass

    billable_days = max(0, days - grace)
    fee = round(amt * (pct / 100.0) * (billable_days / 30.0), 2)

    return json.dumps(
        {
            "amount": amt,
            "days_overdue": days,
            "grace_days": grace,
            "late_fee_percent": pct,
            "billable_days": billable_days,
            "late_fee": fee,
        },
        indent=2,
    )


class CalcLateFeeInput(BaseModel):
    amount: float
    days_overdue: float
    policy: str = "{}"


class CalcLateFeeTool(BaseTool):
    name: str = "calc_late_fee"
    description: str = "Compute a late fee from amount, days overdue and policy."
    args_schema: type[BaseModel] = CalcLateFeeInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        return _calc_late_fee(
            kwargs.get("amount", 0),
            kwargs.get("days_overdue", 0),
            kwargs.get("policy", "{}"),
        )
