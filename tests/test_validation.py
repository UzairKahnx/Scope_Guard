"""Validation layer tests (free, no LLM)."""

from scopeguard.schemas import Message, Profile, Sender
from scopeguard.validation import validate_project


class TestValidation:
    def test_missing_contract_blocks(self):
        rep = validate_project(
            contract_text="",
            messages=[Message(date="2024-01-01", sender=Sender.CLIENT, text="Hi")],
            invoices=[],
            timelog=[],
        )
        assert rep.can_run is False
        assert any(e.field == "contract" for e in rep.errors)

    def test_short_contract_warns(self):
        rep = validate_project(
            contract_text="Hi",
            messages=[],
            invoices=[],
            timelog=[],
        )
        assert any(w.field == "contract" for w in rep.warnings)

    def test_no_messages_skips_scope(self):
        rep = validate_project(
            contract_text="A full contract here with deliverables and payment terms.",
            messages=[],
            invoices=[],
            timelog=[],
        )
        assert "scope" in rep.skipped_modules

    def test_negative_invoice_amount_errors(self):
        rep = validate_project(
            contract_text="A full contract here with deliverables and payment terms.",
            messages=[],
            invoices=[{"invoice_id": "INV-1", "amount": -100, "due": "2024-01-12"}],
            timelog=[],
        )
        assert rep.can_run is False
        assert any("greater than 0" in e.message for e in rep.errors)

    def test_bad_date_errors(self):
        rep = validate_project(
            contract_text="A full contract here with deliverables and payment terms.",
            messages=[],
            invoices=[{"invoice_id": "INV-1", "amount": 100, "due": "31/02/2026"}],
            timelog=[],
        )
        assert rep.can_run is False
        assert any("unreadable date" in e.message for e in rep.errors)

    def test_valid_project_passes(self):
        rep = validate_project(
            contract_text=(
                "This is a full freelance contract with deliverables including website design, "
                "payment terms of net 15, two rounds of revisions, intellectual property transfer, "
                "and termination clauses. It is long enough to pass the short-contract check."
            ),
            messages=[Message(date="2024-01-01", sender=Sender.CLIENT, text="Can you add X?")],
            invoices=[{"invoice_id": "INV-1", "amount": 100, "due": "2024-01-12"}],
            timelog=[],
            profile=Profile(hourly_rate=75),
        )
        assert rep.can_run is True
        assert rep.issue_count == 0
