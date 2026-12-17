"""Shared test safeguards for ALT."""

import os

os.environ["USE_MOCK"] = "true"

import pytest
import requests


@pytest.fixture(autouse=True)
def block_real_http(monkeypatch):
    """Prevent accidental Customs or ECOS requests; API tests patch their own response."""
    def blocked(*args, **kwargs):
        raise AssertionError("테스트에서 실제 HTTP 요청 금지")

    monkeypatch.setattr(requests, "get", blocked)
