"""Client communications tools (deterministic)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict

from crewai.tools import BaseTool
from pydantic import BaseModel

# Resolve the repo templates directory from this file's location:
# .../scopeguard/src/scopeguard/tools/comms_tools.py -> parents[3] = repo root
TEMPLATES_DIR = Path(__file__).resolve().parents[3] / "templates"

AGGRESSIVE_PATTERNS = [
    r"immediately", r"urgent", r"forced", r"escalat", r"legal action",
    r"collection proceedings", r"pause any further work", r"or else",
]
PASSIVE_PATTERNS = [
    r"if you could possibly", r"whenever you have time",
    r"no rush", r"sorry to bother", r"only if it's not too much",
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


def _tone_check(draft_message: str) -> str:
    msg = draft_message or ""
    low = msg.lower()
    aggressive = [p for p in AGGRESSIVE_PATTERNS if re.search(p, low)]
    passive = [p for p in PASSIVE_PATTERNS if re.search(p, low)]
    score = 100
    score -= len(aggressive) * 25
    score -= len(passive) * 15
    score = max(0, min(100, score))
    flags = []
    if aggressive:
        flags.append("aggressive")
    if passive:
        flags.append("passive")
    return json.dumps(
        {
            "tone_score": score,
            "flags": flags,
            "passes": score >= 70 and not aggressive,
        },
        indent=2,
    )


class ToneCheckInput(BaseModel):
    draft_message: str


class ToneCheckTool(BaseTool):
    name: str = "tone_check"
    description: str = "Flags aggressive/passive language in a draft message; scores tone."
    args_schema: type[BaseModel] = ToneCheckInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        return _tone_check(kwargs.get("draft_message") or kwargs.get("_input") or "")


def _load_template(stage: str, template_type: str = "reminder") -> str:
    stage = (stage or "friendly").lower()
    mapping = {
        "change_order": "change_order.md",
        "friendly": "reminder_friendly.md",
        "firm": "reminder_firm.md",
        "final": "reminder_final.md",
    }
    filename = mapping.get(stage, "reminder_friendly.md")
    path = TEMPLATES_DIR / filename
    if not path.exists():
        return json.dumps({"template": "", "error": f"template not found: {filename}"}, indent=2)
    return path.read_text(encoding="utf-8")


class LoadTemplateInput(BaseModel):
    stage: str
    template_type: str = "reminder"


class LoadTemplateTool(BaseTool):
    name: str = "load_template"
    description: str = "Load a message skeleton from /templates by stage/type."
    args_schema: type[BaseModel] = LoadTemplateInput

    def _run(self, *args, **kwargs) -> str:
        kwargs = _normalize_kwargs(*args, **kwargs)
        return _load_template(
            kwargs.get("stage") or kwargs.get("_input") or "friendly",
            kwargs.get("template_type") or "reminder",
        )
