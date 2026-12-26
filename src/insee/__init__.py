"""This module provides a typed Python wrapper for INSEE's BDM macro-economic time series."""

from __future__ import annotations  # For postponed evaluation of annotations

# Re-export the public surface so callers can do `from insee import InseeClient`
# without reaching into the submodules.
from insee.client import (
    RATE_LIMIT,  # For re-exporting the request limit
    InseeClient,  # For re-exporting the client
)
from insee.exceptions import (
    BotChallengeError,  # For re-exporting the challenge-page error
    InseeError,  # For re-exporting the base error
    InseeHTTPError,  # For re-exporting the HTTP error
    RequestTooLargeError,  # For re-exporting the too-large error
    SeriesNotFoundError,  # For re-exporting the unknown-series error
)

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff.
__version__ = "0.3.0"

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
