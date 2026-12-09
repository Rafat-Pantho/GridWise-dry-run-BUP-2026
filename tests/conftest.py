from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CASES_PATH = (
    ROOT / "sample_cases" / "BUP_CSE_FEST_2026_Preli_Public_Sample_Cases.json"
)


@pytest.fixture(scope="session")
def sample_cases() -> list[dict[str, Any]]:
    return json.loads(SAMPLE_CASES_PATH.read_text(encoding="utf-8"))["cases"]


@pytest.fixture
def sample_case(sample_cases: list[dict[str, Any]]) -> dict[str, Any]:
    return deepcopy(sample_cases[0])


@pytest.fixture
def valid_request_payload(sample_case: dict[str, Any]) -> dict[str, Any]:
    return deepcopy(sample_case["input"])


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client
