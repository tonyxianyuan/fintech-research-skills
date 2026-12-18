"""Shared pytest fixtures."""
from __future__ import annotations

import json

import pytest

ENVELOPE_KEYS = {"calculation", "inputs", "result", "units", "formula", "assumptions"}


@pytest.fixture
def envelope_check():
    """Validate the standard result envelope contract."""

    def check(envelope: dict, name: str | None = None) -> dict:
        assert isinstance(envelope, dict)
        assert ENVELOPE_KEYS <= set(envelope), f"missing keys: {ENVELOPE_KEYS - set(envelope)}"
        if name is not None:
            assert envelope["calculation"] == name
        assert isinstance(envelope["inputs"], dict)
        assert isinstance(envelope["result"], dict) and envelope["result"]
        assert isinstance(envelope["units"], dict)
        assert isinstance(envelope["formula"], str) and envelope["formula"].strip()
        assert isinstance(envelope["assumptions"], list) and envelope["assumptions"]
        assert all(isinstance(item, str) and item for item in envelope["assumptions"])
        for key in envelope["result"]:
            assert key in envelope["units"], f"result key '{key}' has no unit"
        json.dumps(envelope, allow_nan=False)
        return envelope

    return check
