"""Validation layer for ScopeGuard v1.1.

Runs instantly and for free (no LLM). Returns structured errors/warnings with
exact row/field pointers and fix paths. All checks happen *before* any LLM cost
is incurred.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Optional

from scopeguard.ingest import TableResult
from scopeguard.schemas import (
    Message,
    Profile,
    ValidationIssue,
    ValidationReport,
)

DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S")

# Size limits
MAX_MESSAGE_ROWS = 500
MAX_CONTRACT_WARN_CHARS = 120


def _parse_date(value: str) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        pass
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(str(value), fmt).date()
        except ValueError:
            continue
    return None


def validate_project(
    contract_text: str,
    messages: list[Message],
    invoices: list[dict],
    timelog: list[dict],
    profile: Optional[Profile] = None,
) -> ValidationReport:
    """Run all validation checks and return a structured report."""
    report = ValidationReport()

    # --- Contract checks ---
    if not contract_text or not contract_text.strip():
        report.add_error(
            "contract",
            "A contract is required to run scope analysis.",
            fix_path="Upload a contract (.txt/.pdf/.docx) or paste the contract text.",
        )
    else:
        length = len(contract_text)
        if length < MAX_CONTRACT_WARN_CHARS:
            report.add_warning(
                "contract",
                f"The contract looks very short ({length} characters). "
                "Results may be unreliable.",
                fix_path="Upload the full contract or paste more of the text.",
            )

    # --- Messages checks ---
    if not messages:
        report.skipped_modules.append("scope")
        report.add_warning(
            "messages",
            "No client messages provided. Scope analysis and change orders will "
            "be skipped.",
            fix_path="Upload messages.csv or paste your chat conversation.",
        )
    else:
        if len(messages) > MAX_MESSAGE_ROWS:
            report.add_error(
                "messages",
                f"Message log has {len(messages)} rows. Please limit to "
                f"{MAX_MESSAGE_ROWS} for this demo, or select a date range.",
                fix_path="Trim the file or use the date-range selector.",
            )
        client_count = sum(1 for m in messages if m.sender.value == "client")
        if client_count == 0 and messages:
            report.add_warning(
                "messages",
                "No messages are marked as coming from the client. Scope creep "
                "cannot be detected.",
                fix_path="Mark client messages with sender=client in messages.csv.",
            )

    # --- Invoices checks ---
    if not invoices:
        report.skipped_modules.append("collections")
    else:
        for i, inv in enumerate(invoices, start=1):
            amt = inv.get("amount") if isinstance(inv, dict) else getattr(inv, "amount", None)
            try:
                amt = float(amt) if amt is not None else 0
            except (TypeError, ValueError):
                amt = 0
            if amt <= 0:
                report.add_error(
                    "invoices",
                    f"Invoice amount must be greater than 0 (row {i}).",
                    row=i,
                    fix_path="Correct the amount in invoices.csv.",
                )
            due = inv.get("due") if isinstance(inv, dict) else getattr(inv, "due", None)
            if due and not _parse_date(str(due)):
                report.add_error(
                    "invoices",
                    f"Row {i} has an unreadable date: {due}.",
                    row=i,
                    fix_path="Use ISO format (YYYY-MM-DD) for dates.",
                )

    # --- Profile defaults ---
    if profile is None:
        report.add_warning(
            "profile",
            "No profile provided. Using default rate, neutral-professional tone.",
            fix_path="Set your hourly rate and tone in the form.",
        )

    # --- Sensitive-data hint (non-blocking) ---
    if contract_text and re.search(
        r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b|SSN|social security", contract_text, re.I
    ):
        report.add_warning(
            "privacy",
            "Possible personal data detected in the contract. Remove any data you "
            "do not want sent to the AI provider.",
            fix_path="Redact personal identifiers before uploading.",
        )

    return report


def validate_table_result(
    result: TableResult, expected: str = "generic"
) -> list[ValidationIssue]:
    """Validate a loaded table's structure; return issues (missing columns etc.)."""
    issues: list[ValidationIssue] = []
    cols = set(result.detected_columns)
    required: dict[str, list[str]] = {
        "invoices": ["invoice_id", "amount", "due"],
        "timelog": ["date", "task", "hours"],
    }
    for canonical in required.get(expected, []):
        if canonical not in result.mapping:
            issues.append(
                ValidationIssue(
                    level="error",
                    field=expected,
                    message=(
                        f"{expected} table is missing a '{canonical}' column. "
                        "Download the template or map columns below."
                    ),
                    fix_path="Use the column mapper or download a template.",
                )
            )
    return issues
