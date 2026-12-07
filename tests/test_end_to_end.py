"""End-to-end test: full deterministic run on a synthetic project."""

import os

from scopeguard.main import run_deterministic, load_project


def test_end_to_end_project_01_produces_complete_report():
    summary = run_deterministic(load_project("data/projects/project_01"))
    report = summary["report"]

    # All six required sections present (section 5.2 of the plan).
    for section in [
        "## 1. Executive summary",
        "## 2. Contract risk review and recommended clause fixes",
        "## 3. Scope-creep log",
        "## 4. Ready-to-send change-order drafts",
        "## 5. Collections plan with reminder drafts by stage",
        "## 6. Supervisor review notes",
    ]:
        assert section in report, f"missing section: {section}"

    # Mandatory disclaimer.
    assert "not legal advice" in report
    assert "never sends anything automatically" in report

    # Demo-scenario expectations (section 12 of the plan).
    assert summary["risk_score"] == 62
    assert summary["scope_creep_count"] >= 1
    assert summary["overdue_invoices"] >= 1
    assert summary["money_at_risk"] > 0
    assert summary["rejections"] >= 1  # supervisor review loop demonstrated

    # Report written to disk.
    assert os.path.exists(summary["report_path"])
    assert os.path.getsize(summary["report_path"]) > 0
