# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

import pytest
from fastapi.testclient import TestClient

from ephemeris_core.main import app


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("CORE_API_KEY", "test-key")
    monkeypatch.setenv("AGPL_SOURCE_URL", "https://example.org/source")


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def auth() -> dict[str, str]:
    return {"Authorization": "Bearer test-key"}
