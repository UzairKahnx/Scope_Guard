"""Chat / message parser adapter.

Handles:
  * messages.csv  (date, sender, text)
  * WhatsApp exports: "[date, time] Name: message"
  * Plain pasted conversation lines
  * Basic email thread splitting (lines starting with "From:" / "On ...")
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from typing import Optional

from scopeguard.schemas import Message, Sender


_WHATSAPP_RE = re.compile(
    r"^\[(?P<date>[^\],]+),\s*(?P<time>[^\]]+)\]\s*(?P<name>[^:]+):\s*(?P<text>.*)$"
)

_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


@dataclass
class ChatResult:
    messages: list[Message]
    warnings: list[str]


def _guess_sender(name: str, freelancer_name: Optional[str] = None) -> Sender:
    n = (name or "").strip().lower()
    if n in ("client", "customer", "buyer"):
        return Sender.CLIENT
    if n in ("freelancer", "me", "myself", "vendor"):
        return Sender.FREELANCER
    if freelancer_name and n == freelancer_name.strip().lower():
        return Sender.FREELANCER
    # Default: treat first-party-ish names as client if unknown? Safer: client.
    return Sender.CLIENT


def _parse_whatsapp_line(line: str, freelancer_name: Optional[str] = None) -> Optional[Message]:
    m = _WHATSAPP_RE.match(line.strip())
    if not m:
        return None
    date_part = m.group("date").strip()
    # Normalize date to ISO if it looks like MM/DD/YYYY or DD/MM/YYYY
    text = m.group("text").strip()
    sender = _guess_sender(m.group("name"), freelancer_name)
    return Message(date=date_part, sender=sender, text=text)


def _parse_csv(text: str, freelancer_name: Optional[str] = None) -> ChatResult:
    warnings: list[str] = []
    messages: list[Message] = []
    reader = csv.DictReader(io.StringIO(text))
    required = {"date", "sender", "text"}
    missing = required - set(reader.fieldnames or [])
    if missing:
        warnings.append(
            f"messages.csv is missing columns: {', '.join(sorted(missing))}. "
            "Download the template or map columns below."
        )
        return ChatResult(messages=[], warnings=warnings)

    for i, row in enumerate(reader, start=2):
        date_val = (row.get("date") or "").strip()
        sender_val = (row.get("sender") or "").strip().lower()
        text_val = (row.get("text") or "").strip()
        if not text_val:
            continue
        try:
            sender = Sender(sender_val)
        except ValueError:
            sender = _guess_sender(sender_val, freelancer_name)
        messages.append(Message(date=date_val, sender=sender, text=text_val))
    return ChatResult(messages=messages, warnings=warnings)


def _parse_plain(text: str, freelancer_name: Optional[str] = None) -> ChatResult:
    """Parse a plain pasted conversation: each non-empty line is a message."""
    messages: list[Message] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Basic email-thread split: lines beginning with "From:" indicate a new sender.
        if line.lower().startswith("from:"):
            name = line[5:].strip().split("<")[0].strip()
            sender = _guess_sender(name, freelancer_name)
            continue
        # Try "Name: message" colon pattern
        if ":" in line and len(line.split(":", 1)[0]) < 40:
            name, rest = line.split(":", 1)
            sender = _guess_sender(name.strip(), freelancer_name)
            messages.append(Message(date="", sender=sender, text=rest.strip()))
        else:
            messages.append(Message(date="", sender=Sender.CLIENT, text=line))
    return ChatResult(messages=messages, warnings=[])


def parse_chat(
    text: str, format: str = "auto", freelancer_name: Optional[str] = None
) -> ChatResult:
    """Parse chat input into Message list.

    format: "csv" | "whatsapp" | "plain" | "auto"
    """
    text = text or ""
    if not text.strip():
        return ChatResult(messages=[], warnings=["No messages provided."])

    if format == "csv":
        return _parse_csv(text, freelancer_name)
    if format == "whatsapp":
        msgs: list[Message] = []
        for line in text.splitlines():
            parsed = _parse_whatsapp_line(line, freelancer_name)
            if parsed:
                msgs.append(parsed)
        return ChatResult(messages=msgs, warnings=[])
    if format == "plain":
        return _parse_plain(text, freelancer_name)

    # auto: detect by looking for a header row or WhatsApp pattern
    first_lines = [l for l in text.splitlines() if l.strip()][:5]
    if any(l.lower().startswith("[") and "] " in l for l in first_lines):
        return _parse_whatsapp_batch(text, freelancer_name)
    if "date,sender,text" in text.lower().splitlines()[0] if first_lines else False:
        return _parse_csv(text, freelancer_name)
    return _parse_plain(text, freelancer_name)


def _parse_whatsapp_batch(
    text: str, freelancer_name: Optional[str] = None
) -> ChatResult:
    msgs: list[Message] = []
    for line in text.splitlines():
        parsed = _parse_whatsapp_line(line, freelancer_name)
        if parsed:
            msgs.append(parsed)
    if not msgs:
        # Fall back to plain parse
        return _parse_plain(text, freelancer_name)
    return ChatResult(messages=msgs, warnings=[])
