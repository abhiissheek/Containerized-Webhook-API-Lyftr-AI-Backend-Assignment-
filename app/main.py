"""FastAPI application with webhook endpoints."""
import hashlib
import hmac
import json
import time
import uuid
from contextvars import ContextVar
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Request, Response, HTTPException, Header, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, ValidationError, ConfigDict
import uvicorn

from app.config import settings
from app.logging_utils import setup_logging, get_logger, request_id_var
from app.models import init_db, check_db_ready
from app.storage import MessageStorage
from app.metrics import metrics

# Setup logging
setup_logging()
logger = get_logger(__name__)

# Initialize database
init_db()

# FastAPI app
app = FastAPI(title="Lyftr Webhook API", version="1.0.0")

# Storage instance
storage = MessageStorage()


# Request models
class WebhookMessage(BaseModel):
    """Webhook message payload."""
    message_id: str = Field(..., min_length=1)
    from_: str = Field(..., alias="from")
    to: str
    ts: str
    text: Optional[str] = Field(None, max_length=4096)
    
    @field_validator("from_", "to")
    @classmethod
    def validate_msisdn(cls, v):
        """Validate E.164-like format."""
        if not v.startswith("+") or not v[1:].isdigit():
            raise ValueError("must be E.164-like format (start with +, then digits only)")
        return v
    
    @field_validator("ts")
    @classmethod
    def validate_timestamp(cls, v):
        """Validate ISO-8601 UTC timestamp."""
        try:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
            if not v.endswith("Z"):
                raise ValueError("must end with Z")
            return v
        except (ValueError, AttributeError):
            raise ValueError("must be valid ISO-8601 UTC timestamp ending with Z")
    
    model_config = ConfigDict(populate_by_name=True)


class WebhookResponse(BaseModel):
    """Webhook response."""
    status: str


class MessagesResponse(BaseModel):
    """Messages list response."""
    data: list[dict]
    total: int
    limit: int
    offset: int


# Middleware for request ID and logging
@app.middleware("http")
async def request_middleware(request: Request, call_next):
    """Middleware to add request ID and log requests."""
    request_id = str(uuid.uuid4())
    request_id_var.set(request_id)
    
    start_time = time.time()
    
    # Process request
    response = await call_next(request)
    
    # Calculate latency
    latency_ms = (time.time() - start_time) * 1000
    
    # Record metrics
    metrics.record_http_request(request.url.path, response.status_code)
    metrics.record_latency(latency_ms)
    
    # Log request
    log_record = {
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status": response.status_code,
        "latency_ms": round(latency_ms, 2),
    }
    
    logger.info("Request processed", extra=log_record)
    
    return response


def verify_signature(body: bytes, signature: str) -> bool:
    """Verify HMAC-SHA256 signature."""
    if not settings.WEBHOOK_SECRET:
        return False
    
    expected = hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        body,
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(expected, signature)


@app.post("/webhook", response_model=WebhookResponse)
async def webhook(
    request: Request,
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
):
    """Ingest inbound WhatsApp-like messages."""
    request_id = request_id_var.get()
    
    # Read raw body for signature verification
    body = await request.body()
    
    # Verify signature first
    if not x_signature or not verify_signature(body, x_signature):
        metrics.record_webhook_result("invalid_signature")
        logger.error(
            "Invalid signature",
            extra={
                "request_id": request_id,
                "method": "POST",
                "path": "/webhook",
                "status": 401,
                "result": "invalid_signature",
            }
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid signature"
        )
    
    # Parse and validate JSON
    try:
        data = json.loads(body.decode())
        message = WebhookMessage(**data)
    except json.JSONDecodeError as e:
        metrics.record_webhook_result("validation_error")
        logger.error(
            f"JSON decode error: {str(e)}",
            extra={
                "request_id": request_id,
                "method": "POST",
                "path": "/webhook",
                "status": 422,
                "result": "validation_error",
            }
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="invalid JSON"
        )
    except ValidationError as e:
        metrics.record_webhook_result("validation_error")
        logger.error(
            f"Validation error: {str(e)}",
            extra={
                "request_id": request_id,
                "method": "POST",
                "path": "/webhook",
                "status": 422,
                "result": "validation_error",
            }
        )
        # Format Pydantic validation errors
        errors = []
        for error in e.errors():
            field = ".".join(str(loc) for loc in error["loc"])
            errors.append(f"{field}: {error['msg']}")
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="; ".join(errors) if errors else "validation error"
        )
    
    # Insert message
    try:
        success, is_duplicate = storage.insert_message(
            message_id=message.message_id,
            from_msisdn=message.from_,
            to_msisdn=message.to,
            ts=message.ts,
            text=message.text,
        )
        
        result = "duplicate" if is_duplicate else "created"
        metrics.record_webhook_result(result)
        
        logger.info(
            "Webhook processed",
            extra={
                "request_id": request_id,
                "method": "POST",
                "path": "/webhook",
                "status": 200,
                "message_id": message.message_id,
                "dup": is_duplicate,
                "result": result,
            }
        )
        
        return WebhookResponse(status="ok")
    
    except Exception as e:
        metrics.record_webhook_result("validation_error")
        logger.error(
            f"Webhook processing error: {str(e)}",
            extra={
                "request_id": request_id,
                "method": "POST",
                "path": "/webhook",
                "status": 500,
                "result": "validation_error",
            }
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="internal server error"
        )


@app.get("/messages", response_model=MessagesResponse)
async def get_messages(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    from_: Optional[str] = Query(None, alias="from"),
    since: Optional[str] = None,
    q: Optional[str] = None,
):
    """List stored messages with pagination and filters."""
    try:
        messages, total = storage.get_messages(
            limit=limit,
            offset=offset,
            from_msisdn=from_,
            since=since,
            q=q,
        )
        
        return MessagesResponse(
            data=messages,
            total=total,
            limit=limit,
            offset=offset,
        )
    except Exception as e:
        logger.error(f"Error fetching messages: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="internal server error"
        )


@app.get("/stats")
async def get_stats():
    """Get message statistics."""
    try:
        stats = storage.get_stats()
        return stats
    except Exception as e:
        logger.error(f"Error fetching stats: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="internal server error"
        )


@app.get("/health/live")
async def health_live():
    """Liveness probe - always returns 200 once app is running."""
    return {"status": "ok"}


@app.get("/health/ready")
async def health_ready():
    """Readiness probe - checks DB and WEBHOOK_SECRET."""
    if not settings.validate():
        return Response(
            content='{"status": "not ready"}',
            status_code=503,
            media_type="application/json"
        )
    
    if not check_db_ready():
        return Response(
            content='{"status": "not ready"}',
            status_code=503,
            media_type="application/json"
        )
    
    return {"status": "ready"}


@app.get("/metrics")
async def get_metrics():
    """Prometheus-style metrics endpoint."""
    return Response(
        content=metrics.get_metrics(),
        media_type="text/plain"
    )


@app.get("/")
async def root():
    """Root endpoint - redirects to API docs."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/docs")


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        log_config=None,  # We use our own JSON logging
    )

