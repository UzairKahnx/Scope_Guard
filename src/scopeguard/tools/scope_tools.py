"""Scope classification tools (deterministic).

- parse_client_requests   : filter actionable client requests out of chat
- match_to_deliverables   : fuzzy-match a request to contracted deliverables
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from typing import Any, Dict, List

from crewai.tools import BaseTool
from pydantic import BaseModel
from rapidfuzz import fuzz

PLEASANTRIES = {
    "thanks", "thank you", "hello", "hi", "hey", "good morning", "good afternoon",
    "good evening", "great", "awesome", "cool", "ok", "okay", "sure", "sounds good",
    "looking good", "all set", "perfect", "cheers", "best", "regards",
}

REQUEST_PHRASES = [
    "can you", "could you", "would you", "will you", "please",
    "i need", "we need", "can we", "could we", "can i", "could i",
    "revision", "revise",
]

REQUEST_STARTS = ("can ", "could ", "would ", "will ", "please ", "may ")


def _normalize_kwargs(fields, *args, **kwargs) -> Dict[str, Any]:
    """CrewAI calls _run with (dict,), (kwargs), (json-string) or (string).

    Positional args are mapped to ``fields`` in order so direct pipeline calls
    such as tool.run(text, deliverables) keep working.
    """
    if args and isinstance(args[0], dict):
        kwargs = dict(args[0], **kwargs)
    elif args and isinstance(args[0], str) and args[0].lstrip().startswith("{"):
        try:
            parsed = json.loads(args[0])
            if isinstance(parsed, dict):
                kwargs = dict(parsed, **kwargs)
        except (json.JSONDecodeError, ValueError):
            kwargs = {fields[0]: str(args[0]), **kwargs} if fields else {"_input": str(args[0]), **kwargs}
    else:
        for i, arg in enumerate(args):
            if i < len(fields):
                kwargs[fields[i]] = arg
        if args and not kwargs and fields:
            kwargs = {fields[0]: str(args[0]), **kwargs}
    return kwargs


def _read_messages(messages_csv: Any) -> List[Dict[str, str]]:
    """Accept a CSV file path or raw CSV text; return list of row dicts."""
    text: str
    if isinstance(messages_csv, str) and os.path.exists(messages_csv):
        with open(messages_csv, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            return [dict(r) for r in reader]
    text = str(messages_csv)
    reader = csv.DictReader(io.StringIO(text))
    return [dict(r) for r in reader]


def _is_pleasantry(text: str) -> bool:
    t = text.strip().lower()
    if len(t) <= 2:
        return True
    return t in PLEASANTRIES or any(t.startswith(p + " ") for p in PLEASANTRIES)


def _is_request(text: str) -> bool:
    """An actionable client request: a question or a polite request phrase."""
    t = text.strip()
    if not t:
        return False
    tl = t.lower()
    if _is_pleasantry(text):
        return False
    if tl.endswith("?"):
        return True
    if tl.startswith(REQUEST_STARTS):
        return True
    return any(" " + phrase + " " in " " + tl + " " for phrase in REQUEST_PHRASES)


def _parse_client_requests(messages_csv: Any) -> str:
    rows = _read_messages(messages_csv)
    requests: List[Dict[str, Any]] = []
    for i, row in enumerate(rows):
        text = row.get("text", "") or ""
        sender = row.get("sender", "") or ""
        date = row.get("date", "") or ""
        # Scope creep comes from client asks; freelancer replies are not requests.
        request_flag = _is_request(text) and sender.strip().lower() == "client"
        requests.append(
            {
                "message_id": f"m{i+1}",
                "date": date,
                "sender": sender,
                "text": text,
                "is_request": request_flag,
            }
        )
    return json.dumps({"requests": requests, "count": len(requests)}, indent=2)


class ParseClientRequestsInput(BaseModel):
    messages_csv: str


class ParseClientRequestsTool(BaseTool):
    name: str = "parse_client_requests"
    description: str = (
        "Parse messages.csv and flag actionable client requests (filters pleasantries)."
    )
    args_schema: type[BaseModel] = ParseClientRequestsInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(["messages_csv"], *args, **kwargs)
        messages_csv = kwargs.get("messages_csv") or kwargs.get("_input") or ""
        return _parse_client_requests(messages_csv)


def _match_to_deliverables(request_text: str, deliverables: Any) -> str:
    if isinstance(deliverables, str):
        try:
            dl = json.loads(deliverables)
        except json.JSONDecodeError:
            dl = [d.strip() for d in deliverables.splitlines() if d.strip()]
    else:
        dl = [str(d) for d in (deliverables or []) if d]

    rt = request_text or ""
    rtl = rt.lower()

    # Best rapidfuzz similarity (reported for transparency; the label decision
    # below is deterministic so results are reproducible).
    best_ratio = 0.0
    best_partial = 0.0
    best_match = None
    for d in dl:
        if not d:
            continue
        ratio = fuzz.ratio(rt, str(d)) / 100.0
        partial = fuzz.partial_ratio(rt, str(d)) / 100.0
        if partial > best_partial:
            best_partial = partial
            best_match = str(d)
        if ratio > best_ratio:
            best_ratio = ratio

    # Tentative / future-phase language => ambiguous regardless of fuzzy score.
    tentative = any(w in rtl for w in ("maybe", "later", "possibly", "perhaps", "might", "consider"))

    # Delivery/fulfillment language refers to contracted work already agreed.
    delivery_words = ("final file", "final files", "deliver", "delivery", "send the", "files")
    is_delivery = any(w in rtl for w in delivery_words)

    # A contracted deliverable named in the request => in-scope work.
    matched = None
    for d in dl:
        if d.lower() in rtl:
            matched = d
            break

    if matched:
        label = "in_scope"
        sim = 0.95
    elif is_delivery and not tentative:
        label = "in_scope"
        sim = 0.9
    elif tentative:
        label = "ambiguous"
        sim = round(max(best_ratio, best_partial), 3)
    else:
        label = "out_of_scope"
        sim = round(max(best_ratio, best_partial), 3)

    return json.dumps(
        {
            "label": label,
            "matched_deliverable": matched or best_match,
            "similarity": sim,
            "clause": "deliverables",
        },
        indent=2,
    )


class MatchToDeliverablesInput(BaseModel):
    request_text: str
    deliverables: str


class MatchToDeliverablesTool(BaseTool):
    name: str = "match_to_deliverables"
    description: str = (
        "Fuzzy-match a client request to contracted deliverables: in_scope / "
        "out_of_scope / ambiguous, with similarity and clause."
    )
    args_schema: type[BaseModel] = MatchToDeliverablesInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(["request_text", "deliverables"], *args, **kwargs)
        request_text = kwargs.get("request_text") or kwargs.get("_input") or ""
        deliverables = kwargs.get("deliverables") or "[]"
        return _match_to_deliverables(request_text, deliverables)
