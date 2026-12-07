"""ScopeGuard Streamlit demo app.

Run:  streamlit run app.py
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

# Make the package importable when run via `streamlit run app.py`.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import streamlit as st  # noqa: E402

from scopeguard.main import (  # noqa: E402
    DEFAULT_RUN_DATE,
    load_project,
    run_deterministic,
)

st.set_page_config(page_title="ScopeGuard", page_icon="🛡️", layout="wide")

st.title("🛡️ ScopeGuard")
st.caption(
    "Hierarchical multi-agent revenue protection for freelancers and micro-agencies. "
    "Deterministic mode runs with no API key."
)

PROJECTS_DIR = Path("data/projects")
projects = sorted(
    [d.name for d in PROJECTS_DIR.iterdir() if d.is_dir()]
    if PROJECTS_DIR.exists()
    else []
)

with st.sidebar:
    st.header("Project")
    project = st.selectbox("Synthetic project", projects) if projects else None
    run_date = st.date_input("Reference date (for overdue calcs)")
    st.divider()
    st.header("About")
    st.write(
        "ScopeGuard compares the contract, client messages, time logs and invoices, "
        "then produces a supervisor-approved Revenue Protection Report."
    )

if not project:
    st.warning("No synthetic projects found in data/projects/.")
    st.stop()

project_dir = PROJECTS_DIR / project

with st.expander("Preview inputs", expanded=False):
    for fname in ["contract.txt", "messages.csv", "timelog.csv", "invoices.csv", "profile.yaml"]:
        path = project_dir / fname
        if path.exists():
            st.subheader(fname)
            st.code(path.read_text(encoding="utf-8")[:2000])

if st.button("Run revenue protection review", type="primary"):
    with st.spinner("Running T1–T6 pipeline..."):
        try:
            summary = run_deterministic(
                load_project(str(project_dir)),
                run_date=run_date.isoformat(),
                output_dir=Path("outputs"),
            )
        except Exception as exc:  # noqa: BLE001
            st.error(f"Run failed: {exc}")
            st.stop()

    st.success("Review complete.")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Contract risk", f'{summary["risk_score"]}/100', summary["risk_level"])
    col2.metric("Scope-creep items", summary["scope_creep_count"])
    col3.metric("Change-order total", f"${summary['total_change_order']:,.2f}")
    col4.metric("Money at risk", f"${summary['money_at_risk']:,.2f}")

    st.subheader("Money at risk vs recoverable")
    mc1, mc2 = st.columns(2)
    mc1.metric("At risk", f"${summary['money_at_risk']:,.2f}")
    mc2.metric("Recoverable", f"${summary['money_recoverable']:,.2f}")

    st.subheader("Supervisor review notes")
    if summary["review_notes"]:
        for n in summary["review_notes"]:
            st.info(f"**{n['rule']}** — {n['action']}")
    else:
        st.write("No rejections — all worker output passed review.")

    report_path = Path(summary["report_path"])
    report_text = report_path.read_text(encoding="utf-8")
    st.subheader("Revenue Protection Report")
    st.text_area("Report", report_text, height=520)

    st.download_button(
        "Download report (Markdown)",
        data=report_text,
        file_name=f"revenue_protection_report_{project}.md",
        mime="text/markdown",
    )

    st.caption(
        "Disclaimer: This document is an automated analysis and is not legal advice. "
        "Messages are drafts for human review; ScopeGuard never sends anything automatically."
    )
