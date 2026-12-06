"""Testes de caracterização (Feathers): fixam o comportamento observado da v1-coupled.

Rodam contra a aplicação no compose, sempre pela borda (BASE_URL, padrão http://localhost:8000).
Usam o /admin/reset do provider simulado (PROVIDER_URL) para partir de um estado normal.
"""

import json
import os
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
GOLDEN = Path(__file__).parent / "golden"


@pytest.fixture(scope="session")
def client():
    with httpx.Client(base_url=BASE_URL, timeout=60) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def provider_normal():
    httpx.post(f"{PROVIDER_URL}/admin/reset", timeout=10).raise_for_status()
    yield


def golden(name: str):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))
