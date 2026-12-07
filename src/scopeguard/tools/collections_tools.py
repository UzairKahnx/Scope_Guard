"""Collections tools (deterministic)."""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import date
from typing import Any, Dict, List

from crewai.tools import BaseTool
from pydantic import BaseModel

REMINDER_LADDER = [
    (0, 6, "friendly"),
    (7, 29, "firm"),
    (30, 10**9, "final"),
]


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


def _read_invoices(invoices_csv: Any) -> List[Dict[str, str]]:
    if isinstance(invoices_csv, str) and os.path.exists(invoices_csv):
        with open(invoices_csv, newline="", encoding="utf-8") as f:
            return [dict(r) for r in csv.DictReader(f)]
    return [dict(r) for r in csv.DictReader(io.StringIO(str(invoices_csv)))]


def _parse_date(value: str) -> date | None:
    if not value:
        return None
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return date(*[int(x) for x in value.split("-")]) if fmt == "%Y-%m-%d" else None
        except ValueError:
            continue
    # fallback: try fromisoformat
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _check_invoice_status(invoices_csv: Any, run_date: str | None = None) -> str:
    today = date.fromisoformat(run_date) if run_date else date.today()
    rows = _read_invoices(invoices_csv)
    out: List[Dict[str, Any]] = []
    for row in rows:
        due = _parse_date(row.get("due", ""))
        paid = _parse_date(row.get("paid_date", ""))
        status = (row.get("status") or "open").lower()
        days_overdue = None
        stage = None
        if due:
            if paid and paid <= due:
                status = "paid"
                days_overdue = 0
            else:
                ref = paid if paid else today
                days_overdue = (ref - due).days
                if days_overdue <= 0:
                    days_overdue = 0
                    status = "current" if status == "open" else status
                for lo, hi, s in REMINDER_LADDER:
                    if lo <= days_overdue <= hi:
                        stage = s
                        break
        out.append(
            {
                "invoice_id": row.get("invoice_id", ""),
                "amount": row.get("amount", ""),
                "issued": row.get("issued", ""),
                "due": row.get("due", ""),
                "paid_date": row.get("paid_date", ""),
                "status": status,
                "days_overdue": days_overdue,
                "reminder_stage": stage,
            }
        )
    return json.dumps({"invoices": out, "run_date": today.isoformat()}, indent=2)


class CheckInvoiceStatusInput(BaseModel):
    invoices_csv: str
    run_date: str | None = None


class CheckInvoiceStatusTool(BaseTool):
    name: str = "check_invoice_status"
    description: str = (
        "Per-invoice status with days overdue and the applicable reminder stage."
    )
    args_schema: type[BaseModel] = CheckInvoiceStatusInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        return _check_invoice_status(
            kwargs.get("invoices_csv") or kwargs.get("_input") or "",
            kwargs.get("run_date"),
        )


def _compute_overdue(due_date: str, today: str | None = None) -> str:
    d = _parse_date(due_date)
    ref = date.fromisoformat(today) if today else date.today()
    days = max(0, (ref - d).days) if d else None
    return json.dumps({"due_date": due_date, "today": ref.isoformat(), "days_overdue": days}, indent=2)


class ComputeOverdueInput(BaseModel):
    due_date: str
    today: str | None = None


class ComputeOverdueTool(BaseTool):
    name: str = "compute_overdue"
    description: str = "Days between a due date and a reference date."
    args_schema: type[BaseModel] = ComputeOverdueInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        return _compute_overdue(kwargs.get("due_date") or "", kwargs.get("today"))


def _next_reminder_stage(days_overdue: Any, prior_reminders: Any = 0) -> str:
    try:
        days = int(days_overdue)
    except (TypeError, ValueError):
        days = 0
    try:
        priors = int(prior_reminders)
    except (TypeError, ValueError):
        priors = 0
    for lo, hi, stage in REMINDER_LADDER:
        if lo <= days <= hi:
            return json.dumps(
                {
                    "days_overdue": days,
                    "prior_reminders": priors,
                    "stage": stage,
                    "escalate": priors >= 2 and days >= 30,
                },
                indent=2,
            )
    return json.dumps(
        {"days_overdue": days, "prior_reminders": priors, "stage": "friendly", "escalate": False},
        indent=2,
    )


class NextReminderStageInput(BaseModel):
    days_overdue: int
    prior_reminders: int = 0


class NextReminderStageTool(BaseTool):
    name: str = "next_reminder_stage"
    description: str = "Rule-based reminder-stage ladder (friendly -> firm -> final -> escalate)."
    args_schema: type[BaseModel] = NextReminderStageInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        return _next_reminder_stage(kwargs.get("days_overdue", 0), kwargs.get("prior_reminders", 0))
