import logging
import traceback
from typing import Union
from fastapi import Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

logger = logging.getLogger(__name__)


class AppException(Exception):
    """Base exception for application errors."""
    
    def __init__(
        self,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail: str = "Internal server error",
        error_code: str = "INTERNAL_ERROR",
    ):
        self.status_code = status_code
        self.detail = detail
        self.error_code = error_code
        super().__init__(detail)


class ValidationException(AppException):
    """Validation error exception."""
    
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=detail,
            error_code="VALIDATION_ERROR"
        )


class NotFoundException(AppException):
    """Resource not found exception."""
    
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="NOT_FOUND"
        )


class UnauthorizedException(AppException):
    """Unauthorized access exception."""
    
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            error_code="UNAUTHORIZED"
        )


class ForbiddenException(AppException):
    """Forbidden access exception."""
    
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
            error_code="FORBIDDEN"
        )


class ConflictException(AppException):
    """Conflict exception (resource already exists)."""
    
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            error_code="CONFLICT"
        )


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Handle application exceptions."""
    
    correlation_id = getattr(request.state, 'correlation_id', 'unknown')
    request_id = getattr(request.state, 'request_id', 'unknown')
    
    logger.warning(
        "Application exception: %s (correlation_id=%s)",
        exc.error_code,
        correlation_id,
        extra={
            "correlation_id": correlation_id,
            "request_id": request_id,
            "error_code": exc.error_code,
            "status_code": exc.status_code,
            "path": request.url.path,
            "method": request.method,
        }
    )
    
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": exc.error_code,
            "detail": exc.detail,
            "correlation_id": correlation_id,
            "request_id": request_id,
        },
        headers={
            "X-Correlation-ID": correlation_id,
            "X-Request-ID": request_id,
        }
    )


async def validation_exception_handler(
    request: Request,
    exc: Union[RequestValidationError, ValidationError]
) -> JSONResponse:
    """Handle validation exceptions."""
    
    correlation_id = getattr(request.state, 'correlation_id', 'unknown')
    request_id = getattr(request.state, 'request_id', 'unknown')
    
    # Extract validation error details
    errors = []
    if isinstance(exc, RequestValidationError):
        for error in exc.errors():
            errors.append({
                "field": ".".join(str(x) for x in error["loc"][1:]),
                "message": error["msg"],
                "type": error["type"],
            })
    
    logger.warning(
        "Validation error: %s",
        len(errors),
        extra={
            "correlation_id": correlation_id,
            "request_id": request_id,
            "errors": errors,
            "path": request.url.path,
        }
    )
    
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error_code": "VALIDATION_ERROR",
            "detail": "Request validation failed",
            "errors": errors,
            "correlation_id": correlation_id,
            "request_id": request_id,
        },
        headers={
            "X-Correlation-ID": correlation_id,
            "X-Request-ID": request_id,
        }
    )


async def general_exception_handler(
    request: Request,
    exc: Exception
) -> JSONResponse:
    """Handle uncaught exceptions."""
    
    correlation_id = getattr(request.state, 'correlation_id', 'unknown')
    request_id = getattr(request.state, 'request_id', 'unknown')
    
    # Log full exception details
    logger.error(
        "Unhandled exception: %s",
        type(exc).__name__,
        exc_info=True,
        extra={
            "correlation_id": correlation_id,
            "request_id": request_id,
            "exception_type": type(exc).__name__,
            "path": request.url.path,
            "method": request.method,
            "traceback": traceback.format_exc(),
        }
    )
    
    # Return generic error to client (don't leak internal details)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error_code": "INTERNAL_SERVER_ERROR",
            "detail": "An unexpected error occurred. Our team has been notified.",
            "correlation_id": correlation_id,
            "request_id": request_id,
        },
        headers={
            "X-Correlation-ID": correlation_id,
            "X-Request-ID": request_id,
        }
    )
