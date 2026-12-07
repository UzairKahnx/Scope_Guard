"""Unit tests for the client communications tools (deterministic)."""

import json
import os

from scopeguard.tools import ToneCheckTool, LoadTemplateTool


class TestToneCheck:
    def test_polite_passes(self):
        out = json.loads(
            ToneCheckTool().run(
                "Hi Acme Co., this is a friendly reminder that invoice INV-002 "
                "is due soon. Thanks, Lane"
            )
        )
        assert out["passes"] is True
        assert "aggressive" not in out["flags"]

    def test_aggressive_flagged(self):
        out = json.loads(
            ToneCheckTool().run(
                "Pay immediately or we will escalate and take legal action."
            )
        )
        assert out["passes"] is False
        assert "aggressive" in out["flags"]

    def test_tone_score_range(self):
        out = json.loads(ToneCheckTool().run("Hello there"))
        assert 0 <= out["tone_score"] <= 100


class TestLoadTemplate:
    def test_loads_known_stage(self):
        out = LoadTemplateTool().run(stage="firm")
        assert "Firm payment reminder" in out
        assert "{invoice_id}" in out

    def test_loads_change_order(self):
        out = LoadTemplateTool().run(stage="change_order")
        assert "Change order" in out

    def test_unknown_stage_falls_back_to_friendly(self):
        out = LoadTemplateTool().run(stage="nonexistent")
        assert "Friendly payment reminder" in out

    def test_templates_dir_exists(self):
        from scopeguard.tools.comms_tools import TEMPLATES_DIR

        assert os.path.isdir(TEMPLATES_DIR)

