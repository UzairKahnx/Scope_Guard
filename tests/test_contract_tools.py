"""Unit tests for the contract analysis tools (deterministic, no LLM)."""

import json

from scopeguard.tools import ExtractClausesTool, ScoreContractRiskTool


def _load(tool, text):
    return json.loads(tool.run(text))


class TestExtractClauses:
    def test_finds_present_protections(self):
        text = (
            "Payment is net 15. Two revision rounds included. "
            "Intellectual property transfers on full payment. "
            "Either party may terminate with 14 days notice."
        )
        out = _load(ExtractClausesTool(), text)
        s = out["sections"]
        assert s["payment_terms"]["present"] is True
        assert s["revisions"]["present"] is True
        assert s["ip_transfer"]["present"] is True
        assert s["termination"]["present"] is True

    def test_detects_negation(self):
        text = (
            "This agreement does NOT include a change-order clause, "
            "has no late fee, and lacks a kill fee."
        )
        out = _load(ExtractClausesTool(), text)
        assert out["sections"]["change_order_clause"]["present"] is False
        assert out["sections"]["late_fee"]["present"] is False
        assert "change_order_clause" in out["missing"]
        assert "late_fee" in out["missing"]

    def test_empty_contract(self):
        out = _load(ExtractClausesTool(), "")
        assert out["total_sections"] == 8
        assert len(out["missing"]) == 8


class TestScoreContractRisk:
    def test_average_risk(self):
        clauses = {
            "sections": {
                "deliverables": {"present": True},
                "revisions": {"present": True},
                "payment_terms": {"present": True},
                "late_fee": {"present": False},
                "kill_fee": {"present": False},
                "ip_transfer": {"present": True},
                "change_order_clause": {"present": False},
                "termination": {"present": True},
            },
            "missing": ["late_fee", "kill_fee", "change_order_clause"],
        }
        out = json.loads(ScoreContractRiskTool().run(clauses))
        assert out["risk_score"] == 62
        assert out["risk_level"] == "average"
        assert set(out["missing_protections"]) == {
            "late_fee",
            "kill_fee",
            "change_order_clause",
        }

    def test_strong_risk(self):
        clauses = {"sections": {k: {"present": True} for k in [
            "deliverables", "revisions", "payment_terms", "late_fee",
            "kill_fee", "ip_transfer", "change_order_clause", "termination",
        ]}, "missing": []}
        out = json.loads(ScoreContractRiskTool().run(clauses))
        assert out["risk_score"] == 100
        assert out["risk_level"] == "strong"

    def test_weak_risk(self):
        out = json.loads(ScoreContractRiskTool().run("{}"))
        assert out["risk_score"] == 0
        assert out["risk_level"] == "weak"

    def test_accepts_dict_and_json_string(self):
        obj = {"sections": {"deliverables": {"present": True}}, "missing": ["x"]}
        a = ScoreContractRiskTool().run(obj)
        b = ScoreContractRiskTool().run(json.dumps(obj))
        assert json.loads(a)["risk_score"] == json.loads(b)["risk_score"]
