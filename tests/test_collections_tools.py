"""Unit tests for the collections tools (deterministic)."""

import json

from scopeguard.tools import (
    CheckInvoiceStatusTool,
    ComputeOverdueTool,
    NextReminderStageTool,
)


class TestCheckInvoiceStatus:
    def test_project_01_statuses(self):
        csv_text = (
            "invoice_id,amount,issued,due,paid_date,status\n"
            "INV-001,1500,2024-01-05,2024-01-12,2024-01-10,paid\n"
            "INV-002,1500,2024-01-15,2024-01-22,,overdue\n"
            "INV-003,500,2024-02-01,2024-02-08,,open\n"
        )
        out = json.loads(
            CheckInvoiceStatusTool().run(invoices_csv=csv_text, run_date="2024-02-12")
        )
        inv = {i["invoice_id"]: i for i in out["invoices"]}
        assert inv["INV-001"]["status"] == "paid"
        assert inv["INV-001"]["days_overdue"] == 0
        assert inv["INV-002"]["days_overdue"] == 21
        assert inv["INV-002"]["reminder_stage"] == "firm"
        assert inv["INV-003"]["days_overdue"] == 4
        assert inv["INV-003"]["reminder_stage"] == "friendly"

    def test_60_days_late_escalates_to_final(self):
        csv_text = "invoice_id,amount,issued,due,paid_date,status\nINV-01,100,2024-01-01,2024-01-01,,open\n"
        out = json.loads(
            CheckInvoiceStatusTool().run(invoices_csv=csv_text, run_date="2024-03-01")
        )
        assert out["invoices"][0]["reminder_stage"] == "final"


class TestComputeOverdue:
    def test_days_overdue(self):
        out = json.loads(
            ComputeOverdueTool().run(due_date="2024-01-22", today="2024-02-12")
        )
        assert out["days_overdue"] == 21

    def test_past_due_is_zero(self):
        out = json.loads(
            ComputeOverdueTool().run(due_date="2024-03-01", today="2024-02-12")
        )
        assert out["days_overdue"] == 0


class TestNextReminderStage:
    def test_ladder(self):
        cases = [(3, "friendly"), (21, "firm"), (45, "final")]
        for days, stage in cases:
            out = json.loads(NextReminderStageTool().run({"days_overdue": days}))
            assert out["stage"] == stage, days
