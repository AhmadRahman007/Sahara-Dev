"""Tests run with meaning-based search off unless a test asks for it (dense=True, or by setting SAHARA_DENSE), so a
laptop whose sahara.db holds vectors gives the same results as one without, and no model is loaded."""

import pytest


@pytest.fixture(autouse=True)
def _dense_off_unless_asked(monkeypatch):
    monkeypatch.setenv("SAHARA_DENSE", "0")
