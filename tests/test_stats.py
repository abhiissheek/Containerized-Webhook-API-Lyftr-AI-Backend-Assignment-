"""Tests for stats endpoint."""
import hashlib
import hmac
import json
import pytest
from fastapi.testclient import TestClient
from app.main import app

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


@pytest.fixture
def setup_test_data(webhook_secret):
    """Setup test data."""
    import os
    os.environ["WEBHOOK_SECRET"] = "testsecret"
    os.environ["DATABASE_URL"] = "sqlite:///./test.db"
    from app import config
    config.settings.WEBHOOK_SECRET = "testsecret"
    config.settings.DATABASE_URL = "sqlite:///./test.db"
    
    # Insert test messages
    messages = [
        {
            "message_id": "m1",
            "from": "+919876543210",
            "to": "+14155550100",
            "ts": "2025-01-15T09:00:00Z",
            "text": "First"
        },
        {
            "message_id": "m2",
            "from": "+919876543210",
            "to": "+14155550100",
            "ts": "2025-01-15T10:00:00Z",
            "text": "Second"
        },
        {
            "message_id": "m3",
            "from": "+911234567890",
            "to": "+14155550100",
            "ts": "2025-01-15T11:00:00Z",
            "text": "Third"
        },
    ]
    
    for msg in messages:
        body_bytes = json.dumps(msg).encode()
        signature = compute_signature(body_bytes, "testsecret")
        client.post(
            "/webhook",
            json=msg,
            headers={"X-Signature": signature}
        )
    
    yield
    
    # Cleanup
    import os
    if os.path.exists("./test.db"):
        os.remove("./test.db")


def test_stats_basic(setup_test_data):
    """Test basic stats endpoint."""
    response = client.get("/stats")
    
    assert response.status_code == 200
    data = response.json()
    
    assert "total_messages" in data
    assert "senders_count" in data
    assert "messages_per_sender" in data
    assert "first_message_ts" in data
    assert "last_message_ts" in data


def test_stats_total_messages(setup_test_data):
    """Test total_messages count."""
    response = client.get("/stats")
    data = response.json()
    
    assert data["total_messages"] == 3


def test_stats_senders_count(setup_test_data):
    """Test senders_count."""
    response = client.get("/stats")
    data = response.json()
    
    assert data["senders_count"] == 2


def test_stats_messages_per_sender(setup_test_data):
    """Test messages_per_sender aggregation."""
    response = client.get("/stats")
    data = response.json()
    
    assert len(data["messages_per_sender"]) <= 10
    total_from_senders = sum(s["count"] for s in data["messages_per_sender"])
    assert total_from_senders == data["total_messages"]


def test_stats_timestamps(setup_test_data):
    """Test first and last message timestamps."""
    response = client.get("/stats")
    data = response.json()
    
    assert data["first_message_ts"] == "2025-01-15T09:00:00Z"
    assert data["last_message_ts"] == "2025-01-15T11:00:00Z"

