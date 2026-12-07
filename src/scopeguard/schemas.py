"""Pydantic schemas for ScopeGuard v1.1 input / output.

These models describe the normalized shape of a project after the ``ingest/``
adapters have run. They are used by the validation layer, the service layer
(``service.run_analysis``), and both the CLI and the Streamlit UI.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, validator


class Sender(str, Enum):
    CLIENT = "client"
    FREELANCER = "freelancer"


class ScopeLabel(str, Enum):
    IN_SCOPE = "in_scope"
    OUT_OF_SCOPE = "out_of_scope"
    AMBIGUOUS = "ambiguous"
    NON_REQUEST = "non_request"


class ReminderStage(str, Enum):
    FRIENDLY = "friendly"
    FIRM = "firm"
    FINAL = "final"
    ESCALATE = "escalate"


# --------------------------------------------------------------------------- #
# Core input models
# --------------------------------------------------------------------------- #
class Message(BaseModel):
    date: str
    sender: Sender
    text: str

    @validator("text")
    def _non_empty(cls, v):  # noqa: N805
        if not v or not v.strip():
            raise ValueError("message text must not be empty")
        return v.strip()


class Invoice(BaseModel):
    invoice_id: str
    amount: float = Field(gt=0, description="Invoice amount must be greater than 0")
    currency: str = "USD"
    issued: str
    due: str
    paid_date: Optional[str] = None
    status: str = "open"


class Profile(BaseModel):
    client_name: str = "Client"
    freelancer_name: str = "The freelancer"
    hourly_rate: float = Field(gt=0, description="Hourly rate must be greater than 0")
    currency: str = "USD"
    rush_multiplier: float = Field(default=1.5, gt=0, le=3)
    late_fee_percent: float = Field(default=5.0, ge=0, le=100)
    tone: str = "professional"


class ProjectInput(BaseModel):
    """A fully normalized project, ready for analysis."""

    id: str = Field(default_factory=lambda: uuid4().hex[:8])
    name: str = "untitled"
    contract_text: str = ""
    messages: list[Message] = []
    timelog: list[dict[str, Any]] = []
    invoices: list[Invoice] = []
    profile: Profile
    source: Literal["upload", "paste", "form", "sample"] = "upload"


# --------------------------------------------------------------------------- #
# Validation report
# --------------------------------------------------------------------------- #
class ValidationIssue(BaseModel):
    level: Literal["error", "warning"]
    field: str
    message: str
    row: Optional[int] = None
    fix_path: Optional[str] = None


class ValidationReport(BaseModel):
    can_run: bool = True
    skipped_modules: list[str] = []
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    def add_error(self, field, message, row=None, fix_path=None):
        self.errors.append(
            ValidationIssue(
                level="error", field=field, message=message, row=row, fix_path=fix_path
            )
        )
        self.can_run = False

    def add_warning(self, field, message, row=None, fix_path=None):
        self.warnings.append(
            ValidationIssue(
                level="warning",
                field=field,
                message=message,
                row=row,
                fix_path=fix_path,
            )
        )

    @property
    def issue_count(self) -> int:
        return len(self.errors) + len(self.warnings)
