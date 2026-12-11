"""A typed Python wrapper for INSEE's BDM macro-economic time series."""

from __future__ import annotations

# Re-export the public surface so callers can do `from insee import InseeClient`
# without reaching into the submodules.
from insee._version import __version__
from insee.client import RATE_LIMIT, InseeClient
from insee.exceptions import (
    BotChallengeError,
    InseeError,
    InseeHTTPError,
    RequestTooLargeError,
    SeriesNotFoundError,
)

# __all__ defines the supported API and what `from insee import *` exposes.
__all__ = [
    "RATE_LIMIT",
    "BotChallengeError",
    "InseeClient",
    "InseeError",
    "InseeHTTPError",
    "RequestTooLargeError",
    "SeriesNotFoundError",
    "__version__",
]
