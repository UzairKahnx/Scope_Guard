"""Table loader adapter.

Loads CSV / XLSX files for invoices and timelogs with column-name auto-mapping
and a user confirmation step.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd


@dataclass
class TableResult:
    rows: list[dict]
    detected_columns: list[str]
    mapping: dict[str, str]  # canonical -> source column
    warnings: list[str]


# Canonical column -> list of acceptable aliases
ALIASES: dict[str, list[str]] = {
    "invoice_id": ["invoice_id", "invoice #", "invoice number", "id"],
    "amount": ["amount", "amount due", "total", "price"],
    "currency": ["currency", "ccy"],
    "issued": ["issued", "date issued", "invoice date"],
    "due": ["due", "due date"],
    "paid_date": ["paid_date", "paid date", "date paid"],
    "status": ["status", "payment status"],
    "task": ["task", "description", "work"],
    "hours": ["hours", "hrs", "time"],
    "date": ["date"],
}


def _normalize_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower()) if name else ""


def _detect_mapping(columns: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    norm_cols = {c: _normalize_col(c) for c in columns}
    for canonical, aliases in ALIASES.items():
        for src, norm in norm_cols.items():
            for alias in aliases:
                if norm == _normalize_col(alias):
                    mapping[canonical] = src
                    break
            if canonical in mapping:
                break
    return mapping


def load_table(
    path_or_text: str | bytes,
    expected: str = "generic",
    mapping: Optional[dict[str, str]] = None,
) -> TableResult:
    """Load a CSV or XLSX table.

    expected: "invoices" | "timelog" | "generic" - used for validation hints.
    mapping: optional user-confirmed canonical->source mapping.
    """
    warnings: list[str] = []
    if isinstance(path_or_text, (bytes, bytearray)):
        df = pd.read_csv(io.BytesIO(bytes(path_or_text)))
    elif isinstance(path_or_text, str) and path_or_text.lower().endswith(
        (".xlsx", ".xls")
    ):
        df = pd.read_excel(path_or_text)
    else:
        df = pd.read_csv(path_or_text)

    columns = [str(c) for c in df.columns]
    auto_mapping = _detect_mapping(columns)
    final_mapping = mapping or auto_mapping

    rows: list[dict] = []
    for _, row in df.iterrows():
        record: dict[str, Any] = {}
        for canonical, src in final_mapping.items():
            record[canonical] = row.get(src)
        # Preserve any unmapped columns under their source name
        for c in columns:
            if c not in final_mapping.values():
                record[c] = row.get(c)
        rows.append({k: v for k, v in record.items() if pd.notna(v)})

    return TableResult(
        rows=rows,
        detected_columns=columns,
        mapping=final_mapping,
        warnings=warnings,
    )
