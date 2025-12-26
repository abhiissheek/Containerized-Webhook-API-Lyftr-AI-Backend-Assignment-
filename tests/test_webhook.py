"""Tests for webhook endpoint."""
import hashlib
import hmac
import json
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings

client = TestClient(app)


def compute_signature(body: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 signature."""
    return hmac.new(
        secret.encode(),
        body,
        hashlib.sha256
    ).hexdigest()


@pytest.fixture
def webhook_secret():
    """Set webhook secret for testing."""
    import os
    os.environ["WEBHOOK_SECRET"] = "testsecret"
    os.environ["DATABASE_URL"] = "sqlite:///./test.db"
    # Reimport to get new settings
    from app import config
    config.settings.WEBHOOK_SECRET = "testsecret"
    config.settings.DATABASE_URL = "sqlite:///./test.db"
    yield
    # Cleanup
    import os
    if os.path.exists("./test.db"):
        os.remove("./test.db")


def test_webhook_valid_signature(webhook_secret):
    """Test webhook with valid signature."""
    body = {
        "message_id": "m1",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    body_bytes = json.dumps(body).encode()
    signature = compute_signature(body_bytes, "testsecret")
    
    response = client.post(
        "/webhook",
        json=body,
        headers={"X-Signature": signature}
    )
    
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_webhook_invalid_signature(webhook_secret):
    """Test webhook with invalid signature."""
    body = {
        "message_id": "m1",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    
    response = client.post(
        "/webhook",
        json=body,
        headers={"X-Signature": "invalid"}
    )
    
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid signature"


def test_webhook_missing_signature(webhook_secret):
    """Test webhook with missing signature."""
    body = {
        "message_id": "m1",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    
    response = client.post(
        "/webhook",
        json=body
    )
    
    assert response.status_code == 401


def test_webhook_duplicate_message(webhook_secret):
    """Test webhook with duplicate message_id."""
    body = {
        "message_id": "m2",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    body_bytes = json.dumps(body).encode()
    signature = compute_signature(body_bytes, "testsecret")
    
    # First request
    response1 = client.post(
        "/webhook",
        json=body,
        headers={"X-Signature": signature}
    )
    assert response1.status_code == 200
    
    # Duplicate request
    response2 = client.post(
        "/webhook",
        json=body,
        headers={"X-Signature": signature}
    )
    assert response2.status_code == 200
    assert response2.json() == {"status": "ok"}


def test_webhook_validation_error(webhook_secret):
    """Test webhook with invalid payload."""
    body = {
        "message_id": "",  # Invalid: empty
        "from": "invalid",  # Invalid: not E.164
        "to": "+14155550100",
        "ts": "2025-01-15T10:00:00Z",
        "text": "Hello"
    }
    body_bytes = json.dumps(body).encode()
    signature = compute_signature(body_bytes, "testsecret")
    
    response = client.post(
        "/webhook",
        json=body,
        headers={"X-Signature": signature}
    )
    
    assert response.status_code == 422

