"""Unit tests for the scope classification tools (deterministic, no LLM)."""

import json

from scopeguard.tools import ParseClientRequestsTool, MatchToDeliverablesTool


class TestParseClientRequests:
    def test_flags_client_requests_and_filters_pleasantries(self):
        csv_text = (
            "date,sender,text\n"
            "2024-01-09,Client,Please design the homepage\n"
            "2024-01-10,Client,Thanks\n"
            "2024-01-11,Freelancer,Homepage mockup sent\n"
            "2024-01-12,Client,Can you add an About page?\n"
        )
        out = json.loads(ParseClientRequestsTool().run(csv_text))
        reqs = {r["text"]: r for r in out["requests"]}
        assert reqs["Please design the homepage"]["is_request"] is True
        assert reqs["Thanks"]["is_request"] is False
        assert reqs["Homepage mockup sent"]["is_request"] is False
        assert reqs["Can you add an About page?"]["is_request"] is True

    def test_tentative_language_is_still_a_request(self):
        csv_text = "date,sender,text\n2024-01-09,Client,Maybe add a logo later?\n"
        out = json.loads(ParseClientRequestsTool().run(csv_text))
        assert out["requests"][0]["is_request"] is True

    def test_empty_csv(self):
        out = json.loads(ParseClientRequestsTool().run("date,sender,text\n"))
        assert out["requests"] == []
        assert out["count"] == 0


class TestMatchToDeliverables:
    def test_in_scope_when_deliverable_named(self):
        out = json.loads(
            MatchToDeliverablesTool().run(
                request_text="Please design the Home page",
                deliverables='["Home","About","Services"]',
            )
        )
        assert out["label"] == "in_scope"
        assert out["matched_deliverable"] == "Home"

    def test_out_of_scope_for_uncontracted_work(self):
        out = json.loads(
            MatchToDeliverablesTool().run(
                request_text="Can you integrate our CRM?",
                deliverables='["Home","About"]',
            )
        )
        assert out["label"] == "out_of_scope"

    def test_ambiguous_for_tentative_requests(self):
        out = json.loads(
            MatchToDeliverablesTool().run(
                request_text="Maybe add a newsletter later?",
                deliverables='["Home","About"]',
            )
        )
        assert out["label"] == "ambiguous"

    def test_clause_always_deliverables(self):
        out = json.loads(
            MatchToDeliverablesTool().run(
                request_text="Do something", deliverables='[]'
            )
        )
        assert out["clause"] == "deliverables"
