# Lyftr AI - Backend Assignment

A production-style FastAPI service for ingesting and managing WhatsApp-like messages with HMAC signature verification, pagination, filtering, and analytics.

## Features

- **POST /webhook** - Ingest messages with HMAC-SHA256 signature verification
- **GET /messages** - Paginated and filterable message listing
- **GET /stats** - Message analytics and statistics
- **GET /health/live** - Liveness probe
- **GET /health/ready** - Readiness probe (checks DB and WEBHOOK_SECRET)
- **GET /metrics** - Prometheus-style metrics endpoint
- Structured JSON logging with request IDs
- Idempotent message ingestion (duplicate message_id handling)
- SQLite database with Docker volume persistence

## Quick Start

### Prerequisites

- Docker and Docker Compose
- Make (optional, for convenience commands)

### Running the Service

1. **Set environment variables:**
   ```bash
   export WEBHOOK_SECRET="your-secret-key"
   export DATABASE_URL="sqlite:////data/app.db"
   export LOG_LEVEL="INFO"
   ```

2. **Start the service:**
   ```bash
   make up
   # or: docker compose up -d --build
   ```

3. **Check health:**
   ```bash
   curl http://localhost:8000/health/live
   curl http://localhost:8000/health/ready
   ```

4. **Stop the service:**
   ```bash
   make down
   ```

## API Endpoints

### POST /webhook

Ingest inbound WhatsApp-like messages with HMAC signature verification.

**Request:**
```bash
BODY='{"message_id":"m1","from":"+919876543210","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"Hello"}'
SIG=$(echo -n "$BODY" | openssl dgst -sha256 -hmac "$WEBHOOK_SECRET" | cut -d' ' -f2)

curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG" \
  -d "$BODY"
```

**Response (200 OK):**
```json
{"status": "ok"}
```

**Error Responses:**
- `401` - Invalid or missing signature
- `422` - Validation error (invalid payload format)

**Features:**
- HMAC-SHA256 signature verification using `WEBHOOK_SECRET`
- Idempotent: duplicate `message_id` returns 200 without creating duplicate records
- Validates E.164 phone number format, ISO-8601 timestamps, and message length

### GET /messages

List stored messages with pagination and filtering.

**Query Parameters:**
- `limit` (int, 1-100, default: 50) - Number of messages per page
- `offset` (int, min: 0, default: 0) - Pagination offset
- `from` (string, optional) - Filter by sender phone number (exact match)
- `since` (string, optional) - Filter by timestamp (ISO-8601 UTC, returns messages with `ts >= since`)
- `q` (string, optional) - Free-text search in message text (case-insensitive substring match)

**Example:**
```bash
# Basic listing
curl "http://localhost:8000/messages"

# With pagination
curl "http://localhost:8000/messages?limit=10&offset=0"

# Filter by sender
curl "http://localhost:8000/messages?from=+919876543210"

# Filter by timestamp
curl "http://localhost:8000/messages?since=2025-01-15T10:00:00Z"

# Text search
curl "http://localhost:8000/messages?q=Hello"
```

**Response:**
```json
{
  "data": [
    {
      "message_id": "m1",
      "from": "+919876543210",
      "to": "+14155550100",
      "ts": "2025-01-15T10:00:00Z",
      "text": "Hello"
    }
  ],
  "total": 100,
  "limit": 50,
  "offset": 0
}
```

**Ordering:** Messages are ordered by `ts ASC, message_id ASC` (deterministic ordering).

### GET /stats

Get message analytics and statistics.

**Example:**
```bash
curl http://localhost:8000/stats
```

**Response:**
```json
{
  "total_messages": 123,
  "senders_count": 10,
  "messages_per_sender": [
    {"from": "+919876543210", "count": 50},
    {"from": "+911234567890", "count": 30}
  ],
  "first_message_ts": "2025-01-10T09:00:00Z",
  "last_message_ts": "2025-01-15T10:00:00Z"
}
```

**Notes:**
- `messages_per_sender` shows top 10 senders sorted by count (descending)
- `first_message_ts` and `last_message_ts` are `null` if no messages exist

### GET /health/live

Liveness probe - always returns 200 once the app is running.

### GET /health/ready

Readiness probe - returns 200 only if:
- Database is accessible and schema is applied
- `WEBHOOK_SECRET` is set

Returns 503 if not ready.

### GET /metrics

Prometheus-style metrics endpoint.

**Example:**
```bash
curl http://localhost:8000/metrics
```

**Metrics:**
- `http_requests_total{path="...",status="..."}` - HTTP request counter
- `webhook_requests_total{result="..."}` - Webhook processing outcomes (created, duplicate, invalid_signature, validation_error)
- `request_latency_ms_bucket{le="..."}` - Request latency histogram buckets (100ms, 500ms, +Inf)

## Design Decisions

### HMAC Signature Verification

The webhook endpoint verifies HMAC-SHA256 signatures by:
1. Reading the raw request body as bytes
2. Computing `HMAC-SHA256(secret=WEBHOOK_SECRET, message=raw_body)`
3. Comparing the computed signature with the `X-Signature` header using constant-time comparison (`hmac.compare_digest`)

This ensures that:
- The signature is verified before any database operations
- Invalid signatures return 401 without inserting data
- The signature is computed on the exact raw bytes of the request body

### Idempotency

Message ingestion is idempotent through:
1. Database-level uniqueness constraint: `message_id` is the PRIMARY KEY
2. Application-level handling: `sqlite3.IntegrityError` is caught and treated as a duplicate
3. Consistent response: Both new and duplicate messages return `200 {"status": "ok"}`

This ensures that retries or duplicate webhook deliveries don't create duplicate records.

### Pagination Contract

The `/messages` endpoint uses offset-based pagination:
- `limit` and `offset` are echoed back in the response
- `total` reflects the total number of records matching the filters (not just the current page)
- Ordering is deterministic: `ORDER BY ts ASC, message_id ASC`

This allows clients to:
- Calculate total pages: `ceil(total / limit)`
- Navigate pages: `offset = page * limit`
- Handle edge cases: empty results when `offset >= total`

### Stats Endpoint

The `/stats` endpoint aggregates data using SQL queries:
- `total_messages`: `COUNT(*)` from messages table
- `senders_count`: `COUNT(DISTINCT from_msisdn)`
- `messages_per_sender`: `GROUP BY from_msisdn ORDER BY count DESC LIMIT 10`
- `first_message_ts` / `last_message_ts`: `MIN(ts)` / `MAX(ts)`

This approach is efficient for datasets with a few thousand rows and avoids loading all data into memory.

### Metrics

Metrics are collected in-memory using a simple collector:
- HTTP request counters with path and status labels
- Webhook result counters (created, duplicate, invalid_signature, validation_error)
- Request latency histogram with buckets (100ms, 500ms, +Inf)

For production use, consider integrating with Prometheus client library for better performance and additional metric types.

### Structured Logging

All logs are emitted as JSON with the following fields:
- `ts` - Server timestamp (ISO-8601 UTC)
- `level` - Log level (INFO, ERROR, etc.)
- `request_id` - Unique identifier per request
- `method` - HTTP method
- `path` - Request path
- `status` - HTTP status code
- `latency_ms` - Request latency in milliseconds

For `/webhook` requests, additional fields:
- `message_id` - Message identifier
- `dup` - Boolean indicating if message was duplicate
- `result` - Processing result (created, duplicate, invalid_signature, validation_error)

## Project Structure

```
/app
  main.py              # FastAPI app, routes, middleware
  models.py            # Database initialization
  storage.py           # Database operations
  logging_utils.py     # JSON logger setup
  metrics.py           # Prometheus-style metrics
  config.py            # Environment configuration
/tests
  test_webhook.py      # Webhook endpoint tests
  test_messages.py     # Messages endpoint tests
  test_stats.py        # Stats endpoint tests
Dockerfile
docker-compose.yml
Makefile
requirements.txt
README.md
```

## Environment Variables

- `DATABASE_URL` - SQLite database path (default: `sqlite:////data/app.db`)
- `WEBHOOK_SECRET` - Secret key for HMAC signature verification (required)
- `LOG_LEVEL` - Logging level: INFO, DEBUG, etc. (default: INFO)
- `API_HOST` - API host (default: 0.0.0.0)
- `API_PORT` - API port (default: 8000)

## Testing

Run tests with pytest:

```bash
make test
# or: python -m pytest tests/ -v
```

**Note:** Tests use a separate test database (`./test.db`) and clean up after execution.

## Makefile Commands

- `make up` - Start the service (docker compose up -d --build)
- `make down` - Stop the service and remove volumes
- `make logs` - View service logs (docker compose logs -f api)
- `make test` - Run tests
- `make clean` - Stop service, remove volumes, and clean up data directory

## Setup Used

This project was developed using:
- **Cursor** - AI-powered code editor
- **Python 3.11** - Programming language
- **FastAPI** - Web framework
- **Docker & Docker Compose** - Containerization

## Database Schema

```sql
CREATE TABLE messages (
    message_id TEXT PRIMARY KEY,
    from_msisdn TEXT NOT NULL,
    to_msisdn TEXT NOT NULL,
    ts TEXT NOT NULL,  -- ISO-8601 UTC string
    text TEXT,
    created_at TEXT NOT NULL  -- Server time ISO-8601
);

CREATE INDEX idx_from_msisdn ON messages(from_msisdn);
CREATE INDEX idx_ts ON messages(ts);
CREATE INDEX idx_text ON messages(text);
```

## Notes

- The database file is stored in `./data/app.db` (mounted as a Docker volume)
- All timestamps are stored as ISO-8601 UTC strings with 'Z' suffix
- Message text is optional and limited to 4096 characters
- Phone numbers must be in E.164-like format (start with +, then digits only)

