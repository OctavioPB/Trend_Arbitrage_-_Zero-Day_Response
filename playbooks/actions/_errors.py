"""Describe request failures without the URL, because webhook URLs are secrets."""

from __future__ import annotations

import requests


def describe(exc: requests.RequestException) -> str:
    """Return the error type and HTTP status. The message itself contains the URL."""
    status = f" (HTTP {exc.response.status_code})" if exc.response is not None else ""
    return f"{type(exc).__name__}{status}"
