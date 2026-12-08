"""Custom DRF exception handler producing consistent error envelopes."""

from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    """Normalize DRF error responses without leaking internal stack traces."""
    response = exception_handler(exc, context)
    if response is None:
        return None

    detail = response.data
    if isinstance(detail, dict) and "detail" in detail and len(detail) == 1:
        message = detail["detail"]
        errors = None
    elif isinstance(detail, list):
        message = detail[0] if detail else "Request validation failed."
        errors = detail
    else:
        message = "Request could not be processed."
        errors = detail

    payload = {
        "status_code": response.status_code,
        "error": str(message),
    }
    if errors is not None:
        payload["details"] = errors

    response.data = payload
    return response
