"""ScopeGuard entry point.

Two run modes:
  * ``deterministic`` (default) - runs every tool directly and assembles the
    report. Works with NO API key: ideal for demos, CI and offline use.
  * ``crew`` - assembles the real CrewAI hierarchical crew (Engagement Director
    + five workers) and runs it through an LLM. Requires a provider key.

Both modes emit the same ``revenue_protection_report.md``.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from scopeguard.crew import build_crew
from scopeguard.tools import (
    CalcChangeOrderPriceTool,
    CalcLateFeeTool,
    CheckInvoiceStatusTool,
    EstimateExtraEffortTool,
    LoadTemplateTool,
    MatchToDeliverablesTool,
    ParseClientRequestsTool,
    ScoreContractRiskTool,
    ExtractClausesTool,
    ToneCheckTool,
)

load_dotenv()

DEFAULT_RUN_DATE = "2024-02-12"  # reference date used for the demo data
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "outputs"

# --------------------------------------------------------------------------- #
# Tool instances (shared, stateless)
# --------------------------------------------------------------------------- #
extract_clauses_tool = ExtractClausesTool()
score_contract_risk_tool = ScoreContractRiskTool()
parse_client_requests_tool = ParseClientRequestsTool()
match_to_deliverables_tool = MatchToDeliverablesTool()
estimate_extra_effort_tool = EstimateExtraEffortTool()
calc_change_order_price_tool = CalcChangeOrderPriceTool()
calc_late_fee_tool = CalcLateFeeTool()
check_invoice_status_tool = CheckInvoiceStatusTool()
load_template_tool = LoadTemplateTool()
tone_check_tool = ToneCheckTool()


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def load_project(project_dir: str | Path) -> dict[str, Any]:
    project_dir = Path(project_dir)

    def read(name: str) -> str:
        return (project_dir / name).read_text(encoding="utf-8")

    import yaml  # local import so the module imports without pydantic-settings issues

    profile = yaml.safe_load(io.StringIO(read("profile.yaml"))) or {}
    return {
        "project_dir": str(project_dir),
        "project_name": project_dir.name,
        "contract_text": read("contract.txt"),
        "messages_csv": read("messages.csv"),
        "timelog_csv": read("timelog.csv"),
        "invoices_csv": read("invoices.csv"),
        "profile": profile,
    }


# --------------------------------------------------------------------------- #
# Small deterministic helpers
# --------------------------------------------------------------------------- #
def _extract_deliverables_list(contract_text: str) -> list[str]:
    """Heuristically pull deliverable names out of the contract text."""
    text = contract_text or ""
    low = text.lower()
    start = low.find("deliverables")
    if start == -1:
        return []
    segment = text[start:]
    # Stop at the next numbered section header (e.g. "2. Payment terms")
    m = re.search(r"\n\s*\d+\.\s", segment)
    if m:
        segment = segment[: m.start()]
    tokens: list[str] = []
    for line in segment.splitlines():
        line = re.sub(r"^[\s\-\•\–\d\.\)]+", "", line).strip()
        if not line:
            continue
        # "5-page website: Home, About, ..." -> take the part after the colon
        if ":" in line:
            line = line.split(":", 1)[1]
        # Drop parentheticals
        line = re.sub(r"\s*\([^)]*\)", "", line)
        for chunk in re.split(r"[,;\n•\-–]", line):
            chunk = chunk.strip(" -•–:").strip()
            chunk = re.sub(r"\s+", " ", chunk)
            if not chunk:
                continue
            cl = chunk.lower()
            if "revision" in cl:
                continue  # revisions are their own clause, not a deliverable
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


def _render_change_order(item: dict, profile: dict, run_date: str, polite: bool) -> str:
    tmpl = load_template_tool.run("change_order")
    price = item["price"]
    rush_line = "- Rush multiplier applied" if item.get("rush") else ""
    body = tmpl
    for key, val in {
        "client_name": profile.get("client_name", "Client"),
        "project_name": profile.get("client_name", "Client") + " project",
        "date": run_date,
        "clause_cited": item.get("clause") or "scope of work",
        "extra_work_description": item["text"],
        "estimated_hours": str(item["effort"]["estimated_hours"]),
        "hourly_rate": f"{_money(profile.get('hourly_rate', 0)):,.2f}",
        "rush_line": rush_line,
        "total_price": f"{_money(price['total_price']):,.2f}",
    }.items():
        body = body.replace("{" + key + "}", str(val))
    if polite:
        # Polite rewrite: drop any demanding language
        body = body.replace("Please review and sign below to authorize this additional work.",
                            "Please let me know if you'd like to proceed, and I'll send a formal change order for your sign-off.")
    return body


def _render_reminder(inv: dict, stage: str, profile: dict, late_fee: float | None,
                     run_date: str, polite: bool) -> str:
    tmpl = load_template_tool.run(stage)
    pay_by = (date.fromisoformat(run_date) + timedelta(days=3)).isoformat()
    body = tmpl
    for key, val in {
        "client_name": profile.get("client_name", "Client"),
        "invoice_id": inv.get("invoice_id", ""),
        "amount": inv.get("amount", ""),
        "due_date": inv.get("due", ""),
        "days_overdue": str(inv.get("days_overdue", "")),
        "late_fee": str(late_fee if late_fee is not None else ""),
        "your_name": profile.get("freelancer_name", "The freelancer"),
        "pay_by_date": pay_by,
    }.items():
        body = body.replace("{" + key + "}", str(val))
    if polite:
        body = body.replace(
            "Subject: URGENT:",
            "Subject: Follow-up:",
        ).replace(
            "remains unpaid.",
            "hasn't been received yet.",
        ).replace(
            "we may be forced to escalate this matter",
            "we may need to discuss next steps",
        )
    return body


# --------------------------------------------------------------------------- #
# Deterministic pipeline (T1-T6) - works with no LLM
# --------------------------------------------------------------------------- #
def run_deterministic(project: dict[str, Any], run_date: str = DEFAULT_RUN_DATE,
                      output_dir: str | Path = DEFAULT_OUTPUT_DIR) -> dict[str, Any]:
    """Execute the full T1-T6 pipeline deterministically and write the report."""
    contract_text = project["contract_text"]
    profile = project["profile"]
    rate = _money(profile.get("hourly_rate", 0))

    # ---- T1 Contract analysis ----
    clauses_json = extract_clauses_tool.run(contract_text)
    risk_json = score_contract_risk_tool.run(clauses_json)
    clauses = json.loads(clauses_json)
    risk = json.loads(risk_json)

    deliverables = _extract_deliverables_list(contract_text)

    # ---- T2 Scope classification ----
    requests_json = parse_client_requests_tool.run(project["messages_csv"])
    requests_data = json.loads(requests_json)
    scope_results: list[dict] = []
    for req in requests_data.get("requests", []):
        if not req.get("is_request"):
            continue
        match_json = match_to_deliverables_tool.run(
            request_text=req["text"], deliverables=json.dumps(deliverables)
        )
        match = json.loads(match_json)
        clause = match.get("clause")
        if "revision" in req.get("text", "").lower():
            clause = "revisions"
        scope_results.append({
            "date": req.get("date", ""),
            "sender": req.get("sender", ""),
            "text": req.get("text", ""),
            "label": match.get("label", "out_of_scope"),
            "matched_deliverable": match.get("matched_deliverable"),
            "similarity": match.get("similarity"),
            "clause": clause,
        })
    out_of_scope = [s for s in scope_results if s["label"] == "out_of_scope"]

    # ---- T3 Effort and pricing ----
    rush_multiplier = float(profile.get("rush_multiplier", 1.5))
    priced_items: list[dict] = []
    total_change_order = 0.0
    total_extra_hours = 0.0
    for item in out_of_scope:
        text = item["text"]
        rush = bool(re.search(r"rush|urgent|asap|quick", text, re.I))
        effort = json.loads(estimate_extra_effort_tool.run(text))
        price = json.loads(calc_change_order_price_tool.run({
            "hours": effort["estimated_hours"],
            "rate": rate,
            "rush": rush,
        }))
        total_change_order += price["total_price"]
        total_extra_hours += effort["estimated_hours"]
        priced_items.append({**item, "effort": effort, "price": price, "rush": rush})

    # ---- T4 Collections analysis ----
    inv_json = check_invoice_status_tool.run(
        invoices_csv=project["invoices_csv"], run_date=run_date
    )
    inv_data = json.loads(inv_json)
    invoices = inv_data.get("invoices", [])
    overdue_invoices = [i for i in invoices if i.get("days_overdue", 0) and i["days_overdue"] > 0]

    # ---- T5 Message drafting (with supervisor rejection loop) ----
    review_notes: list[dict] = []
    change_order_drafts: list[dict] = []
    for item in priced_items:
        draft = _render_change_order(item, profile, run_date, polite=False)
        tone = json.loads(tone_check_tool.run(draft))
        revision_note = None
        if not tone.get("passes"):
            review_notes.append({
                "rule": "3 - drafted message scores aggressive/passive on tone_check",
                "item": "change order: " + item["text"][:60],
                "action": "Rejected; rewrote to a polite, firm draft.",
            })
            draft = _render_change_order(item, profile, run_date, polite=True)
            tone = json.loads(tone_check_tool.run(draft))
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
    reminder_drafts: list[dict] = []
    late_fee_percent = float(profile.get("late_fee_percent", 5))
    grace_days = int(profile.get("grace_days", 0))
    for inv in overdue_invoices:
        stage = inv.get("reminder_stage") or "friendly"
        late_fee = None
        if stage in ("firm", "final") and inv.get("days_overdue"):
            lf = json.loads(calc_late_fee_tool.run({
                "amount": inv.get("amount", 0),
                "days_overdue": inv["days_overdue"],
                "policy": {"late_fee_percent": late_fee_percent, "grace_days": grace_days},
            }))
            late_fee = lf["late_fee"]
            late_fee_total += late_fee
        draft = _render_reminder(inv, stage, profile, late_fee, run_date, polite=False)
        tone = json.loads(tone_check_tool.run(draft))
        revision_note = None
        if not tone.get("passes"):
            review_notes.append({
                "rule": "3 - drafted message scores aggressive/passive on tone_check",
                "item": "reminder: " + str(inv.get("invoice_id")),
                "action": "Rejected; rewrote to a polite, firm draft.",
            })
            draft = _render_reminder(inv, stage, profile, late_fee, run_date, polite=True)
            tone = json.loads(tone_check_tool.run(draft))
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

    # Supervisor rule checks (6.5) - deterministic verification
    for entry in scope_results:
        if entry["label"] == "out_of_scope" and not entry.get("clause"):
            review_notes.append({
                "rule": "1 - scope-creep entry has no clause citation",
                "item": entry["text"][:60],
                "action": "Rejected; clause citation required.",
            })
    # Rule 2 (price matches calculator) is guaranteed by construction.
    # Rule 4 (collections stage vs overdue days) verified below.
    for inv in invoices:
        stage = inv.get("reminder_stage")
        days = inv.get("days_overdue") or 0
        expected = None
        if days <= 6:
            expected = "friendly"
        elif days <= 29:
            expected = "firm"
        else:
            expected = "final"
        if stage and stage != expected:
            review_notes.append({
                "rule": "4 - collections stage conflicts with overdue days",
                "item": str(inv.get("invoice_id")),
                "action": f"Corrected stage {stage} -> {expected}.",
            })
    # Rule 5 (risk vs scope contradiction): change-order clause missing means we
    # must not price extras under a change-order clause we don't have.
    if "change_order_clause" in clauses.get("missing", []) and out_of_scope:
        review_notes.append({
            "rule": "5 - contract risk vs scope labels contradict",
            "item": "change-order clause missing but scope-creep items priced as change orders",
            "action": "Flagged in report; contract fix recommended before sending.",
        })

    # ---- T6 Assemble report ----
    overdue_amount = sum(_money(i.get("amount", 0)) for i in overdue_invoices)
    money_at_risk = total_change_order + overdue_amount
    money_recoverable = total_change_order + late_fee_total

    report = _build_report_markdown(
        project=project,
        run_date=run_date,
        risk=risk,
        clauses=clauses,
        scope_results=scope_results,
        out_of_scope=out_of_scope,
        priced_items=priced_items,
        total_change_order=total_change_order,
        total_extra_hours=total_extra_hours,
        invoices=invoices,
        overdue_invoices=overdue_invoices,
        overdue_amount=overdue_amount,
        late_fee_total=late_fee_total,
        money_at_risk=money_at_risk,
        money_recoverable=money_recoverable,
        change_order_drafts=change_order_drafts,
        reminder_drafts=reminder_drafts,
        review_notes=review_notes,
        rate=rate,
    )

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "revenue_protection_report.md"
    report_path.write_text(report, encoding="utf-8")

    return {
        "report_path": str(report_path),
        "project": project["project_name"],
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
        "review_notes": review_notes,
        "report": report,
    }


def _build_report_markdown(*, project, run_date, risk, clauses, scope_results,
                           out_of_scope, priced_items, total_change_order,
                           total_extra_hours, invoices, overdue_invoices,
                           overdue_amount, late_fee_total, money_at_risk,
                           money_recoverable, change_order_drafts,
                           reminder_drafts, review_notes, rate) -> str:
    lines: list[str] = []
    pname = project["project_name"]
    profile = project["profile"]

    lines.append(f"# Revenue Protection Report — {pname}")
    lines.append(f"Generated: {run_date}  |  ScopeGuard v1.0 (deterministic run)")
    lines.append("")
    lines.append("> **Disclaimer:** This document is an automated analysis and is not legal advice. "
                 "All messages are drafts for human review; ScopeGuard never sends anything automatically.")
    lines.append("")

    # 1. Executive summary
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
    lines.append("")

    # 2. Contract risk review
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

    # 3. Scope-creep log
    lines.append("## 3. Scope-creep log")
    if out_of_scope:
        lines.append("| Date | Client request | Clause cited | Est. hours | Price |")
        lines.append("|------|----------------|--------------|------------|-------|")
        for item in out_of_scope:
            pi = next(x for x in priced_items if x["text"] == item["text"])
            lines.append(
                f"| {item['date']} | {item['text']} | {item.get('clause')} | "
                f"{pi['effort']['estimated_hours']} | ${pi['price']['total_price']:,.2f} |"
            )
        lines.append(f"- **Total unbilled scope creep: ${total_change_order:,.2f}**")
    else:
        lines.append("- No out-of-scope requests found.")
    lines.append("")

    # 4. Change-order drafts
    lines.append("## 4. Ready-to-send change-order drafts")
    for cd in change_order_drafts:
        lines.append(f"### Change order — {cd['request'][:60]}")
        lines.append(f"- Clause cited: {cd.get('clause')}")
        lines.append(f"- Hours: {cd['hours']}  |  Price: ${cd['price']['total_price']:,.2f}")
        if cd.get("revision_note"):
            lines.append(f"- Supervisor: {cd['revision_note']}")
        lines.append("```markdown")
        lines.append(cd["draft"])
        lines.append("```")
        lines.append("")
    if not change_order_drafts:
        lines.append("- No change orders required.")
        lines.append("")

    # 5. Collections plan
    lines.append("## 5. Collections plan with reminder drafts by stage")
    if reminder_drafts:
        lines.append("| Invoice | Stage | Days overdue | Amount | Late fee |")
        lines.append("|---------|-------|--------------|--------|----------|")
        for rd in reminder_drafts:
            lines.append(
                f"| {rd['invoice']} | {rd['stage']} | {rd['days_overdue']} | "
                f"${rd['amount']} | ${rd['late_fee'] or 0:,.2f} |"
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

    # 6. Supervisor review notes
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
# CrewAI path (requires an LLM key)
# --------------------------------------------------------------------------- #
def run_crew(project: dict[str, Any], run_date: str = DEFAULT_RUN_DATE,
             verbose: bool = True) -> dict[str, Any]:
    """Run the CrewAI hierarchical crew. Falls back to deterministic if no LLM."""
    try:
        crew = build_crew(verbose=verbose)
        inputs = {
            "contract_text": project["contract_text"],
            "messages_csv": project["messages_csv"],
            "deliverables": _extract_deliverables_list(project["contract_text"]),
            "profile": json.dumps(project["profile"]),
            "run_date": run_date,
            "tone": project["profile"].get("tone", "professional"),
        }
        result = crew.kickoff(inputs=inputs)
        return {"report_path": None, "crew_result": result, "mode": "crew"}
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] CrewAI run unavailable ({exc}); falling back to deterministic mode.",
              file=sys.stderr)
        return run_deterministic(project, run_date=run_date)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ScopeGuard revenue protection runner")
    sub = parser.add_subparsers(dest="command")

    # --- `run` (default behavior) ---
    run_p = sub.add_parser("run", help="Run analysis on a project")
    run_p.add_argument("--project", default="data/projects/project_01",
                       help="Project directory")
    run_p.add_argument("--mode", choices=["deterministic", "crew"],
                       default="deterministic",
                       help="Run mode (default: deterministic, no API key needed)")
    run_p.add_argument("--run-date", default=DEFAULT_RUN_DATE,
                       help="Reference date for overdue calcs")
    run_p.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR),
                       help="Output directory")

    # --- `validate` ---
    val_p = sub.add_parser("validate", help="Validate a project without LLM")
    val_p.add_argument("--project", required=True, help="Project directory")

    # --- `eval` ---
    eval_p = sub.add_parser("eval", help="Evaluate against ground truth")
    eval_p.add_argument("--project", required=True, help="Project directory")
    eval_p.add_argument("--truth", help="Ground truth CSV path")

    # --- `smoke` ---
    sub.add_parser("smoke", help="Smoke test")

    args = parser.parse_args(argv)

    if args.command == "smoke" or args.command is None:
        build_crew(verbose=False)
        project = load_project(getattr(args, "project", "data/projects/project_01"))
        summary = run_deterministic(project, run_date=getattr(args, "run_date", DEFAULT_RUN_DATE),
                                    output_dir=getattr(args, "output", str(DEFAULT_OUTPUT_DIR)))
        print(f"[smoke] OK — report written to {summary['report_path']}")
        return 0

    if args.command == "validate":
        from scopeguard.validation import validate_project
        project = load_project(args.project)
        report = validate_project(
            contract_text=project["contract_text"],
            messages=[],
            invoices=[],
            timelog=[],
        )
        print(json.dumps(report.model_dump(), indent=2))
        return 0 if report.can_run else 1

    if args.command == "eval":
        # Reuse the evaluation script logic
        from scopeguard.evaluation.run_eval import main as eval_main
        sys_argv_backup = sys.argv
        sys.argv = ["run_eval.py", "--project", args.project]
        if args.truth:
            sys.argv += ["--truth", args.truth]
        try:
            return eval_main()
        finally:
            sys.argv = sys_argv_backup

    project = load_project(args.project)
    if args.mode == "crew":
        summary = run_crew(project, run_date=args.run_date)
    else:
        summary = run_deterministic(project, run_date=args.run_date,
                                    output_dir=args.output)

    print(json.dumps({k: v for k, v in summary.items() if k != "report"}, indent=2))
    print(f"Report: {summary.get('report_path')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
