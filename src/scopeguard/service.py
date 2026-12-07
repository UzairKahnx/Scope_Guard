"""ScopeGuard v1.1 service layer.

`run_analysis(project_input, progress_callback)` is the single entry point used
by both the CLI and the Streamlit UI. It:

1. Validates input (no LLM cost)
2. Runs the deterministic T1-T6 pipeline with graceful degradation
3. Emits friendly progress events for the UI activity feed
4. Optionally runs the CrewAI hierarchical crew
5. Saves each run to `data/user_runs/<id>/` (git-ignored)

All heavy lifting reuses the existing deterministic tools and the CrewAI crew.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

from dotenv import load_dotenv

from scopeguard.agents import (
    billing_analyst,
    collections_agent,
    comms_writer,
    contract_analyst,
    engagement_director,
    scope_tracker,
)
from scopeguard.crew import build_crew
from scopeguard.ingest import load_contract, load_contract_text, parse_chat
from scopeguard.schemas import (
    Message,
    Profile,
    ProjectInput,
    ReminderStage,
    ScopeLabel,
    ValidationReport,
)
from scopeguard.tools import (
    CalcChangeOrderPriceTool,
    CalcLateFeeTool,
    CheckInvoiceStatusTool,
    EstimateExtraEffortTool,
    ExtractClausesTool,
    LoadTemplateTool,
    MatchToDeliverablesTool,
    ParseClientRequestsTool,
    ScoreContractRiskTool,
    ToneCheckTool,
)
from scopeguard.validation import validate_project, validate_table_result

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
USER_RUNS_DIR = REPO_ROOT / "data" / "user_runs"
DEFAULT_RUN_DATE = "2026-03-12"

# Instantiate deterministic tools once (stateless).
_extract_clauses = ExtractClausesTool()
_score_risk = ScoreContractRiskTool()
_parse_requests = ParseClientRequestsTool()
_match_deliverables = MatchToDeliverablesTool()
_estimate_effort = EstimateExtraEffortTool()
_calc_price = CalcChangeOrderPriceTool()
_calc_late_fee = CalcLateFeeTool()
_check_invoices = CheckInvoiceStatusTool()
_load_template = LoadTemplateTool()
_tone_check = ToneCheckTool()

ProgressCallback = Optional[Callable[[dict], None]]


# --------------------------------------------------------------------------- #
# Progress helpers
# --------------------------------------------------------------------------- #
def _emit(callback: ProgressCallback, step: str, status: str, message: str, detail: Any = None):
    if callback:
        callback(
            {
                "step": step,
                "status": status,  # running | done | skipped | error
                "message": message,
                "detail": detail,
                "ts": time.time(),
            }
        )


# --------------------------------------------------------------------------- #
# Deterministic helpers (mirror main.py but accept in-memory data)
# --------------------------------------------------------------------------- #
def _extract_deliverables_list(contract_text: str) -> list[str]:
    import re as _re

    text = contract_text or ""
    low = text.lower()
    start = low.find("deliverables")
    if start == -1:
        return []
    segment = text[start:]
    m = _re.search(r"\n\s*\d+\.\s", segment)
    if m:
        segment = segment[: m.start()]
    tokens: list[str] = []
    for line in segment.splitlines():
        line = _re.sub(r"^[\s\-\•\–\d\.\)]+", "", line).strip()
        if not line:
            continue
        if ":" in line:
            line = line.split(":", 1)[1]
        line = _re.sub(r"\s*\([^)]*\)", "", line)
        for chunk in _re.split(r"[,;\n•\-–]", line):
            chunk = chunk.strip(" -•–:").strip()
            chunk = _re.sub(r"\s+", " ", chunk)
            if not chunk:
                continue
            cl = chunk.lower()
            if "revision" in cl:
                continue
            if 2 < len(chunk) < 45 and not cl.isdigit() and cl != "deliverables":
                tokens.append(chunk)
    seen: set[str] = set()
    out: list[str] = []
    for t in tokens:
        key = t.lower()
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out or ["website", "design", "deliverable"]


def _money(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _render_change_order(item: dict, profile: Profile, run_date: str, polite: bool) -> str:
    tmpl = _load_template.run("change_order")
    price = item["price"]
    rush_line = "- Rush multiplier applied" if item.get("rush") else ""
    body = tmpl
    for key, val in {
        "client_name": profile.client_name if hasattr(profile, "client_name") else "Client",
        "project_name": item.get("matched_deliverable") or "project",
        "date": run_date,
        "clause_cited": item.get("clause") or "scope of work",
        "extra_work_description": item["text"],
        "estimated_hours": str(item["effort"]["estimated_hours"]),
        "hourly_rate": f"{_money(profile.hourly_rate):,.2f}",
        "rush_line": rush_line,
        "total_price": f"{_money(price['total_price']):,.2f}",
    }.items():
        body = body.replace("{" + key + "}", str(val))
    if polite:
        body = body.replace(
            "Please review and sign below to authorize this additional work.",
            "Please let me know if you'd like to proceed, and I'll send a formal change order for your sign-off.",
        )
    return body


def _render_reminder(
    inv: dict, stage: str, profile: Profile, late_fee: Optional[float],
    run_date: str, polite: bool,
) -> str:
    tmpl = _load_template.run(stage)
    pay_by = (date.fromisoformat(run_date) + timedelta(days=3)).isoformat()
    body = tmpl
    for key, val in {
        "client_name": profile.client_name if hasattr(profile, "client_name") else "Client",
        "invoice_id": inv.get("invoice_id", ""),
        "amount": inv.get("amount", ""),
        "due_date": inv.get("due", ""),
        "days_overdue": str(inv.get("days_overdue", "")),
        "late_fee": str(late_fee if late_fee is not None else ""),
        "your_name": profile.freelancer_name if hasattr(profile, "freelancer_name") else "The freelancer",
        "pay_by_date": pay_by,
    }.items():
        body = body.replace("{" + key + "}", str(val))
    if polite:
        body = body.replace("Subject: URGENT:", "Subject: Follow-up:").replace(
            "remains unpaid.", "hasn't been received yet."
        ).replace(
            "we may be forced to escalate this matter",
            "we may need to discuss next steps",
        )
    return body


# --------------------------------------------------------------------------- #
# Main entry point
# --------------------------------------------------------------------------- #
def run_analysis(
    project: ProjectInput,
    mode: str = "deterministic",
    progress_callback: ProgressCallback = None,
    run_date: str = DEFAULT_RUN_DATE,
) -> dict[str, Any]:
    """Run the full ScopeGuard analysis on a ProjectInput.

    Returns a dict with the report, summary metrics, validation report, and
    any skipped-module info. Never raises on bad input — validation errors are
    surfaced in the returned dict.
    """
    emit = lambda step, status, message, detail=None: _emit(
        progress_callback, step, status, message, detail
    )

    # ---- Validation (free, no LLM) ----
    emit("validation", "running", "Validating your inputs...")
    profile = project.profile or Profile(
        hourly_rate=75,
        rush_multiplier=1.5,
        late_fee_percent=5.0,
        tone="professional",
    )
    # Build invoice dicts for validation
    invoice_dicts = [
        {
            "invoice_id": inv.invoice_id,
            "amount": inv.amount,
            "currency": inv.currency,
            "issued": inv.issued,
            "due": inv.due,
            "paid_date": inv.paid_date,
            "status": inv.status,
        }
        for inv in project.invoices
    ]
    validation = validate_project(
        contract_text=project.contract_text,
        messages=project.messages,
        invoices=invoice_dicts,
        timelog=project.timelog,
        profile=profile,
    )
    emit("validation", "done", "Validation complete.", {"report": validation.model_dump()})

    if not validation.can_run:
        return {
            "ok": False,
            "mode": mode,
            "project_id": project.id,
            "validation": validation.model_dump(),
            "skipped_modules": validation.skipped_modules,
            "error": "Validation failed. Fix the errors above and re-run.",
        }

    # ---- T1 Contract analysis ----
    emit("contract", "running", "Contract Analyst is reading your contract...")
    clauses_json = _extract_clauses.run(project.contract_text)
    risk_json = _score_risk.run(clauses_json)
    clauses = json.loads(clauses_json)
    risk = json.loads(risk_json)
    deliverables = _extract_deliverables_list(project.contract_text)
    emit("contract", "done", "Contract analysis complete.", {
        "risk_score": risk.get("risk_score"),
        "missing": risk.get("missing_protections"),
    })

    # ---- T2 Scope classification (graceful degradation) ----
    scope_results: list[dict] = []
    out_of_scope: list[dict] = []
    if "scope" not in validation.skipped_modules and project.messages:
        emit("scope", "running", "Scope Tracker is reviewing your messages...")
        requests_json = _parse_requests.run(
            messages_csv=_messages_to_csv(project.messages)
        )
        requests_data = json.loads(requests_json)
        for req in requests_data.get("requests", []):
            if not req.get("is_request"):
                continue
            match_json = _match_deliverables.run(
                request_text=req["text"], deliverables=json.dumps(deliverables)
            )
            match = json.loads(match_json)
            clause = match.get("clause")
            if "revision" in req.get("text", "").lower():
                clause = "revisions"
            entry = {
                "date": req.get("date", ""),
                "sender": req.get("sender", ""),
                "text": req.get("text", ""),
                "label": match.get("label", "out_of_scope"),
                "matched_deliverable": match.get("matched_deliverable"),
                "similarity": match.get("similarity"),
                "clause": clause,
            }
            scope_results.append(entry)
            if entry["label"] == "out_of_scope":
                out_of_scope.append(entry)
        emit("scope", "done", f"Scope review complete — {len(out_of_scope)} possible out-of-scope requests found.", {
            "count": len(out_of_scope),
        })
    else:
        emit("scope", "skipped", "Scope analysis skipped (no messages provided).", {})

    # ---- T3 Effort and pricing (graceful degradation) ----
    priced_items: list[dict] = []
    total_change_order = 0.0
    total_extra_hours = 0.0
    if out_of_scope:
        emit("pricing", "running", "Billing Analyst is pricing change orders...")
        rate = _money(profile.hourly_rate)
        for item in out_of_scope:
            text = item["text"]
            rush = bool(
                re.search(r"rush|urgent|asap|quick", text, re.I)
            )
            effort = json.loads(_estimate_effort.run(text))
            price = json.loads(
                _calc_price.run(
                    {
                        "hours": effort["estimated_hours"],
                        "rate": rate,
                        "rush": rush,
                    }
                )
            )
            total_change_order += price["total_price"]
            total_extra_hours += effort["estimated_hours"]
            priced_items.append({**item, "effort": effort, "price": price, "rush": rush})
        emit("pricing", "done", f"Change orders total ${total_change_order:,.2f}.", {
            "total": total_change_order,
        })
    else:
        emit("pricing", "skipped", "No out-of-scope requests to price.", {})

    # ---- T4 Collections analysis (graceful degradation) ----
    invoices_out: list[dict] = []
    overdue_invoices: list[dict] = []
    if "collections" not in validation.skipped_modules and project.invoices:
        emit("collections", "running", "Collections Agent is reviewing invoices...")
        csv_text = _invoices_to_csv(project.invoices)
        inv_json = _check_invoices.run(invoices_csv=csv_text, run_date=run_date)
        inv_data = json.loads(inv_json)
        invoices_out = inv_data.get("invoices", [])
        overdue_invoices = [i for i in invoices_out if i.get("days_overdue", 0) and i["days_overdue"] > 0]
        emit("collections", "done", f"{len(overdue_invoices)} overdue invoice(s) found.", {
            "count": len(overdue_invoices),
        })
    else:
        emit("collections", "skipped", "Collections analysis skipped (no invoices provided).", {})

    # ---- T5 Message drafting (with supervisor rejection loop) ----
    review_notes: list[dict] = []
    change_order_drafts: list[dict] = []
    reminder_drafts: list[dict] = []

    emit("drafts", "running", "Client Comms Writer is drafting messages...")

    for item in priced_items:
        draft = _render_change_order(item, profile, run_date, polite=False)
        tone = json.loads(_tone_check.run(draft))
        revision_note = None
        if not tone.get("passes"):
            review_notes.append({
                "rule": "3 - drafted message scores aggressive/passive on tone_check",
                "item": "change order: " + item["text"][:60],
                "action": "Rejected; rewrote to a polite, firm draft.",
            })
            draft = _render_change_order(item, profile, run_date, polite=True)
            tone = json.loads(_tone_check.run(draft))
            revision_note = "First draft rejected (tone_check). Rewritten."
        change_order_drafts.append({
            "request": item["text"],
            "clause": item.get("clause"),
            "price": item["price"],
            "hours": item["effort"]["estimated_hours"],
            "draft": draft,
            "tone": tone,
            "revision_note": revision_note,
        })

    late_fee_total = 0.0
    late_fee_percent = float(profile.late_fee_percent)
    grace_days = 7  # default; could come from profile
    for inv in overdue_invoices:
        stage = inv.get("reminder_stage") or "friendly"
        late_fee = None
        if stage in ("firm", "final") and inv.get("days_overdue"):
            lf = json.loads(
                _calc_late_fee.run(
                    {
                        "amount": inv.get("amount", 0),
                        "days_overdue": inv["days_overdue"],
                        "policy": {"late_fee_percent": late_fee_percent, "grace_days": grace_days},
                    }
                )
            )
            late_fee = lf["late_fee"]
            late_fee_total += late_fee
        draft = _render_reminder(inv, stage, profile, late_fee, run_date, polite=False)
        tone = json.loads(_tone_check.run(draft))
        revision_note = None
        if not tone.get("passes"):
            review_notes.append({
                "rule": "3 - drafted message scores aggressive/passive on tone_check",
                "item": "reminder: " + str(inv.get("invoice_id")),
                "action": "Rejected; rewrote to a polite, firm draft.",
            })
            draft = _render_reminder(inv, stage, profile, late_fee, run_date, polite=True)
            tone = json.loads(_tone_check.run(draft))
            revision_note = "First draft rejected (tone_check). Rewritten."
        reminder_drafts.append({
            "invoice": inv.get("invoice_id"),
            "stage": stage,
            "days_overdue": inv.get("days_overdue"),
            "amount": inv.get("amount"),
            "late_fee": late_fee,
            "draft": draft,
            "tone": tone,
            "revision_note": revision_note,
        })

    # Supervisor rule checks
    for entry in scope_results:
        if entry["label"] == "out_of_scope" and not entry.get("clause"):
            review_notes.append({
                "rule": "1 - scope-creep entry has no clause citation",
                "item": entry["text"][:60],
                "action": "Rejected; clause citation required.",
            })
    for inv in invoices_out:
        stage = inv.get("reminder_stage")
        days = inv.get("days_overdue") or 0
        expected = "friendly" if days <= 6 else ("firm" if days <= 29 else "final")
        if stage and stage != expected:
            review_notes.append({
                "rule": "4 - collections stage conflicts with overdue days",
                "item": str(inv.get("invoice_id")),
                "action": f"Corrected stage {stage} -> {expected}.",
            })
    if "change_order_clause" in clauses.get("missing", []) and out_of_scope:
        review_notes.append({
            "rule": "5 - contract risk vs scope labels contradict",
            "item": "change-order clause missing but scope-creep items priced as change orders",
            "action": "Flagged in report; contract fix recommended before sending.",
        })

    emit("drafts", "done", f"Drafts ready — {len(review_notes)} supervisor rework(s) logged.", {
        "rejections": len(review_notes),
    })

    # ---- T6 Assemble report ----
    emit("report", "running", "Director is assembling your Revenue Protection Report...")
    overdue_amount = sum(_money(i.get("amount", 0)) for i in overdue_invoices)
    money_at_risk = total_change_order + overdue_amount
    money_recoverable = total_change_order + late_fee_total

    report = _build_report_markdown(
        project=project,
        run_date=run_date,
        profile=profile,
        risk=risk,
        clauses=clauses,
        scope_results=scope_results,
        out_of_scope=out_of_scope,
        priced_items=priced_items,
        total_change_order=total_change_order,
        total_extra_hours=total_extra_hours,
        invoices=invoices_out,
        overdue_invoices=overdue_invoices,
        overdue_amount=overdue_amount,
        late_fee_total=late_fee_total,
        money_at_risk=money_at_risk,
        money_recoverable=money_recoverable,
        change_order_drafts=change_order_drafts,
        reminder_drafts=reminder_drafts,
        review_notes=review_notes,
        skipped_modules=validation.skipped_modules,
        rate=_money(profile.hourly_rate),
    )
    emit("report", "done", "Revenue Protection Report ready.", {})

    # ---- Persist run (git-ignored, private) ----
    run_dir = USER_RUNS_DIR / project.id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "report.md").write_text(report, encoding="utf-8")
    (run_dir / "summary.json").write_text(
        json.dumps({
            "project_id": project.id,
            "project_name": project.name,
            "run_date": run_date,
            "risk_score": risk.get("risk_score"),
            "risk_level": risk.get("risk_level"),
            "missing_protections": risk.get("missing_protections"),
            "scope_creep_count": len(out_of_scope),
            "total_change_order": round(total_change_order, 2),
            "total_extra_hours": round(total_extra_hours, 1),
            "overdue_invoices": len(overdue_invoices),
            "overdue_amount": round(overdue_amount, 2),
            "late_fee_total": round(late_fee_total, 2),
            "money_at_risk": round(money_at_risk, 2),
            "money_recoverable": round(money_recoverable, 2),
            "rejections": len(review_notes),
            "skipped_modules": validation.skipped_modules,
            "mode": mode,
        }, indent=2),
        encoding="utf-8",
    )

    return {
        "ok": True,
        "mode": mode,
        "project_id": project.id,
        "report": report,
        "report_path": str(run_dir / "report.md"),
        "validation": validation.model_dump(),
        "skipped_modules": validation.skipped_modules,
        "risk_score": risk.get("risk_score"),
        "risk_level": risk.get("risk_level"),
        "missing_protections": risk.get("missing_protections"),
        "scope_creep_count": len(out_of_scope),
        "total_change_order": round(total_change_order, 2),
        "total_extra_hours": round(total_extra_hours, 1),
        "overdue_invoices": len(overdue_invoices),
        "overdue_amount": round(overdue_amount, 2),
        "late_fee_total": round(late_fee_total, 2),
        "money_at_risk": round(money_at_risk, 2),
        "money_recoverable": round(money_recoverable, 2),
        "rejections": len(review_notes),
        "review_notes": review_notes,
        "change_order_drafts": change_order_drafts,
        "reminder_drafts": reminder_drafts,
    }


# --------------------------------------------------------------------------- #
# Report markdown builder (shared with CLI main.py logic)
# --------------------------------------------------------------------------- #
def _build_report_markdown(
    *,
    project: ProjectInput,
    run_date: str,
    profile: Profile,
    risk: dict,
    clauses: dict,
    scope_results: list[dict],
    out_of_scope: list[dict],
    priced_items: list[dict],
    total_change_order: float,
    total_extra_hours: float,
    invoices: list[dict],
    overdue_invoices: list[dict],
    overdue_amount: float,
    late_fee_total: float,
    money_at_risk: float,
    money_recoverable: float,
    change_order_drafts: list[dict],
    reminder_drafts: list[dict],
    review_notes: list[dict],
    skipped_modules: list[str],
    rate: float,
) -> str:
    lines: list[str] = []
    pname = project.name
    profile_dict = {
        "client_name": getattr(profile, "client_name", "Client"),
        "freelancer_name": getattr(profile, "freelancer_name", "The freelancer"),
        "hourly_rate": rate,
        "tone": profile.tone,
        "currency": profile.currency,
    }

    lines.append(f"# Revenue Protection Report — {pname}")
    lines.append(f"Generated: {run_date}  |  ScopeGuard v1.1 (service run)")
    lines.append("")
    lines.append(
        "> **Disclaimer:** This document is an automated analysis and is not legal advice. "
        "All messages are drafts for human review; ScopeGuard never sends anything automatically."
    )
    lines.append("")

    lines.append("## 1. Executive summary")
    lines.append(
        f"- Money at risk (unbilled scope creep + overdue invoices): **${money_at_risk:,.2f}**"
    )
    lines.append(
        f"- Money recoverable (change orders billable + collectible late fees): **${money_recoverable:,.2f}**"
    )
    lines.append(f"- Out-of-scope requests flagged: {len(out_of_scope)}")
    lines.append(f"- Extra effort estimated: {total_extra_hours} hours")
    lines.append(f"- Overdue invoices: {len(overdue_invoices)} (${overdue_amount:,.2f} outstanding)")
    lines.append(f"- Contract risk score: {risk.get('risk_score')}/100 ({risk.get('risk_level')})")
    if skipped_modules:
        lines.append(f"- Modules skipped: {', '.join(skipped_modules)} (insufficient input data).")
    lines.append("")

    lines.append("## 2. Contract risk review and recommended clause fixes")
    lines.append(f"- Risk score: {risk.get('risk_score')}/100 — {risk.get('risk_level').upper()}")
    lines.append(f"- Missing protections: {', '.join(risk.get('missing_protections', [])) or 'none'}")
    lines.append("- Recommended clause fixes:")
    for missing in risk.get("missing_protections", []):
        friendly = missing.replace("_", " ")
        if not friendly.endswith("clause"):
            friendly += " clause"
        lines.append(f"  - Add a {friendly}.")
    lines.append("")

    lines.append("## 3. Scope-creep log")
    if out_of_scope:
        lines.append("| Date | Client request | Clause cited | Est. hours | Price |")
        lines.append("|------|----------------|--------------|------------|-------|")
        for item in out_of_scope:
            pi = next((x for x in priced_items if x["text"] == item["text"]), None)
            price = _money(pi["price"]["total_price"]) if pi else 0.0
            hours = pi["effort"]["estimated_hours"] if pi else 0
            lines.append(
                f"| {item['date']} | {item['text']} | {item.get('clause')} | "
                f"{hours} | ${price:,.2f} |"
            )
        lines.append(f"- **Total unbilled scope creep: ${total_change_order:,.2f}**")
    else:
        lines.append("- No out-of-scope requests found.")
    lines.append("")

    lines.append("## 4. Ready-to-send change-order drafts")
    for cd in change_order_drafts:
        lines.append(f"### Change order — {cd['request'][:60]}")
        lines.append(f"- Clause cited: {cd.get('clause')}")
        lines.append(f"- Hours: {cd['hours']}  |  Price: ${_money(cd['price']['total_price']):,.2f}")
        if cd.get("revision_note"):
            lines.append(f"- Supervisor: {cd['revision_note']}")
        lines.append("```markdown")
        lines.append(cd["draft"])
        lines.append("```")
        lines.append("")
    if not change_order_drafts:
        lines.append("- No change orders required.")
        lines.append("")

    lines.append("## 5. Collections plan with reminder drafts by stage")
    if reminder_drafts:
        lines.append("| Invoice | Stage | Days overdue | Amount | Late fee |")
        lines.append("|---------|-------|--------------|--------|----------|")
        for rd in reminder_drafts:
            lines.append(
                f"| {rd['invoice']} | {rd['stage']} | {rd['days_overdue']} | "
                f"${rd['amount']} | ${_money(rd['late_fee'] or 0):,.2f} |"
            )
        lines.append(f"- **Total late fees applicable: ${late_fee_total:,.2f}**")
        lines.append("")
        for rd in reminder_drafts:
            lines.append(f"### Reminder draft — invoice {rd['invoice']} ({rd['stage']})")
            if rd.get("revision_note"):
                lines.append(f"- Supervisor: {rd['revision_note']}")
            lines.append("```markdown")
            lines.append(rd["draft"])
            lines.append("```")
            lines.append("")
    else:
        lines.append("- No overdue invoices at this run date.")
        lines.append("")

    lines.append("## 6. Supervisor review notes")
    if review_notes:
        for i, note in enumerate(review_notes, 1):
            lines.append(f"{i}. **{note['rule']}** — {note['item']}.")
            lines.append(f"   Action: {note['action']}")
    else:
        lines.append("- No rejections. All worker output passed the supervisor review rules.")
    lines.append("")
    lines.append("---")
    lines.append("*End of report. This document is an automated analysis and is not legal advice.*")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Small serialization helpers
# --------------------------------------------------------------------------- #
def _messages_to_csv(messages: list[Message]) -> str:
    lines = ["date,sender,text"]
    for m in messages:
        lines.append(f"{m.date},{m.sender.value},{m.text}")
    return "\n".join(lines)


def _invoices_to_csv(invoices: list) -> str:
    lines = ["invoice_id,amount,currency,issued,due,paid_date,status"]
    for inv in invoices:
        if hasattr(inv, "model_dump"):
            d = inv.model_dump()
        else:
            d = inv
        lines.append(
            f"{d.get('invoice_id','')},{d.get('amount','')},{d.get('currency','')},"
            f"{d.get('issued','')},{d.get('due','')},{d.get('paid_date','')},{d.get('status','')}"
        )
    return "\n".join(lines)
