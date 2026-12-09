"""Turn a failure into a message that's fine to show in the app.

The raw text of an API error (Cohere's includes the HTTP headers and the
response body) means nothing to the person holding the phone, and can show
server details that shouldn't leave the server. Routes catch an unexpected
error, log it in full here, and send the user a short message saying what
went wrong and what to do about it.

Status codes stay away from 502-504 on purpose: the app reads those as
"the translator server itself is down" (they're what the proxy sends when
the container is), so an outside service failing is a 500.
"""

import logging
import socket

from cohere.core.api_error import ApiError
from cohere.errors import ForbiddenError, TooManyRequestsError, UnauthorizedError
from fastapi import HTTPException

try:  # the Cohere SDK runs on httpx
    import httpx
    _NETWORK_ERRORS: tuple = (httpx.TransportError, socket.timeout, ConnectionError, TimeoutError)
except ImportError:  # pragma: no cover
    _NETWORK_ERRORS = (socket.timeout, ConnectionError, TimeoutError)

logger = logging.getLogger(__name__)

_KEY_REFUSED = {401, 403, 498}


def friendly_message(exc: BaseException, service: str = "translation service") -> tuple[int, str]:
    """(status code, message) for an error from `service` (as it should
    read in a sentence: "translation service", "sentence checker"). Logs
    the real error."""
    name = service
    service = f"The {name}"

    if isinstance(exc, TooManyRequestsError):
        logger.warning("%s rate-limited: %s", name, exc)
        return 429, f"{service} is busy right now. Wait a moment and try again."

    logger.error("%s failed", name, exc_info=exc)

    if isinstance(exc, ApiError):
        code = exc.status_code or 0
        if code in _KEY_REFUSED or isinstance(exc, (UnauthorizedError, ForbiddenError)):
            return 500, f"{service} isn't set up properly: its API key was refused. Let whoever runs this app know."
        if code == 429:
            return 429, f"{service} is busy right now. Wait a moment and try again."
        if code in (400, 413, 422):
            return 400, f"{service} couldn't handle this text. Try a shorter or simpler version."
        if code >= 500 or code == 0:
            return 500, f"{service} is having problems right now. Try again in a minute."
        return 500, f"{service} didn't answer properly. Try again in a minute."

    if isinstance(exc, _NETWORK_ERRORS):
        return 500, f"Couldn't reach the {name}. Try again in a minute."

    return 500, "Something went wrong. Please try again."


def friendly_http_error(exc: BaseException, service: str = "translation service") -> HTTPException:
    """For `raise friendly_http_error(e) from e` in a route. An
    HTTPException a route raised on purpose passes through unchanged."""
    if isinstance(exc, HTTPException):
        return exc
    status, message = friendly_message(exc, service)
    return HTTPException(status_code=status, detail=message)
