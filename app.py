"""ScopeGuard v1.1 — Streamlit UI.

Multi-screen input / analysis / results interface over ``service.run_analysis``.
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import streamlit as st  # noqa: E402

from scopeguard.ingest import (  # noqa: E402
    load_contract,
    load_contract_text,
    parse_chat,
    TableResult,
)
from scopeguard.schemas import (  # noqa: E402
    Message,
    Profile,
    ProjectInput,
    Sender,
)
from scopeguard.service import run_analysis  # noqa: E402
from scopeguard.validation import validate_project, validate_table_result  # noqa: E402

st.set_page_config(page_title="ScopeGuard", page_icon="🛡️", layout="wide")

# --------------------------------------------------------------------------- #
# Paths & constants
# --------------------------------------------------------------------------- #
REPO_ROOT = Path(__file__).resolve().parent
TEMPLATES_DIR = REPO_ROOT / "templates"
DATA_DIR = REPO_ROOT / "data"
SAMPLE_PROJECT = DATA_DIR / "projects" / "project_01"

STEPS = ["1 · Input", "2 · Review", "3 · Analysis", "4 · Report"]

# --------------------------------------------------------------------------- #
# Inject CSS
# --------------------------------------------------------------------------- #
CSS_PATH = REPO_ROOT / ".streamlit" / "styles.css"
if CSS_PATH.exists():
    st.markdown(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# Session state defaults
# --------------------------------------------------------------------------- #
def _init_state():
    defaults = {
        "screen": "landing",
        "step": 1,
        "project_input": None,
        "validation": None,
        "summary": None,
        "run_events": [],
        "file_bytes": {},
        "table_mappings": {},
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


_init_state()

# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _nav(screen: str, step: int | None = None):
    st.session_state.screen = screen
    if step is not None:
        st.session_state.step = step


def _read_template(name: str) -> bytes:
    return (TEMPLATES_DIR / name).read_bytes()


def _csv_download_button(label: str, filename: str, content: str, key: str | None = None):
    st.download_button(label, data=content, file_name=filename, mime="text/csv", key=key)


def _kpi_card(label: str, value: str, delta: str | None = None):
    st.markdown(
        f"""
        <div class="kpi-card">
          <div class="value">{value}</div>
          <div class="label">{label}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _chip(label: str, kind: str):
    cls = {"in": "chip-in", "out": "chip-out", "amb": "chip-amb"}.get(kind, "chip-amb")
    st.markdown(f'<span class="chip {cls}">{label}</span>', unsafe_allow_html=True)


def _progress_stepper():
    cols = st.columns(4)
    for i, step_name in enumerate(STEPS):
        active = st.session_state.step >= i + 1
        current = st.session_state.step == i + 1
        with cols[i]:
            badge = f"{i+1}"
            if active and not current:
                icon = "✔️"
                color = "#059669"
            elif current:
                icon = badge
                color = "#1e3a8a"
            else:
                icon = badge
                color = "#94a3b8"
            st.markdown(
                f"""
                <div style="text-align:center;">
                  <div style="width:28px;height:28px;border-radius:50%;background:{color};color:#fff;
                   display:inline-flex;align-items:center;justify-content:center;font-weight:700;
                   font-size:0.85rem;margin-bottom:0.35rem;">{icon}</div>
                  <div style="font-size:0.78rem;color:{'#0f172a' if active else '#94a3b8'};
                   font-weight:{'700' if active else '400'}">{step_name}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


# --------------------------------------------------------------------------- #
# Screen A — Landing
# --------------------------------------------------------------------------- #
def screen_landing():
    st.markdown(
        '<h1 style="margin-bottom:0.25rem;">🛡️ ScopeGuard</h1>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<p style="font-size:1.25rem;color:#475569;margin-bottom:2rem;">'
        'Find the money you are losing to scope creep, weak contracts, and late payments.</p>',
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns([1.2, 1])
    with c1:
        if st.button("🚀 Analyze my project", type="primary", use_container_width=True,
                     key="btn_analyze_my_project"):
            _nav("input", 1)
    with c2:
        if st.button("📦 Try sample project", use_container_width=True, key="btn_sample"):
            _load_sample()
            _nav("input", 1)

    st.markdown("---")
    st.subheader("What you get")
    g1, g2, g3 = st.columns(3)
    with g1:
        _kpi_card("Scope alerts", "Every out-of-scope request, cited to a contract clause")
    with g2:
        _kpi_card("Change orders", "Ready-to-send, deterministically priced drafts")
    with g3:
        _kpi_card("Payment reminders", "Friendly → firm → final, based on days overdue")

    st.markdown("""
    <div class="disclaimer">
      <strong>Disclaimer:</strong> ScopeGuard is an automated analysis and is not legal advice.
      All messages are drafts for human review — nothing is sent automatically. Uses your data
      in-memory only; nothing is stored unless you choose to save a run.
    </div>
    """, unsafe_allow_html=True)


def _load_sample():
    """Load the built-in sample project into session state."""
    contract = (SAMPLE_PROJECT / "contract.txt").read_text(encoding="utf-8")
    messages_csv = (SAMPLE_PROJECT / "messages.csv").read_text(encoding="utf-8")
    invoices_csv = (SAMPLE_PROJECT / "invoices.csv").read_text(encoding="utf-8")
    import csv
    import io as _io

    msgs = []
    for r in csv.DictReader(_io.StringIO(messages_csv)):
        msgs.append(Message(
            date=r["date"],
            sender=Sender(r["sender"].strip().lower()),
            text=r["text"],
        ))
    invs = []
    for r in csv.DictReader(_io.StringIO(invoices_csv)):
        invs.append({
            "invoice_id": r["invoice_id"],
            "amount": float(r["amount"]),
            "currency": r.get("currency", "USD"),
            "issued": r["issued"],
            "due": r["due"],
            "paid_date": r.get("paid_date", ""),
            "status": r.get("status", "open"),
        })
    st.session_state.project_input = ProjectInput(
        name="Sample project (project_01)",
        contract_text=contract,
        messages=msgs,
        invoices=invs,
        profile=Profile(
            client_name="Acme Co.",
            freelancer_name="Lane Design",
            hourly_rate=75,
            rush_multiplier=1.5,
            late_fee_percent=5.0,
            tone="professional",
        ),
        source="sample",
    )
    st.session_state.validation = None
    st.session_state.summary = None
    st.session_state.run_events = []


# --------------------------------------------------------------------------- #
# Screen B — Input (Step 1)
# --------------------------------------------------------------------------- #
def screen_input():
    _progress_stepper()
    st.markdown("### Step 1 of 4 — Add your project")
    tabs = st.tabs(["📁 Upload files", "📋 Paste text", "✍️ Guided form"])

    with tabs[0]:
        _input_upload_tab()
    with tabs[1]:
        _input_paste_tab()
    with tabs[2]:
        _input_form_tab()

    st.markdown("---")
    c1, c2 = st.columns([1, 1])
    with c1:
        for name in ["messages_template.csv", "timelog_template.csv", "invoices_template.csv"]:
            _csv_download_button(f"⬇️ {name}", name, _read_template(name).decode("utf-8"),
                                 key=f"dl_{name}")
    with c2:
        ready = st.session_state.project_input is not None
        if st.button("➡ Continue →", type="primary", use_container_width=True,
                     disabled=not ready, key="btn_continue"):
            _nav("review", 2)
    if not ready:
        st.caption("Upload, paste, or fill in your project data to continue.")


def _input_upload_tab():
    st.markdown("#### Upload files")
    contract_file = st.file_uploader(
        "Contract * (.txt / .pdf / .docx)",
        type=["txt", "pdf", "docx"],
        key="up_contract",
    )
    messages_file = st.file_uploader(
        "Client messages * (.csv / .txt)",
        type=["csv", "txt"],
        key="up_messages",
    )
    timelog_file = st.file_uploader(
        "Time log (optional) (.csv)",
        type=["csv"],
        key="up_timelog",
    )
    invoices_file = st.file_uploader(
        "Invoices (optional) (.csv / .xlsx)",
        type=["csv", "xlsx"],
        key="up_invoices",
    )

    with st.expander("Profile (hourly rate, tone, late-fee policy)", expanded=True):
        col1, col2, col3 = st.columns(3)
        with col1:
            rate = st.number_input("Hourly rate ($)", min_value=0.0, value=75.0, step=5.0, key="up_rate")
        with col2:
            tone = st.selectbox("Tone", ["professional", "friendly"], index=0, key="up_tone")
        with col3:
            late_fee = st.number_input("Late fee %", min_value=0.0, max_value=100.0, value=5.0, step=1.0, key="up_late_fee")

    if st.button("Load uploaded files", type="primary", key="btn_load_upload"):
        if not contract_file or not messages_file:
            st.error("Contract and client messages are required.")
            return
        try:
            contract_result = load_contract(contract_file)
            contract_text = contract_result.text
            for w in contract_result.warnings:
                st.warning(w)

            raw_msgs = messages_file.read().decode("utf-8")
            chat = parse_chat(raw_msgs, format="auto")
            for w in chat.warnings:
                st.warning(w)

            invoices = []
            if invoices_file is not None:
                tbl = load_table(invoices_file.getvalue(), expected="invoices")
                issues = validate_table_result(tbl, expected="invoices")
                for iss in issues:
                    if iss.level == "error":
                        st.error(iss.message)
                    else:
                        st.warning(iss.message)
                invoices = tbl.rows

            timelog = []
            if timelog_file is not None:
                tbl = load_table(timelog_file.getvalue(), expected="timelog")
                timelog = tbl.rows

            profile = Profile(
                client_name="Client",
                freelancer_name="The freelancer",
                hourly_rate=rate,
                tone=tone,
                late_fee_percent=late_fee,
            )

            st.session_state.project_input = ProjectInput(
                name=contract_file.name,
                contract_text=contract_text,
                messages=chat.messages,
                invoices=invoices,
                timelog=timelog,
                profile=profile,
                source="upload",
            )
            st.session_state.validation = None
            st.session_state.summary = None
            st.session_state.run_events = []
            st.success("Files loaded. Review them on the next step.")
        except Exception as exc:  # noqa: BLE001
            st.error(f"Failed to load files: {exc}")


def _input_paste_tab():
    st.markdown("#### Paste text")
    contract_text = st.text_area(
        "Contract text *",
        height=220,
        placeholder="Paste your contract here...",
        key="paste_contract",
    )
    messages_text = st.text_area(
        "Client messages *",
        height=220,
        placeholder="Paste your chat / email conversation here...",
        key="paste_messages",
    )
    msg_format = st.selectbox(
        "Message format",
        ["auto", "CSV (date,sender,text)", "WhatsApp export", "Plain text"],
        index=0,
        key="paste_format",
    )

    with st.expander("Profile", expanded=True):
        col1, col2 = st.columns(2)
        with col1:
            rate = st.number_input("Hourly rate ($)", min_value=0.0, value=75.0, step=5.0, key="paste_rate")
        with col2:
            tone = st.selectbox("Tone", ["professional", "friendly"], index=0, key="paste_tone")

    if st.button("Load pasted text", type="primary", key="btn_load_paste"):
        if not contract_text.strip() or not messages_text.strip():
            st.error("Contract and messages are required.")
            return
        fmt_map = {
            "auto": "auto",
            "CSV (date,sender,text)": "csv",
            "WhatsApp export": "whatsapp",
            "Plain text": "plain",
        }
        try:
            contract_result = load_contract_text(contract_text)
            for w in contract_result.warnings:
                st.warning(w)

            chat = parse_chat(messages_text, format=fmt_map[msg_format])
            for w in chat.warnings:
                st.warning(w)

            profile = Profile(
                client_name="Client",
                freelancer_name="The freelancer",
                hourly_rate=rate,
                tone=tone,
            )

            st.session_state.project_input = ProjectInput(
                name="Pasted input",
                contract_text=contract_text,
                messages=chat.messages,
                invoices=[],
                timelog=[],
                profile=profile,
                source="paste",
            )
            st.session_state.validation = None
            st.session_state.summary = None
            st.session_state.run_events = []
            st.success("Text loaded. Review it on the next step.")
        except Exception as exc:  # noqa: BLE001
            st.error(f"Failed to parse text: {exc}")


def _input_form_tab():
    st.markdown("#### Guided form")
    st.info("Enter your project details step by step. No files required.")

    client_name = st.text_input("Client name", value="Client", key="form_client")
    freelancer_name = st.text_input("Your name / business", value="The freelancer", key="form_me")
    rate = st.number_input("Hourly rate ($)", min_value=0.0, value=75.0, step=5.0, key="form_rate")
    tone = st.selectbox("Message tone", ["professional", "friendly"], index=0, key="form_tone")
    late_fee = st.number_input("Late fee %", min_value=0.0, max_value=100.0, value=5.0, step=1.0, key="form_late")

    contract_text = st.text_area(
        "Contract terms (deliverables, payment, revisions, etc.) *",
        height=200,
        key="form_contract",
    )
    messages_text = st.text_area(
        "Client requests (one per line) *",
        height=200,
        placeholder="Can you add a Careers page?\nCan we do one more revision?\nPlease integrate our CRM",
        key="form_messages",
    )

    if st.button("Load form", type="primary", key="btn_load_form"):
        if not contract_text.strip() or not messages_text.strip():
            st.error("Contract terms and client requests are required.")
            return
        chat = parse_chat(messages_text, format="plain")
        profile = Profile(
            client_name=client_name or "Client",
            freelancer_name=freelancer_name or "The freelancer",
            hourly_rate=rate,
            tone=tone,
            late_fee_percent=late_fee,
        )
        st.session_state.project_input = ProjectInput(
            name="Guided form input",
            contract_text=contract_text,
            messages=chat.messages,
            invoices=[],
            timelog=[],
            profile=profile,
            source="form",
        )
        st.session_state.validation = None
        st.session_state.summary = None
        st.session_state.run_events = []
        st.success("Form loaded. Review it on the next step.")


# --------------------------------------------------------------------------- #
# Screen C — Review (Step 2)
# --------------------------------------------------------------------------- #
def screen_review():
    _progress_stepper()
    st.markdown("### Step 2 of 4 — Review your data")
    project = st.session_state.project_input
    if not project:
        st.error("No project loaded. Go back to Step 1.")
        if st.button("← Input", key="rev_no_project_back"):
            _nav("input", 1)
        return

    c1, c2 = st.columns([2, 1])

    with c1:
        st.subheader("Data preview")
        st.markdown(f"**Contract:** {len(project.contract_text)} characters")
        st.caption(project.contract_text[:300] + ("…" if len(project.contract_text) > 300 else ""))

        if project.messages:
            st.markdown(f"**Client messages:** {len(project.messages)}")
            preview = [{"date": m.date, "sender": m.sender.value, "text": m.text[:80]} for m in project.messages[:10]]
            st.dataframe(preview, use_container_width=True, hide_index=True)
        else:
            st.info("No messages — scope analysis will be skipped.")

        if project.invoices:
            st.markdown(f"**Invoices:** {len(project.invoices)}")
            st.dataframe(project.invoices, use_container_width=True, hide_index=True)
        else:
            st.info("No invoices — collections analysis will be skipped.")

    with c2:
        st.subheader("Validation")
        if st.session_state.validation is None:
            st.session_state.validation = validate_project(
                contract_text=project.contract_text,
                messages=project.messages,
                invoices=[{
                    "invoice_id": i.get("invoice_id", ""),
                    "amount": i.get("amount", 0),
                    "currency": i.get("currency", "USD"),
                    "issued": i.get("issued", ""),
                    "due": i.get("due", ""),
                    "paid_date": i.get("paid_date", ""),
                    "status": i.get("status", "open"),
                } for i in project.invoices],
                timelog=project.timelog,
                profile=project.profile,
            )
        rep = st.session_state.validation
        if rep.can_run:
            st.success("✅ Ready to run")
        else:
            st.error("❌ Fix errors before running")
        for w in rep.warnings:
            st.warning(w.message)
        for e in rep.errors:
            st.error(e.message)
        if rep.skipped_modules:
            st.info("Skipped modules: " + ", ".join(rep.skipped_modules))

    st.markdown("---")
    st.subheader("Estimate before you run")
    msg_count = len(project.messages)
    est_cost = "low" if msg_count < 100 else "medium"
    est_time = "~30s" if msg_count < 100 else "~2 minutes"
    st.markdown(
        f"**~{msg_count} messages, ~{len(project.contract_text)} contract words.** "
        f"Estimated cost: `{est_cost}`. Estimated time: `{est_time}`."
    )
    c1, c2 = st.columns(2)
    with c1:
        if st.button("← Back", use_container_width=True, key="rev_back"):
            _nav("input", 1)
    with c2:
        can_run = st.session_state.validation and st.session_state.validation.can_run
        if st.button("▶ Run analysis →", type="primary", use_container_width=True,
                     disabled=not can_run, key="rev_run"):
            _nav("analysis", 3)

# --------------------------------------------------------------------------- #
# Screen D — Analysis (Step 3)
# --------------------------------------------------------------------------- #
def screen_analysis():
    _progress_stepper()
    st.markdown("### Step 3 of 4 — Analysis in progress")
    project = st.session_state.project_input

    feed = st.container()
    progress = st.progress(0)
    cancel = st.button("⏹ Cancel", key="btn_cancel")

    events: list[dict] = []

    def progress_callback(event: dict):
        events.append(event)
        # Redraw feed
        with feed:
            for ev in events:
                status = ev["status"]
                icon = {"running": "⏳", "done": "✅", "skipped": "⏭️", "error": "❌"}.get(status, "•")
                st.markdown(f"{icon} **{ev['message']}**")
                if ev.get("detail"):
                    st.caption(str(ev["detail"]))
        progress.progress(min(len(events) / 8, 1.0))

    if cancel:
        st.warning("Run cancelled.")
        if st.button("← Back to input", key="an_cancel_back"):
            _nav("input", 1)
        return

    if st.session_state.summary is None:
        with st.spinner("Analyzing…"):
            try:
                summary = run_analysis(
                    project,
                    mode="deterministic",
                    progress_callback=progress_callback,
                )
                st.session_state.summary = summary
                st.session_state.run_events = events
            except Exception as exc:  # noqa: BLE001
                st.error(f"Analysis failed: {exc}")
                if st.button("← Back", key="an_err_back"):
                    _nav("review", 2)
                return
    else:
        # Replay events
        with feed:
            for ev in st.session_state.run_events:
                icon = {"running": "⏳", "done": "✅", "skipped": "⏭️", "error": "❌"}.get(ev["status"], "•")
                st.markdown(f"{icon} **{ev['message']}**")
        progress.progress(1.0)

    summary = st.session_state.summary
    if summary and summary.get("ok"):
        st.success("Analysis complete.")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("← Back", use_container_width=True, key="an_back"):
                _nav("review", 2)
        with c2:
            if st.button("View report →", type="primary", use_container_width=True,
                         key="an_view_report"):
                _nav("report", 4)
    elif summary:
        st.error(summary.get("error", "Analysis failed."))
        if st.button("← Back", key="an_fail_back"):
            _nav("review", 2)

# --------------------------------------------------------------------------- #
# Screen E — Results (Step 4)
# --------------------------------------------------------------------------- #
def screen_report():
    _progress_stepper()
    st.markdown("### Step 4 of 4 — Revenue Protection Report")
    summary = st.session_state.summary
    project = st.session_state.project_input
    if not summary or not project:
        st.error("No results available.")
        if st.button("← Input", key="rep_no_results_back"):
            _nav("input", 1)
        return

    # KPI cards
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1: _kpi_card("Money at risk", f"${summary['money_at_risk']:,.2f}")
    with k2: _kpi_card("Recoverable", f"${summary['money_recoverable']:,.2f}")
    with k3: _kpi_card("Out-of-scope requests", str(summary["scope_creep_count"]))
    with k4: _kpi_card("Contract risk", f'{summary["risk_score"]}/100')
    with k5: _kpi_card("Overdue invoices", str(summary["overdue_invoices"]))

    st.markdown("---")
    tabs = st.tabs(["Summary", "Contract", "Scope log", "Change orders", "Collections", "Supervisor notes"])

    with tabs[0]:
        st.markdown(summary["report"][:2000])
        with st.expander("Read full report"):
            st.markdown(summary["report"])

    with tabs[1]:
        st.subheader("Contract risk review")
        st.write(f"Risk score: **{summary['risk_score']}/100** ({summary['risk_level']})")
        missing = summary.get("missing_protections", [])
        if missing:
            st.write("Missing protections: " + ", ".join(missing))
        else:
            st.write("No major protections missing.")

    with tabs[2]:
        st.subheader("Scope-creep log")
        if summary.get("change_order_drafts"):
            for idx, cd in enumerate(summary["change_order_drafts"]):
                c1, c2, c3, c4 = st.columns([3, 1.5, 1.5, 2])
                with c1:
                    st.write(cd["request"][:100])
                with c2:
                    _chip(cd.get("clause", "deliverables"), "out")
                with c3:
                    st.write(f"{cd['hours']} h")
                with c4:
                    st.write(f"${cd['price']['total_price']:,.2f}")
                with st.expander("View evidence message", key=f"exp_ev_{idx}"):
                    st.write(cd["request"])
        else:
            st.info("No out-of-scope requests found.")

    with tabs[3]:
        st.subheader("Ready-to-send change-order drafts")
        if summary.get("change_order_drafts"):
            for idx, cd in enumerate(summary["change_order_drafts"]):
                with st.container():
                    st.markdown(f"**{cd['request'][:80]}**")
                    st.caption(f"Clause: {cd.get('clause')} | ${cd['price']['total_price']:,.2f}")
                    st.markdown("```markdown\n" + cd["draft"] + "\n```")
                    b1, b2, b3 = st.columns(3)
                    with b1:
                        st.button("📋 Copy", key=f"copy_co_{idx}_{cd['request'][:15]}")
                    with b2:
                        st.button("✏️ Edit", key=f"edit_co_{idx}_{cd['request'][:15]}")
                    with b3:
                        st.button("🔄 Regenerate tone", key=f"regen_co_{idx}_{cd['request'][:15]}")
        else:
            st.info("No change orders required.")

    with tabs[4]:
        st.subheader("Collections plan")
        if summary.get("reminder_drafts"):
            for idx, rd in enumerate(summary["reminder_drafts"]):
                with st.container():
                    c1, c2, c3 = st.columns([2, 1, 2])
                    with c1:
                        st.write(f"Invoice {rd['invoice']} — {rd['stage'].title()}")
                    with c2:
                        _chip(rd["stage"], "amb" if rd["stage"] == "final" else ("out" if rd["stage"] == "firm" else "in"))
                    with c3:
                        st.write(f"${rd['amount']} | ${_money(rd.get('late_fee') or 0):,.2f} late fee")
                    st.markdown("```markdown\n" + rd["draft"] + "\n```")
                    b1, b2 = st.columns(2)
                    with b1:
                        st.button("📋 Copy", key=f"copy_rem_{idx}_{rd['invoice']}")
                    with b2:
                        st.button("✏️ Edit", key=f"edit_rem_{idx}_{rd['invoice']}")
        else:
            st.info("No overdue invoices at this run date.")

    with tabs[5]:
        st.subheader("Supervisor review notes")
        if summary.get("review_notes"):
            for i, note in enumerate(summary["review_notes"], 1):
                st.warning(f"**{i}. {note['rule']}** — {note['action']}")
        else:
            st.info("No rejections — all worker output passed review.")

    st.markdown("---")
    st.subheader("Export")
    e1, e2, e3 = st.columns(3)
    report_text = summary["report"]
    with e1:
        st.download_button("⬇️ Markdown", data=report_text,
                           file_name=f"report_{project.name}.md", mime="text/markdown",
                           key="btn_dl_md")
    with e2:
        # CSV of scope log
        csv_lines = ["request,clause,hours,price"]
        for cd in summary.get("change_order_drafts", []):
            csv_lines.append(f"{cd['request']},{cd.get('clause','')},{cd['hours']},{cd['price']['total_price']}")
        st.download_button("⬇️ CSV", data="\n".join(csv_lines),
                           file_name=f"scope_log_{project.name}.csv", mime="text/csv",
                           key="btn_dl_csv")
    with e3:
        st.button("⬇️ PDF", disabled=True, help="PDF export coming in v1.2", key="btn_dl_pdf")

    st.markdown("""
    <div class="disclaimer">
      Automated analysis. Not legal advice. Review every draft before sending.
      ScopeGuard never sends anything automatically.
    </div>
    """, unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        if st.button("← Back to review", use_container_width=True, key="rep_back"):
            _nav("review", 2)
    with c2:
        if st.button("🆕 New analysis", type="primary", use_container_width=True,
                     key="rep_new"):
            for k in list(st.session_state.keys()):
                del st.session_state[k]
            _init_state()
            _nav("landing", 1)


def _money(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------- #
# Sidebar & router
# --------------------------------------------------------------------------- #
def sidebar():
    with st.sidebar:
        st.markdown("### 🛡️ ScopeGuard")
        st.caption("v1.1 — Revenue Protection")
        st.markdown("---")
        if st.button("🏠 Home", use_container_width=True, key="sb_home"):
            _nav("landing", 1)
        if st.button("🆕 New analysis", use_container_width=True, key="sb_new"):
            _nav("input", 1)
        if st.button("📦 Sample project", use_container_width=True, key="sb_sample"):
            _load_sample()
            _nav("input", 1)
        if st.button("🕒 Past runs", use_container_width=True, key="sb_past"):
            st.info("Past runs coming in v1.2 (data/user_runs/)")
        st.markdown("---")
        if st.button("❓ Help", use_container_width=True, key="sb_help"):
            st.info("Upload a contract + messages, then run. Read-only — nothing is sent automatically.")


def main():
    sidebar()
    screen = st.session_state.screen
    if screen == "landing":
        screen_landing()
    elif screen == "input":
        screen_input()
    elif screen == "review":
        screen_review()
    elif screen == "analysis":
        screen_analysis()
    elif screen == "report":
        screen_report()
    else:
        screen_landing()


if __name__ == "__main__":
    main()
