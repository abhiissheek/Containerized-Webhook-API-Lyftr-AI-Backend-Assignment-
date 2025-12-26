"""Prometheus-style metrics collection."""
from typing import Dict
from collections import defaultdict
import time


class MetricsCollector:
    """Simple in-memory metrics collector for Prometheus format."""
    
    def __init__(self):
        self.http_requests: Dict[str, int] = defaultdict(int)
        self.webhook_requests: Dict[str, int] = defaultdict(int)
        self.request_latencies: list[float] = []
    
    def record_http_request(self, path: str, status: int) -> None:
        """Record an HTTP request."""
        key = f"{path}:{status}"
        self.http_requests[key] += 1
    
    def record_webhook_result(self, result: str) -> None:
        """Record a webhook processing result."""
        self.webhook_requests[result] += 1
    
    def record_latency(self, latency_ms: float) -> None:
        """Record request latency."""
        self.request_latencies.append(latency_ms)
        # Keep only last 1000 latencies to avoid memory issues
        if len(self.request_latencies) > 1000:
            self.request_latencies = self.request_latencies[-1000:]
    
    def get_metrics(self) -> str:
        """Generate Prometheus-formatted metrics."""
        lines = []
        
        # HTTP requests counter
        for key, count in sorted(self.http_requests.items()):
            path, status = key.split(":", 1)
            lines.append(f'http_requests_total{{path="{path}",status="{status}"}} {count}')
        
        # Webhook requests counter
        for result, count in sorted(self.webhook_requests.items()):
            lines.append(f'webhook_requests_total{{result="{result}"}} {count}')
        
        # Request latency buckets
        if self.request_latencies:
            latencies = sorted(self.request_latencies)
            buckets = [100, 500, float('inf')]
            for bucket in buckets:
                if bucket == float('inf'):
                    count = len(latencies)
                    lines.append(f'request_latency_ms_bucket{{le="+Inf"}} {count}')
                else:
                    count = sum(1 for l in latencies if l <= bucket)
                    lines.append(f'request_latency_ms_bucket{{le="{bucket}"}} {count}')
            lines.append(f'request_latency_ms_count {len(latencies)}')
        
        return "\n".join(lines) + "\n"


# Global metrics instance
metrics = MetricsCollector()

