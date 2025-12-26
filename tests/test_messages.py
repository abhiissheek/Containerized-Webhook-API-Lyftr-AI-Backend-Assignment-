"""Tests for messages endpoint."""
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
            "text": "First message"
        },
        {
            "message_id": "m2",
            "from": "+919876543210",
            "to": "+14155550100",
            "ts": "2025-01-15T10:00:00Z",
            "text": "Second message"
        },
        {
            "message_id": "m3",
            "from": "+911234567890",
            "to": "+14155550100",
            "ts": "2025-01-15T11:00:00Z",
            "text": "Third message"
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


def test_messages_list(setup_test_data):
    """Test basic messages listing."""
    response = client.get("/messages")
    
    assert response.status_code == 200
    data = response.json()
    assert "data" in data
    assert "total" in data
    assert "limit" in data
    assert "offset" in data
    assert len(data["data"]) > 0


def test_messages_pagination(setup_test_data):
    """Test messages pagination."""
    response = client.get("/messages?limit=2&offset=0")
    
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 2
    assert data["limit"] == 2
    assert data["offset"] == 0


def test_messages_filter_by_from(setup_test_data):
    """Test filtering messages by from."""
    response = client.get("/messages?from=+919876543210")
    
    assert response.status_code == 200
    data = response.json()
    for msg in data["data"]:
        assert msg["from"] == "+919876543210"


def test_messages_filter_by_since(setup_test_data):
    """Test filtering messages by since timestamp."""
    response = client.get("/messages?since=2025-01-15T10:00:00Z")
    
    assert response.status_code == 200
    data = response.json()
    for msg in data["data"]:
        assert msg["ts"] >= "2025-01-15T10:00:00Z"


def test_messages_search_text(setup_test_data):
    """Test text search in messages."""
    response = client.get("/messages?q=Second")
    
    assert response.status_code == 200
    data = response.json()
    assert any("Second" in msg.get("text", "") for msg in data["data"])


def test_messages_ordering(setup_test_data):
    """Test messages are ordered by ts ASC, message_id ASC."""
    response = client.get("/messages")
    
    assert response.status_code == 200
    data = response.json()
    messages = data["data"]
    
    if len(messages) > 1:
        for i in range(len(messages) - 1):
            assert messages[i]["ts"] <= messages[i + 1]["ts"]
            if messages[i]["ts"] == messages[i + 1]["ts"]:
                assert messages[i]["message_id"] <= messages[i + 1]["message_id"]

