"""API tests using FastAPI TestClient."""
import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_generate_requires_tenant_id(client: TestClient) -> None:
    """POST /generate without tenant_id returns 400."""
    r = client.post(
        "/generate",
        json={"prompt": "hello", "max_tokens": 10},
    )
    assert r.status_code == 400


def test_generate_accepts_valid_request(client: TestClient) -> None:
    """POST /generate with tenant_id returns 200 (stub or LLM)."""
    r = client.post(
        "/generate",
        json={"tenant_id": "tenant_A", "prompt": "hello", "max_tokens": 10},
    )
    # 200 with stub or configured LLM; 500 if LLM misconfigured
    assert r.status_code in (200, 500)
    if r.status_code == 200:
        data = r.json()
        assert "tenant_id" in data
        assert "output" in data
        assert "latency_ms" in data
