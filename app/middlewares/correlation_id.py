import uuid
import logging
import json
from typing import Callable
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from contextvars import ContextVar
logger = logging.getLogger(__name__)

CORRELATION_ID_HEADER = "X-Correlation-ID"
REQUEST_ID_HEADER = "X-Request-ID"
correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="no-correlation-id")
request_id_var:     ContextVar[str] = ContextVar("request_id",     default="no-request-id")

class CorrelationIDMiddleware(BaseHTTPMiddleware):
    """
    Adds correlation ID and request ID to all requests.
    - Correlation ID: traces an entire user session
    - Request ID: unique per HTTP request
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        correlation_id = request.headers.get(CORRELATION_ID_HEADER, str(uuid.uuid4()))
        request_id     = str(uuid.uuid4())
    
        request.state.correlation_id = correlation_id
        request.state.request_id     = request_id
    
        # Set module-level context vars — CorrelationIDFilter reads these
        correlation_id_var.set(correlation_id)
        request_id_var.set(request_id)
    
        logger.info(
            "HTTP %s %s",
            request.method,
            request.url.path,
            extra={
                "correlation_id": correlation_id,
                "request_id":     request_id,
                "method":         request.method,
                "path":           request.url.path,
                "client":         request.client.host if request.client else "unknown",
            }
        )
    
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error(
                "Request failed with exception: %s",
                exc,
                exc_info=True,
                extra={
                    "correlation_id": correlation_id,
                    "request_id":     request_id,
                    "exception_type": type(exc).__name__,
                }
            )
            raise
    
        response.headers[CORRELATION_ID_HEADER] = correlation_id
        response.headers[REQUEST_ID_HEADER]      = request_id
        return response

class JSONLoggingFormatter(logging.Formatter):
    """
    Formats log records as JSON for structured logging.
    Includes correlation ID and request ID when available.
    """
    
    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        
        # Add correlation ID if available
        if hasattr(record, 'correlation_id') and record.correlation_id:
            log_data['correlation_id'] = record.correlation_id
        
        # Add request ID if available
        if hasattr(record, 'request_id') and record.request_id:
            log_data['request_id'] = record.request_id
        
        # Add exception info if present
        if record.exc_info:
            log_data['exception'] = self.formatException(record.exc_info)
        
        # Add extra fields
        if hasattr(record, '__dict__'):
            for key, value in record.__dict__.items():
                if key not in ['name', 'msg', 'args', 'created', 'msecs', 'levelname', 
                              'levelno', 'pathname', 'filename', 'module', 'exc_info',
                              'exc_text', 'stack_info', 'lineno', 'funcName', 'processName',
                              'process', 'threadName', 'thread', 'getMessage', 'correlation_id', 
                              'request_id']:
                    if not key.startswith('_'):
                        try:
                            log_data[key] = value
                        except (TypeError, ValueError):
                            log_data[key] = str(value)
        
        return json.dumps(log_data, default=str)


class CorrelationIDFilter(logging.Filter):
    """
    Injects correlation_id and request_id into every log record
    automatically, so you never have to pass them manually.
    """
    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = correlation_id_var.get("no-correlation-id")
        record.request_id     = request_id_var.get("no-request-id")
        return True