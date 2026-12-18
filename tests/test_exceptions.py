"""This module tests the exception types in :mod:`insee.exceptions`."""

from __future__ import annotations  # For postponed evaluation of annotations

import pytest  # For parametrize

from insee.exceptions import (
    BotChallengeError,  # For the challenge-page error
    InseeError,  # For the base error
    InseeHTTPError,  # For the HTTP error
    RequestTooLargeError,  # For the too-large error
    SeriesNotFoundError,  # For the unknown-series error
)


@pytest.mark.parametrize(
    "error",
    [InseeHTTPError, RequestTooLargeError, SeriesNotFoundError, BotChallengeError],
)
def test_every_error_is_an_insee_error(error):
    """This function checks that every package error derives from InseeError."""
    assert issubclass(error, InseeError)


def test_http_error_keeps_its_context():
    """This function checks that InseeHTTPError keeps the status, URL, code and text as attributes."""
    error = InseeHTTPError(400, "https://example.test/data", "150", "bad key")
    assert (error.status_code, error.url, error.code, error.detail) == (
        400,
        "https://example.test/data",
        "150",
        "bad key",
    )
    assert str(error) == (
        "INSEE request to https://example.test/data failed [400, SDMX code 150]: bad key"
    )


def test_http_error_without_body():
    """This function checks that without a code or a text, the message gives the status only."""
    error = InseeHTTPError(502, "https://example.test/data")
    assert str(error) == "INSEE request to https://example.test/data failed [502]"


def test_too_large_is_an_http_error():
    """This function checks that RequestTooLargeError is an InseeHTTPError."""
    assert issubclass(RequestTooLargeError, InseeHTTPError)


def test_series_not_found_lists_the_idbanks():
    """This function checks that SeriesNotFoundError records and names the missing idbanks."""
    error = SeriesNotFoundError(iter(["000000001", "000000002"]))
    assert error.idbanks == ("000000001", "000000002")
    assert str(error) == "Unknown INSEE idbank(s): 000000001, 000000002"
