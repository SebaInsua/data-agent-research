import logging
from app.core.exceptions import AuthenticationError
from fastapi import Request
from fastapi.responses import JSONResponse
from app.core.exceptions import (
    OfficeFlowException,
    ServiceUnavailableError,
    ResourceNotFoundError,
    BusinessRuleError
)

logger = logging.getLogger(__name__)


async def officeflow_exception_handler(
    request: Request,
    exc: OfficeFlowException
):
    if isinstance(exc, AuthenticationError):
        status_code = 401
        error_code = "authentication_error"

    elif isinstance(exc, ServiceUnavailableError):
        status_code = 503
        error_code = "service_unavailable"

    elif isinstance(exc, ResourceNotFoundError):
        status_code = 404
        error_code = "resource_not_found"

    elif isinstance(exc, BusinessRuleError):
        status_code = 409
        error_code = "business_rule_violation"

    else:
        status_code = 400
        error_code = "application_error"

    logger.warning(
        "Application error: %s | Path: %s",
        exc.message,
        request.url.path,
        exc_info=(
            type(exc),
            exc,
            exc.__traceback__
        )
    )

    return JSONResponse(
        status_code=status_code,
        content={
            "error": error_code,
            "message": exc.message
        }
    )

async def unexpected_exception_handler(
    request: Request,
    exc: Exception
):
    logger.exception(
        "Unexpected error | Path: %s",
        request.url.path
    )

    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_server_error",
            "message": "Ocurrió un error interno. Intentá nuevamente."
        }
    )