"""Exception types raised by the :mod:`insee` package."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


class InseeError(Exception):
    """Base class for all errors raised by this package.

    Also raised, as itself, when INSEE answers with something that is not the
    SDMX message expected.
    """


class InseeHTTPError(InseeError):
    """Raised when the INSEE web service refuses a request.

    INSEE answers an error with an SDMX ``mes:Error`` message: a code (``100``
    no results, ``140`` or ``150`` a bad query, ``500`` a server error, ``510``
    too large) and a text, often in French.
    """

    def __init__(
        self, status_code: int, url: str, code: str = "", message: str = ""
    ) -> None:
        """Store the request context alongside the human-readable message.

        Args:
            status_code: HTTP status code returned by the service.
            url: URL that produced the error.
            code: The SDMX error code from the body, if any.
            message: The error text from the body, if any.
        """
        # Kept as attributes so callers can branch on them programmatically
        # instead of parsing the formatted message.
        self.status_code = status_code
        self.url = url
        self.code = code
        self.detail = message
        detail = f": {message}" if message else ""
        tag = f", SDMX code {code}" if code else ""
        super().__init__(f"INSEE request to {url} failed [{status_code}{tag}]{detail}")


class RequestTooLargeError(InseeHTTPError):
    """Raised when a query matches more series than INSEE serves at once.

    INSEE answers HTTP 413 (SDMX code 510). Narrow the key, or ask for fewer
    idbanks.
    """


class SeriesNotFoundError(InseeError):
    """Raised when none of the requested idbanks exist at INSEE."""

    def __init__(self, idbanks: Iterable[str]) -> None:
        """Record the missing idbanks.

        Args:
            idbanks: The idbanks INSEE sent no series for.
        """
        self.idbanks = tuple(idbanks)
        super().__init__(f"Unknown INSEE idbank(s): {', '.join(self.idbanks)}")


class BotChallengeError(InseeError):
    """Raised when INSEE's gateway answers with a challenge page instead of data.

    The client never tries to get past such a page. Wait, slow down
    (``requests_per_second``) or fetch the data from a browser.
    """
