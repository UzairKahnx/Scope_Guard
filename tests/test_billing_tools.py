"""Unit tests for the billing & pricing tools (deterministic, no LLM math)."""

import json

from scopeguard.tools import (
    EstimateExtraEffortTool,
    CalcChangeOrderPriceTool,
    CalcLateFeeTool,
)


class TestEstimateExtraEffort:
    def test_known_request_type(self):
        out = json.loads(EstimateExtraEffortTool().run("add a CRM integration"))
        assert out["request_type"] == "integration"
        assert out["estimated_hours"] == 9.0
        assert out["estimated_hours_low"] == 6
        assert out["estimated_hours_high"] == 12

    def test_unknown_request_type_defaults(self):
        out = json.loads(EstimateExtraEffortTool().run("do something strange"))
        assert out["request_type"] == "default"
        assert out["estimated_hours"] == 3.0


class TestCalcChangeOrderPrice:
    def test_itemized_price(self):
        out = json.loads(
            CalcChangeOrderPriceTool().run(
                {"hours": 4, "rate": 75, "rush": True}
            )
        )
        assert out["hours"] == 4.0
        assert out["hourly_rate"] == 75.0
        assert out["rush"] is True
        assert out["subtotal"] == 300.0
        assert out["rush_premium"] == 150.0
        assert out["total_price"] == 450.0

    def test_no_rush(self):
        out = json.loads(
            CalcChangeOrderPriceTool().run({"hours": 2, "rate": 50, "rush": False})
        )
        assert out["rush_premium"] == 0.0
        assert out["total_price"] == 100.0

    def test_deterministic_no_llm_math(self):
        a = CalcChangeOrderPriceTool().run({"hours": 3.5, "rate": 80, "rush": False})
        b = CalcChangeOrderPriceTool().run({"hours": 3.5, "rate": 80, "rush": False})
        assert json.loads(a)["total_price"] == json.loads(b)["total_price"] == 280.0


class TestCalcLateFee:
    def test_late_fee_with_grace(self):
        out = json.loads(
            CalcLateFeeTool().run(
                {
                    "amount": 1500,
                    "days_overdue": 21,
                    "policy": {"late_fee_percent": 5, "grace_days": 7},
                }
            )
        )
        # billable days = 14; fee = 1500 * 5% * 14/30 = 35
        assert out["billable_days"] == 14
        assert out["late_fee"] == 35.0

    def test_within_grace_is_zero(self):
        out = json.loads(
            CalcLateFeeTool().run(
                {"amount": 1500, "days_overdue": 5,
                 "policy": {"late_fee_percent": 5, "grace_days": 7}}
            )
        )
        assert out["late_fee"] == 0.0

    def test_bad_input_defaults_to_zero(self):
        out = json.loads(CalcLateFeeTool().run({"amount": "x", "days_overdue": "y"}))
        assert out["late_fee"] == 0.0
